from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ai.inference import get_model_service
from app.models import Prediction, XrayRecord
from app.security.hashing import sha256_hex
from app.services import audit_service, secure_storage, xray_service
from app.services.audit_service import EventType
from app.utils.errors import AppError


class IntegrityFailure(AppError):
    status_code = 409
    code = "integrity_failure"

    def __init__(self, message: str, report: dict):
        super().__init__(message)
        self.report = report


def gradcam_aad(prediction_id: uuid.UUID, xray_id: uuid.UUID) -> bytes:
    return f"medsecure:gradcam:{prediction_id}:{xray_id}".encode()


def load_verified_image(db: Session, record: XrayRecord, *, user_id, role, ip) -> tuple[bytes, dict]:
    """Decrypt and verify an X-ray. Audit-logs the decryption and raises IntegrityFailure on any failed check."""
    plaintext, rep = xray_service.decrypt_and_verify(db, record)
    audit_service.log_event(EventType.IMAGE_DECRYPTION, "success" if rep.ok else "failure", user_id=user_id,
                            user_role=role, record_type="xray", record_id=record.id, ip_address=ip,
                            details={"failed_stage": rep.failed_stage} if not rep.ok else None)
    if not rep.ok:
        audit_service.log_security_event(
            "INTEGRITY_FAILURE", "high",
            f"Integrity verification failed for X-ray {record.id} at stage '{rep.failed_stage}'",
            user_id=user_id, ip_address=ip)
        raise IntegrityFailure("Image integrity verification failed; the image was not processed", rep.as_dict())
    return plaintext, rep.as_dict()


def analyze(db: Session, record: XrayRecord, *, user_id: uuid.UUID, role: str, ip: str | None) -> Prediction:
    plaintext, _ = load_verified_image(db, record, user_id=user_id, role=role, ip=ip)
    result = get_model_service().predict(plaintext)
    del plaintext

    pred_id = uuid.uuid4()
    sealed = secure_storage.seal(result.heatmap_png, f"gradcam/{pred_id}.bin", gradcam_aad(pred_id, record.id))
    pred = Prediction(
        id=pred_id, xray_id=record.id, requested_by=user_id, label=result.label, confidence=result.confidence,
        prob_pneumonia=result.prob_pneumonia, is_uncertain=result.is_uncertain, is_demo=result.is_demo,
        model_version=result.model_version, inference_ms=result.inference_ms,
        gradcam_path=sealed.relative_path, gradcam_nonce=sealed.nonce, gradcam_wrapped_key=sealed.wrapped_key,
        gradcam_sha256=sha256_hex(result.heatmap_png), created_at=datetime.now(timezone.utc),
    )
    record.status = "analyzed"
    db.add(pred)
    db.commit()
    db.refresh(pred)
    audit_service.log_event(EventType.AI_PREDICTION, "success", user_id=user_id, user_role=role,
                            record_type="prediction", record_id=pred.id, ip_address=ip,
                            details={"xray_id": str(record.id), "demo": result.is_demo,
                                     "model_version": result.model_version})
    return pred


def load_heatmap(pred: Prediction) -> bytes:
    if not pred.gradcam_path:
        raise AppError("No Grad-CAM available for this prediction", status_code=404, code="not_found")
    try:
        data = secure_storage.unseal(pred.gradcam_path, pred.gradcam_nonce, pred.gradcam_wrapped_key,
                                     gradcam_aad(pred.id, pred.xray_id))
    except secure_storage.StorageIntegrityError as exc:
        raise IntegrityFailure(f"Grad-CAM integrity failure: {exc.message}", {"failed_stage": exc.stage}) from exc
    if pred.gradcam_sha256 and sha256_hex(data) != pred.gradcam_sha256:
        raise IntegrityFailure("Grad-CAM SHA-256 mismatch", {"failed_stage": "sha256"})
    return data
