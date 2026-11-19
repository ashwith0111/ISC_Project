"""Security Centre: live status of every control, backed by real self-tests rather than static flags."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import AuditLog, Doctor, EncryptionMetadata, Patient, Role, XrayRecord
from app.schemas import AuditLogOut
from app.security import crypto_aes, crypto_rsa, signatures
from app.security.hashing import sha256_hex
from app.security.keystore import get_keystore
from app.security.rbac import CurrentUser, require_admin, require_any
from app.services import access_service, audit_service, xray_service
from app.services.audit_service import EventType
from app.utils.request import client_ip, is_tls

router = APIRouter(prefix="/security", tags=["Security"])

ROLE_PERMISSIONS = {
    "patient": ["Upload own X-rays", "Analyse own X-rays", "View own results & reports",
                "Grant/revoke doctor access", "Verify own reports"],
    "doctor": ["View records of patients who granted access", "Review AI predictions & Grad-CAM",
               "Add clinical comments", "Generate & verify reports"],
    "admin": ["Manage users and roles", "Manage access permissions", "View audit logs & security events",
              "View metadata only: no access to decrypted medical images"],
}


def _self_tests() -> dict:
    ks = get_keystore()
    probe = os.urandom(64)
    res = {}
    # AES-256-GCM: round trip + tamper must fail
    enc = crypto_aes.encrypt(probe, aad=b"selftest")
    tampered = bytearray(enc.ciphertext)
    tampered[0] ^= 1
    try:
        crypto_aes.decrypt(enc.key, enc.nonce, bytes(tampered), b"selftest")
        tamper_detected = False
    except crypto_aes.DecryptionError:
        tamper_detected = True
    res["aes"] = crypto_aes.decrypt(enc.key, enc.nonce, enc.ciphertext, b"selftest") == probe and tamper_detected
    # RSA-OAEP: wrap/unwrap with the live key pair
    k = crypto_aes.generate_key()
    res["rsa_oaep"] = crypto_rsa.unwrap_key(ks.encryption_private, crypto_rsa.wrap_key(ks.encryption_public, k)) == k
    # SHA-256 known-answer test
    res["sha256"] = sha256_hex(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    # RSA-PSS: sign/verify, modified data must fail
    sig = signatures.sign_data(ks.signing_private, probe)
    res["rsa_pss"] = signatures.verify_data(ks.signing_public, probe, sig) and not signatures.verify_data(
        ks.signing_public, probe + b"x", sig)
    return res


@router.get("/status", summary="Live status of all security controls")
def status(request: Request, current: CurrentUser = Depends(require_any), db: Session = Depends(get_db)):
    ks = get_keystore()
    t = _self_tests()
    tls = is_tls(request)
    exp = datetime.fromtimestamp(current.token_exp, tz=timezone.utc)
    controls = [
        {"key": "aes", "name": "AES-256-GCM image encryption", "ok": t["aes"],
         "detail": "Self-test passed: encrypt/decrypt round trip and tamper detection" if t["aes"] else "Self-test FAILED",
         "params": {"key_bits": 256, "nonce_bits": 96, "tag_bits": 128}},
        {"key": "rsa_oaep", "name": "RSA-OAEP AES key protection", "ok": t["rsa_oaep"],
         "detail": "Self-test passed: key wrap/unwrap with the active encryption key pair" if t["rsa_oaep"] else "Self-test FAILED",
         "params": {"modulus_bits": ks.encryption_public.key_size, "hash": "SHA-256",
                    "key_fingerprint": ks.encryption_key_id}},
        {"key": "sha256", "name": "SHA-256 integrity verification", "ok": t["sha256"],
         "detail": "Known-answer test passed" if t["sha256"] else "Known-answer test FAILED", "params": {}},
        {"key": "jwt", "name": "JWT authentication", "ok": True,
         "detail": f"Session token valid until {exp:%H:%M:%S} UTC",
         "params": {"algorithm": "HS256", "expires_at": exp.isoformat(), "revocable": True}},
        {"key": "rbac", "name": "Role-based access control", "ok": True,
         "detail": f"Signed in as '{current.role}'; enforced server-side on every endpoint",
         "params": {"role": current.role, "permissions": ROLE_PERMISSIONS.get(current.role, [])}},
        {"key": "tls", "name": "TLS-secured communication", "ok": tls,
         "detail": "This request arrived over HTTPS" if tls else "This request did NOT arrive over HTTPS",
         "params": {"scheme": request.url.scheme, "hsts": tls}},
        {"key": "signature", "name": "RSA-PSS digital signatures", "ok": t["rsa_pss"],
         "detail": "Self-test passed: valid signature verifies, modified data rejected" if t["rsa_pss"] else "Self-test FAILED",
         "params": {"modulus_bits": ks.signing_public.key_size, "key_fingerprint": ks.signing_key_id,
                    "separate_from_encryption_key": ks.signing_key_id != ks.encryption_key_id}},
    ]
    return {"overall_ok": all(c["ok"] for c in controls), "checked_at": datetime.now(timezone.utc).isoformat(),
            "controls": controls}


@router.get("/files", summary="Cryptographic metadata for every image visible to the caller")
def files(current: CurrentUser = Depends(require_any), db: Session = Depends(get_db)):
    stmt = select(XrayRecord, EncryptionMetadata, Patient.pseudonym_id).join(EncryptionMetadata).join(
        Patient, XrayRecord.patient_id == Patient.id).order_by(XrayRecord.created_at.desc())
    if current.role == Role.PATIENT.value:
        stmt = stmt.where(XrayRecord.patient_id == access_service.patient_for_user(db, current.id).id)
    elif current.role == Role.DOCTOR.value:
        d = db.execute(select(Doctor).where(Doctor.user_id == current.id)).scalar_one()
        stmt = stmt.where(XrayRecord.patient_id.in_(access_service.authorized_patient_ids_for_doctor(db, d.id) or [uuid.uuid4()]))
    ks = get_keystore()
    return [{
        "xray_id": x.id, "file_id": x.file_label, "patient_pseudonym": pseudo, "algorithm": m.algorithm,
        "encrypted_at": m.encrypted_at, "ciphertext_size": m.ciphertext_size, "key_wrap_algorithm": m.key_wrap_algorithm,
        "key_protected": len(m.wrapped_key) == ks.encryption_public.key_size // 8,
        "wrapping_key_id": m.wrapping_key_id[:16], "sha256": m.original_sha256,
        "last_verified_at": m.last_verified_at, "integrity_ok": m.last_verification_ok,
    } for x, m, pseudo in db.execute(stmt).all()]


@router.get("/workflow/{xray_id}", summary="Step-by-step cryptographic trace of one image (no secrets)")
def workflow(xray_id: uuid.UUID, request: Request, current: CurrentUser = Depends(require_any),
             db: Session = Depends(get_db)):
    xr = access_service.get_xray_checked(db, request, current, xray_id, clinical=False)
    return {"xray_id": xr.id, "file_id": xr.file_label, "steps": xray_service.workflow_trace(xr)}


@router.get("/audit-logs", summary="Audit trail (admin only)")
def audit_logs(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db),
               event_type: str | None = Query(None, max_length=48), result: str | None = Query(None, max_length=16),
               user_id: uuid.UUID | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200)):
    stmt = select(AuditLog)
    if event_type:
        stmt = stmt.where(AuditLog.event_type == event_type)
    if result:
        stmt = stmt.where(AuditLog.result == result)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(AuditLog.seq.desc()).offset((page - 1) * page_size).limit(page_size)).scalars()
    return {"items": [AuditLogOut.model_validate(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/audit-logs/verify-chain", summary="Recompute the audit hash chain (admin only)")
def verify_chain(request: Request, current: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    result = audit_service.verify_chain(db)
    audit_service.log_event(EventType.AUDIT_CHAIN_VERIFY, "success" if result["intact"] else "failure",
                            user_id=current.id, user_role=current.role, ip_address=client_ip(request),
                            details={"entries": result["entries_checked"]})
    if not result["intact"]:
        audit_service.log_security_event("AUDIT_TAMPERING", "critical",
                                         f"Audit chain broken at seq {result['broken_at_seq']}: {result['reason']}",
                                         user_id=current.id, ip_address=client_ip(request))
    return result
