from __future__ import annotations

import secrets
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.inference import get_model_service
from app.api.serializers import me_out
from app.database.session import get_db
from app.models import (
    AuditLog,
    Doctor,
    MedicalReport,
    Patient,
    PatientDoctorPermission,
    Prediction,
    Role,
    SecurityEvent,
    User,
    XrayRecord,
)
from app.schemas import AdminCreateUser, AdminUpdateUser, MessageOut, PermissionRequest, SecurityEventOut
from app.security import passwords
from app.security.rbac import CurrentUser, require_admin
from app.services import audit_service
from app.services.audit_service import EventType
from app.utils.errors import Conflict, NotFound, ValidationFailed
from app.utils.request import client_ip

router = APIRouter(prefix="/admin", tags=["Admin"])


def _admin_log(current: CurrentUser, request: Request, action: str, record_type: str, record_id) -> None:
    audit_service.log_event(EventType.ADMIN_ACTION, user_id=current.id, user_role=current.role,
                            record_type=record_type, record_id=record_id, ip_address=client_ip(request),
                            details={"action": action})


def _day_series(dates: list[datetime], days: int = 14) -> list[dict]:
    today = datetime.now(timezone.utc).date()
    counts = Counter(d.date() for d in dates)
    return [{"date": (today - timedelta(days=i)).isoformat(), "count": counts.get(today - timedelta(days=i), 0)}
            for i in range(days - 1, -1, -1)]


@router.get("/dashboard", summary="System statistics")
def dashboard(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=14)
    roles = dict(db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all())
    uploads = list(db.execute(select(XrayRecord.created_at).where(XrayRecord.created_at >= since)).scalars())
    failed = list(db.execute(select(AuditLog.created_at).where(
        AuditLog.event_type == EventType.LOGIN_FAILURE, AuditLog.created_at >= since)).scalars())
    labels = dict(db.execute(select(Prediction.label, func.count(Prediction.id)).group_by(Prediction.label)).all())
    return {
        "users": {"total": sum(roles.values()), "patients": roles.get("patient", 0), "doctors": roles.get("doctor", 0),
                  "admins": roles.get("admin", 0)},
        "totals": {"xrays": db.scalar(select(func.count(XrayRecord.id))) or 0,
                   "predictions": db.scalar(select(func.count(Prediction.id))) or 0,
                   "reports": db.scalar(select(func.count(MedicalReport.id))) or 0,
                   "audit_entries": db.scalar(select(func.count(AuditLog.seq))) or 0,
                   "open_security_events": db.scalar(select(func.count(SecurityEvent.id)).where(
                       SecurityEvent.resolved.is_(False))) or 0},
        "uploads_per_day": _day_series([_aware(d) for d in uploads]),
        "failed_logins_per_day": _day_series([_aware(d) for d in failed]),
        "prediction_distribution": [{"label": k, "count": v} for k, v in labels.items()],
        "model": get_model_service().status(),
    }


def _aware(d: datetime) -> datetime:
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d


@router.get("/users", summary="List users")
def users(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db),
          role: str | None = Query(None, pattern="^(patient|doctor|admin)$"), q: str | None = Query(None, max_length=80)):
    stmt = select(User).order_by(User.created_at.desc())
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(User.email).like(like) | func.lower(User.full_name).like(like))
    now = datetime.now(timezone.utc)
    out = []
    for u in db.execute(stmt).scalars():
        m = me_out(db, u).model_dump()
        m["locked"] = bool(u.locked_until and _aware(u.locked_until) > now)
        out.append(m)
    return out


