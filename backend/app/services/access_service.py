"""Record-level authorization (object ownership / explicit doctor permissions).

Admins manage the platform but by design (least privilege) cannot decrypt medical
images or reports. They can see metadata and integrity status only.
"""
from __future__ import annotations

import uuid

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Doctor, MedicalReport, Patient, PatientDoctorPermission, Prediction, Role, XrayRecord
from app.security.rbac import CurrentUser, deny
from app.utils.errors import Forbidden, NotFound


def patient_for_user(db: Session, user_id: uuid.UUID) -> Patient:
    p = db.execute(select(Patient).where(Patient.user_id == user_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Patient profile not found")
    return p


def doctor_for_user(db: Session, user_id: uuid.UUID) -> Doctor:
    d = db.execute(select(Doctor).where(Doctor.user_id == user_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Doctor profile not found")
    return d


def doctor_has_permission(db: Session, doctor_id: uuid.UUID, patient_id: uuid.UUID) -> bool:
    return db.execute(
        select(PatientDoctorPermission.id).where(
            PatientDoctorPermission.doctor_id == doctor_id,
            PatientDoctorPermission.patient_id == patient_id,
            PatientDoctorPermission.status == "active",
        )
    ).first() is not None


def authorized_patient_ids_for_doctor(db: Session, doctor_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.execute(
        select(PatientDoctorPermission.patient_id).where(
            PatientDoctorPermission.doctor_id == doctor_id, PatientDoctorPermission.status == "active"
        )
    ).scalars())


def can_access_patient(db: Session, current: CurrentUser, patient_id: uuid.UUID, *, clinical: bool) -> bool:
    """clinical=True means access to decrypted medical content (images, reports, analysis)."""
    if current.role == Role.PATIENT.value:
        p = db.execute(select(Patient.id).where(Patient.user_id == current.id)).scalar_one_or_none()
        return p == patient_id
    if current.role == Role.DOCTOR.value:
        d = db.execute(select(Doctor.id).where(Doctor.user_id == current.id)).scalar_one_or_none()
        return d is not None and doctor_has_permission(db, d, patient_id)
    if current.role == Role.ADMIN.value:
        return not clinical
    return False


def ensure_patient_access(db: Session, request: Request, current: CurrentUser, patient_id: uuid.UUID,
                          *, clinical: bool, record_type: str, record_id) -> None:
    if not can_access_patient(db, current, patient_id, clinical=clinical):
        deny(request, current, f"{current.role} denied access to {record_type} {record_id}",
             record_type=record_type, record_id=record_id)
        raise Forbidden("You are not authorized to access this record")


def get_xray_checked(db: Session, request: Request, current: CurrentUser, xray_id: uuid.UUID,
                     *, clinical: bool) -> XrayRecord:
    xr = db.get(XrayRecord, xray_id)
    if xr is None:
        raise NotFound("X-ray record not found")
    ensure_patient_access(db, request, current, xr.patient_id, clinical=clinical, record_type="xray", record_id=xray_id)
    return xr


def get_prediction_checked(db: Session, request: Request, current: CurrentUser, prediction_id: uuid.UUID,
                           *, clinical: bool) -> Prediction:
    pred = db.get(Prediction, prediction_id)
    if pred is None:
        raise NotFound("Prediction not found")
    ensure_patient_access(db, request, current, pred.xray.patient_id, clinical=clinical,
                          record_type="prediction", record_id=prediction_id)
    return pred


def get_report_checked(db: Session, request: Request, current: CurrentUser, report_id: uuid.UUID,
                       *, clinical: bool) -> MedicalReport:
    rep = db.get(MedicalReport, report_id)
    if rep is None:
        raise NotFound("Report not found")
    ensure_patient_access(db, request, current, rep.patient_id, clinical=clinical,
                          record_type="report", record_id=report_id)
    return rep
