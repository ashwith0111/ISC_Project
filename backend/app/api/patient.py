from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import report_out, xray_out
from app.database.session import get_db
from app.models import Doctor, EncryptionMetadata, MedicalReport, PatientDoctorPermission, Prediction, User, XrayRecord
from app.schemas import GrantDoctorRequest, MessageOut
from app.security.rbac import CurrentUser, require_patient
from app.services import access_service, audit_service
from app.services.audit_service import EventType
from app.utils.errors import NotFound
from app.utils.request import client_ip

router = APIRouter(prefix="/patient", tags=["Patient"])


@router.get("/dashboard", summary="Patient dashboard summary")
def dashboard(current: CurrentUser = Depends(require_patient), db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    total = db.scalar(select(func.count(XrayRecord.id)).where(XrayRecord.patient_id == p.id)) or 0
    analyzed = db.scalar(select(func.count(func.distinct(Prediction.xray_id))).join(XrayRecord)
                         .where(XrayRecord.patient_id == p.id)) or 0
    reports = db.scalar(select(func.count(MedicalReport.id)).where(MedicalReport.patient_id == p.id)) or 0
    enc = db.scalar(select(func.count(EncryptionMetadata.id)).join(XrayRecord).where(XrayRecord.patient_id == p.id)) or 0
    failed = db.scalar(select(func.count(EncryptionMetadata.id)).join(XrayRecord).where(
        XrayRecord.patient_id == p.id, EncryptionMetadata.last_verification_ok.is_(False))) or 0
    doctors = db.scalar(select(func.count(PatientDoctorPermission.id)).where(
        PatientDoctorPermission.patient_id == p.id, PatientDoctorPermission.status == "active")) or 0
    recent_scans = db.execute(select(XrayRecord).where(XrayRecord.patient_id == p.id)
                              .order_by(XrayRecord.created_at.desc()).limit(5)).scalars()
    recent_reports = db.execute(select(MedicalReport).where(MedicalReport.patient_id == p.id)
                                .order_by(MedicalReport.created_at.desc()).limit(5)).scalars()
    return {
        "pseudonym_id": p.pseudonym_id,
        "stats": {"total_uploads": total, "analyses_completed": analyzed, "reports": reports,
                  "authorized_doctors": doctors},
        "security": {"encrypted_files": enc, "total_files": total, "integrity_failures": failed,
                     "all_encrypted": enc == total},
        "recent_scans": [xray_out(db, x) for x in recent_scans],
        "recent_reports": [report_out(r) for r in recent_reports],
    }


@router.get("/history", summary="All scans for the current patient")
def history(current: CurrentUser = Depends(require_patient), db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    rows = db.execute(select(XrayRecord).where(XrayRecord.patient_id == p.id).order_by(XrayRecord.created_at.desc())).scalars()
    return [xray_out(db, x) for x in rows]


@router.get("/reports", summary="All signed reports for the current patient")
def reports(current: CurrentUser = Depends(require_patient), db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    rows = db.execute(select(MedicalReport).where(MedicalReport.patient_id == p.id)
                      .order_by(MedicalReport.created_at.desc())).scalars()
    return [report_out(r) for r in rows]


@router.get("/doctors", summary="Doctors directory with this patient's access grants")
def doctors(current: CurrentUser = Depends(require_patient), db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    perms = {pp.doctor_id: pp for pp in db.execute(select(PatientDoctorPermission).where(
        PatientDoctorPermission.patient_id == p.id)).scalars()}
    out = []
    for d, u in db.execute(select(Doctor, User).join(User, Doctor.user_id == User.id).where(User.is_active.is_(True))
                           .order_by(User.full_name)).all():
        perm = perms.get(d.id)
        out.append({"doctor_id": d.id, "full_name": u.full_name, "specialization": d.specialization,
                    "access": perm.status if perm else "none",
                    "granted_at": perm.granted_at if perm and perm.status == "active" else None})
    return out


@router.post("/permissions", response_model=MessageOut, summary="Grant a doctor access to my records")
def grant(body: GrantDoctorRequest, request: Request, current: CurrentUser = Depends(require_patient),
          db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    if db.get(Doctor, body.doctor_id) is None:
        raise NotFound("Doctor not found")
    perm = db.execute(select(PatientDoctorPermission).where(
        PatientDoctorPermission.patient_id == p.id, PatientDoctorPermission.doctor_id == body.doctor_id)).scalar_one_or_none()
    if perm is None:
        db.add(PatientDoctorPermission(patient_id=p.id, doctor_id=body.doctor_id, granted_by=current.id))
    else:
        perm.status, perm.revoked_at, perm.granted_by = "active", None, current.id
        perm.granted_at = datetime.now(timezone.utc)
    db.commit()
    audit_service.log_event(EventType.PERMISSION_GRANT, user_id=current.id, user_role=current.role,
                            record_type="doctor", record_id=body.doctor_id, ip_address=client_ip(request))
    return MessageOut(message="Access granted")


@router.delete("/permissions/{doctor_id}", response_model=MessageOut, summary="Revoke a doctor's access")
def revoke(doctor_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_patient),
           db: Session = Depends(get_db)):
    p = access_service.patient_for_user(db, current.id)
    perm = db.execute(select(PatientDoctorPermission).where(
        PatientDoctorPermission.patient_id == p.id, PatientDoctorPermission.doctor_id == doctor_id)).scalar_one_or_none()
    if perm is None or perm.status != "active":
        raise NotFound("No active permission for this doctor")
    perm.status, perm.revoked_at = "revoked", datetime.now(timezone.utc)
    db.commit()
    audit_service.log_event(EventType.PERMISSION_REVOKE, user_id=current.id, user_role=current.role,
                            record_type="doctor", record_id=doctor_id, ip_address=client_ip(request))
    return MessageOut(message="Access revoked")