@router.post("/users", status_code=201, summary="Create a doctor, admin or patient account")
def create_user(body: AdminCreateUser, request: Request, current: CurrentUser = Depends(require_admin),
                db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.execute(select(User.id).where(func.lower(User.email) == email)).first():
        raise Conflict("Email already registered")
    u = User(email=email, password_hash=passwords.hash_password(body.password), full_name=body.full_name, role=body.role)
    db.add(u)
    db.flush()
    if body.role == "doctor":
        if not body.license_number:
            raise ValidationFailed("license_number is required for doctor accounts")
        if db.execute(select(Doctor.id).where(Doctor.license_number == body.license_number)).first():
            raise Conflict("License number already registered")
        db.add(Doctor(user_id=u.id, license_number=body.license_number, specialization=body.specialization or "Radiology"))
    elif body.role == "patient":
        db.add(Patient(user_id=u.id, pseudonym_id=f"PT-{secrets.token_hex(3).upper()}"))
    db.commit()
    _admin_log(current, request, f"create_user:{body.role}", "user", u.id)
    return me_out(db, u)


@router.patch("/users/{user_id}", summary="Enable/disable or unlock a user")
def update_user(user_id: uuid.UUID, body: AdminUpdateUser, request: Request,
                current: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None:
        raise NotFound("User not found")
    if u.id == current.id and body.is_active is False:
        raise ValidationFailed("You cannot disable your own account")
    actions = []
    if body.is_active is not None:
        u.is_active = body.is_active
        actions.append("enable" if body.is_active else "disable")
    if body.unlock:
        u.locked_until, u.failed_login_attempts = None, 0
        actions.append("unlock")
    if body.full_name:
        u.full_name = body.full_name
        actions.append("rename")
    db.commit()
    _admin_log(current, request, "update_user:" + ",".join(actions or ["noop"]), "user", u.id)
    return me_out(db, u)


@router.get("/doctors", summary="List doctors")
def list_doctors(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"doctor_id": d.id, "full_name": u.full_name, "email": u.email, "specialization": d.specialization,
             "license_number": d.license_number, "is_active": u.is_active}
            for d, u in db.execute(select(Doctor, User).join(User, Doctor.user_id == User.id).order_by(User.full_name)).all()]


@router.get("/patients", summary="List patients (pseudonymous identifiers)")
def list_patients(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"patient_id": p.id, "pseudonym_id": p.pseudonym_id, "full_name": u.full_name, "is_active": u.is_active}
            for p, u in db.execute(select(Patient, User).join(User, Patient.user_id == User.id).order_by(User.full_name)).all()]


@router.get("/permissions", summary="All patient-doctor access permissions")
def permissions(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(PatientDoctorPermission).order_by(PatientDoctorPermission.granted_at.desc())).scalars()
    return [{"id": p.id, "patient_id": p.patient_id, "patient_pseudonym": p.patient.pseudonym_id,
             "doctor_id": p.doctor_id, "doctor_name": p.doctor.user.full_name, "status": p.status,
             "granted_at": p.granted_at, "revoked_at": p.revoked_at} for p in rows]


@router.post("/permissions", response_model=MessageOut, summary="Assign a doctor to a patient")
def grant_permission(body: PermissionRequest, request: Request, current: CurrentUser = Depends(require_admin),
                     db: Session = Depends(get_db)):
    if db.get(Patient, body.patient_id) is None or db.get(Doctor, body.doctor_id) is None:
        raise NotFound("Patient or doctor not found")
    perm = db.execute(select(PatientDoctorPermission).where(
        PatientDoctorPermission.patient_id == body.patient_id,
        PatientDoctorPermission.doctor_id == body.doctor_id)).scalar_one_or_none()
    if perm is None:
        perm = PatientDoctorPermission(patient_id=body.patient_id, doctor_id=body.doctor_id, granted_by=current.id)
        db.add(perm)
    else:
        perm.status, perm.revoked_at, perm.granted_by = "active", None, current.id
    db.commit()
    audit_service.log_event(EventType.PERMISSION_GRANT, user_id=current.id, user_role=current.role,
                            record_type="permission", record_id=perm.id, ip_address=client_ip(request))
    return MessageOut(message="Permission granted")


@router.delete("/permissions/{permission_id}", response_model=MessageOut, summary="Revoke a permission")
def revoke_permission(permission_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_admin),
                      db: Session = Depends(get_db)):
    perm = db.get(PatientDoctorPermission, permission_id)
    if perm is None:
        raise NotFound("Permission not found")
    perm.status, perm.revoked_at = "revoked", datetime.now(timezone.utc)
    db.commit()
    audit_service.log_event(EventType.PERMISSION_REVOKE, user_id=current.id, user_role=current.role,
                            record_type="permission", record_id=perm.id, ip_address=client_ip(request))
    return MessageOut(message="Permission revoked")


@router.get("/security-events", response_model=list[SecurityEventOut], summary="Security events")
def security_events(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db),
                    resolved: bool | None = None, limit: int = Query(200, ge=1, le=1000)):
    stmt = select(SecurityEvent).order_by(SecurityEvent.created_at.desc()).limit(limit)
    if resolved is not None:
        stmt = stmt.where(SecurityEvent.resolved.is_(resolved))
    return list(db.execute(stmt).scalars())


@router.post("/security-events/{event_id}/resolve", response_model=MessageOut, summary="Mark a security event resolved")
def resolve_event(event_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_admin),
                  db: Session = Depends(get_db)):
    ev = db.get(SecurityEvent, event_id)
    if ev is None:
        raise NotFound("Event not found")
    ev.resolved, ev.resolved_by = True, current.id
    db.commit()
    _admin_log(current, request, "resolve_security_event", "security_event", ev.id)
    return MessageOut(message="Event resolved")
