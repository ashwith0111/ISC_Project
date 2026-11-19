from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import report_out, xray_out
from app.database.session import get_db
from app.models import MedicalReport, Patient, PatientDoctorPermission, Prediction, User, XrayRecord
from app.security.rbac import CurrentUser, require_doctor
from app.services import access_service

router = APIRouter(prefix="/doctor", tags=["Doctor"])


@router.get("/dashboard", summary="Doctor dashboard (authorized patients only)")
def dashboard(current: CurrentUser = Depends(require_doctor), db: Session = Depends(get_db)):
    d = access_service.doctor_for_user(db, current.id)
    pids = access_service.authorized_patient_ids_for_doctor(db, d.id)
    if not pids:
        return {"stats": {"assigned_patients": 0, "total_scans": 0, "analyses": 0, "pneumonia_flags": 0,
                          "uncertain": 0, "reports": 0}, "recent_scans": [], "recent_reports": []}
    scans = db.scalar(select(func.count(XrayRecord.id)).where(XrayRecord.patient_id.in_(pids))) or 0
    preds = db.execute(select(Prediction).join(XrayRecord).where(XrayRecord.patient_id.in_(pids))).scalars().all()
    reports = db.scalar(select(func.count(MedicalReport.id)).where(MedicalReport.patient_id.in_(pids))) or 0
    recent = db.execute(select(XrayRecord).where(XrayRecord.patient_id.in_(pids))
                        .order_by(XrayRecord.created_at.desc()).limit(8)).scalars()
    recent_reports = db.execute(select(MedicalReport).where(MedicalReport.patient_id.in_(pids))
                                .order_by(MedicalReport.created_at.desc()).limit(5)).scalars()
    return {
        "stats": {"assigned_patients": len(pids), "total_scans": scans, "analyses": len(preds),
                  "pneumonia_flags": sum(1 for p in preds if p.label == "PNEUMONIA"),
                  "uncertain": sum(1 for p in preds if p.is_uncertain), "reports": reports},
        "recent_scans": [xray_out(db, x) for x in recent],
        "recent_reports": [report_out(r) for r in recent_reports],
    }


@router.get("/patients", summary="Patients who granted this doctor access")
def patients(current: CurrentUser = Depends(require_doctor), db: Session = Depends(get_db)):
    d = access_service.doctor_for_user(db, current.id)
    rows = db.execute(
        select(Patient, User, PatientDoctorPermission)
        .join(User, Patient.user_id == User.id)
        .join(PatientDoctorPermission, PatientDoctorPermission.patient_id == Patient.id)
        .where(PatientDoctorPermission.doctor_id == d.id, PatientDoctorPermission.status == "active")
        .order_by(User.full_name)
    ).all()
    out = []
    for p, u, perm in rows:
        n = db.scalar(select(func.count(XrayRecord.id)).where(XrayRecord.patient_id == p.id)) or 0
        last = db.scalar(select(func.max(XrayRecord.created_at)).where(XrayRecord.patient_id == p.id))
        out.append({"patient_id": p.id, "pseudonym_id": p.pseudonym_id, "full_name": u.full_name,
                    "sex": p.sex, "date_of_birth": p.date_of_birth, "scans": n, "last_scan_at": last,
                    "granted_at": perm.granted_at})
    return out


@router.get("/patients/{patient_id}", summary="History of one authorized patient")
def patient_detail(patient_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_doctor),
                   db: Session = Depends(get_db)):
    access_service.ensure_patient_access(db, request, current, patient_id, clinical=True,
                                         record_type="patient", record_id=patient_id)
    p = db.get(Patient, patient_id)
    scans = db.execute(select(XrayRecord).where(XrayRecord.patient_id == p.id).order_by(XrayRecord.created_at.desc())).scalars()
    reps = db.execute(select(MedicalReport).where(MedicalReport.patient_id == p.id)
                      .order_by(MedicalReport.created_at.desc())).scalars()
    return {"patient_id": p.id, "pseudonym_id": p.pseudonym_id, "full_name": p.user.full_name, "sex": p.sex,
            "date_of_birth": p.date_of_birth, "scans": [xray_out(db, x) for x in scans],
            "reports": [report_out(r) for r in reps]}


@router.get("/reports", summary="Reports for all authorized patients")
def reports(current: CurrentUser = Depends(require_doctor), db: Session = Depends(get_db)):
    d = access_service.doctor_for_user(db, current.id)
    pids = access_service.authorized_patient_ids_for_doctor(db, d.id)
    if not pids:
        return []
    rows = db.execute(select(MedicalReport).where(MedicalReport.patient_id.in_(pids))
                      .order_by(MedicalReport.created_at.desc())).scalars()
    return [report_out(r) for r in rows]


@router.get("/scans", summary="All scans of authorized patients, newest first")
def scans(current: CurrentUser = Depends(require_doctor), db: Session = Depends(get_db)):
    d = access_service.doctor_for_user(db, current.id)
    pids = access_service.authorized_patient_ids_for_doctor(db, d.id)
    if not pids:
        return []
    rows = db.execute(select(XrayRecord).where(XrayRecord.patient_id.in_(pids))
                      .order_by(XrayRecord.created_at.desc()).limit(200)).scalars()
    return [xray_out(db, x) for x in rows]
