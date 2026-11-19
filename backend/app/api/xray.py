from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.serializers import comment_out, xray_out
from app.config import get_settings
from app.database.session import get_db
from app.models import DoctorComment, Role
from app.schemas import CommentOut, CommentRequest, PredictionOut, XrayOut
from app.security.rbac import CurrentUser, require_any, require_clinical, require_doctor, require_patient
from app.services import access_service, analysis_service, audit_service, xray_service
from app.services.audit_service import EventType
from app.utils.errors import ValidationFailed
from app.utils.request import client_ip

router = APIRouter(prefix="/xray", tags=["X-ray"])
HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


@router.post("/upload", response_model=XrayOut, status_code=201,
             summary="Upload a chest X-ray: validated, hashed, AES-256-GCM encrypted, key wrapped with RSA-OAEP")
async def upload(request: Request, file: UploadFile = File(...), client_sha256: str | None = Form(default=None),
                 current: CurrentUser = Depends(require_patient), db: Session = Depends(get_db)):
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ValidationFailed(f"File exceeds the {limit // (1024 * 1024)} MB limit")
    if client_sha256 is not None and not HEX64.match(client_sha256):
        raise ValidationFailed("client_sha256 must be a 64-character hex SHA-256 digest")
    patient = access_service.patient_for_user(db, current.id)
    ip = client_ip(request)
    try:
        record = xray_service.upload_xray(db, patient=patient, uploader_id=current.id, data=data,
                                          client_sha256=client_sha256)
    except ValidationFailed as exc:
        audit_service.log_event(EventType.XRAY_UPLOAD, "failure", user_id=current.id, user_role=current.role,
                                ip_address=ip, details={"reason": exc.message[:120]})
        raise
    audit_service.log_event(EventType.XRAY_UPLOAD, user_id=current.id, user_role=current.role, record_type="xray",
                            record_id=record.id, ip_address=ip,
                            details={"size": record.original_size, "algorithm": "AES-256-GCM"})
    return xray_out(db, record)


@router.get("/{xray_id}", response_model=XrayOut, summary="X-ray record metadata")
def get_xray(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_any),
             db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=False)
    return xray_out(db, xr)


@router.get("/{xray_id}/image", summary="Decrypted image (verified before release)",
            responses={200: {"content": {"image/png": {}}}})
def get_image(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_clinical),
              db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=True)
    ip = client_ip(request)
    png, _ = analysis_service.load_verified_image(db, xr, user_id=current.id, role=current.role, ip=ip)
    audit_service.log_event(EventType.IMAGE_ACCESS, user_id=current.id, user_role=current.role, record_type="xray",
                            record_id=xr.id, ip_address=ip)
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store", "X-Image-SHA256": xr.encryption.original_sha256})


@router.post("/{xray_id}/analyze", response_model=PredictionOut, summary="Verify, decrypt and run AI analysis")
def analyze(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_clinical),
            db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=True)
    return analysis_service.analyze(db, xr, user_id=current.id, role=current.role, ip=client_ip(request))


@router.get("/{xray_id}/integrity", summary="Run the full integrity verification pipeline (no image returned)")
def integrity(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_any),
              db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=False)
    plaintext, rep = xray_service.decrypt_and_verify(db, xr)
    del plaintext
    ip = client_ip(request)
    audit_service.log_event(EventType.INTEGRITY_CHECK, "success" if rep.ok else "failure", user_id=current.id,
                            user_role=current.role, record_type="xray", record_id=xr.id, ip_address=ip,
                            details={"failed_stage": rep.failed_stage} if not rep.ok else None)
    if not rep.ok:
        audit_service.log_security_event("INTEGRITY_FAILURE", "high",
                                         f"Integrity check failed for X-ray {xr.id} at stage '{rep.failed_stage}'",
                                         user_id=current.id, ip_address=ip)
    return rep.as_dict()


@router.get("/{xray_id}/comments", response_model=list[CommentOut], summary="Clinician comments on an X-ray")
def list_comments(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_clinical),
                  db: Session = Depends(get_db)):
    access_service.get_xray_checked(db, request, current, xray_id, clinical=True)
    rows = db.execute(select(DoctorComment).where(DoctorComment.xray_id == xray_id)
                      .order_by(DoctorComment.created_at.desc())).scalars()
    return [comment_out(c) for c in rows]


@router.post("/{xray_id}/comments", response_model=CommentOut, status_code=201, summary="Add a doctor comment")
def add_comment(xray_id: uuid.UUID, body: CommentRequest, request: Request,
                current: CurrentUser = Depends(require_doctor), db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=True)
    doctor = access_service.doctor_for_user(db, current.id)
    c = DoctorComment(xray_id=xr.id, doctor_id=doctor.id, comment=body.comment.strip())
    db.add(c)
    db.commit()
    db.refresh(c)
    audit_service.log_event(EventType.DOCTOR_COMMENT, user_id=current.id, user_role=Role.DOCTOR.value,
                            record_type="xray", record_id=xr.id, ip_address=client_ip(request))
    return comment_out(c)
