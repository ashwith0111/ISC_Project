from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Doctor, DoctorComment, MedicalReport, Patient, User, XrayRecord
from app.schemas import CommentOut, MeOut, PredictionOut, ReportOut, XrayOut


def me_out(db: Session, user: User) -> MeOut:
    out = MeOut.model_validate(user)
    if user.role == "patient":
        p = db.execute(select(Patient).where(Patient.user_id == user.id)).scalar_one_or_none()
        if p:
            out.patient_pseudonym, out.patient_id = p.pseudonym_id, p.id
    elif user.role == "doctor":
        d = db.execute(select(Doctor).where(Doctor.user_id == user.id)).scalar_one_or_none()
        if d:
            out.doctor_id, out.specialization, out.license_number = d.id, d.specialization, d.license_number
    return out


def xray_out(db: Session, xr: XrayRecord) -> XrayOut:
    out = XrayOut.model_validate(xr)
    if xr.predictions:
        out.latest_prediction = PredictionOut.model_validate(xr.predictions[0])
        rep = db.execute(select(MedicalReport.id).where(MedicalReport.prediction_id == xr.predictions[0].id)
                         .order_by(MedicalReport.created_at.desc()).limit(1)).scalar()
        out.report_id = rep
    out.patient_pseudonym = xr.patient.pseudonym_id if xr.patient else None
    return out


def report_out(rep: MedicalReport) -> ReportOut:
    out = ReportOut.model_validate(rep)
    if rep.prediction:
        out.label, out.confidence = rep.prediction.label, rep.prediction.confidence
    out.patient_pseudonym = rep.patient.pseudonym_id if rep.patient else None
    return out


def comment_out(c: DoctorComment) -> CommentOut:
    return CommentOut(id=c.id, xray_id=c.xray_id, doctor_name=c.doctor.user.full_name, comment=c.comment,
                      created_at=c.created_at)
