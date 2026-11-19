"""Secure X-ray lifecycle: validate -> hash -> encrypt -> wrap key -> sign hash -> store,
and the reverse: verify the hash signature -> unwrap -> GCM decrypt -> re-hash -> compare."""
from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import EncryptionMetadata, Patient, XrayRecord
from app.security import crypto_rsa, signatures
from app.security.crypto_aes import ALGORITHM as AES_ALG
from app.security.hashing import hashes_match, sha256_bytes, sha256_hex
from app.security.keystore import get_keystore
from app.services import image_validation, secure_storage
from app.utils.errors import ValidationFailed


def xray_aad(xray_id: uuid.UUID, patient_id: uuid.UUID) -> bytes:
    return f"medsecure:xray:{xray_id}:{patient_id}".encode()


def hash_binding_digest(xray_id: uuid.UUID, patient_id: uuid.UUID, sha256: str) -> bytes:
    """The value the signing key signs: the reference hash bound to its record and patient,
    so a valid (hash, signature) pair cannot be copied onto another record."""
    return sha256_bytes(f"medsecure:xray-hash:v1:{xray_id}:{patient_id}:{sha256}".encode())


def upload_xray(db: Session, *, patient: Patient, uploader_id: uuid.UUID, data: bytes,
                client_sha256: str | None) -> XrayRecord:
    s = get_settings()
    upload_hash = sha256_hex(data)
    if client_sha256 and not hashes_match(client_sha256, upload_hash):
        raise ValidationFailed("Transfer integrity check failed: the hash computed in the browser does not "
                               "match the hash of the bytes the server received")

    img = image_validation.validate_xray(data, s.max_upload_bytes)
    ks = get_keystore()
    xray_id = uuid.uuid4()
    plaintext = img.png_bytes
    reference_hash = sha256_hex(plaintext)
    aad = xray_aad(xray_id, patient.id)
    sealed = secure_storage.seal(plaintext, f"xrays/{xray_id}.bin", aad)
    hash_sig = signatures.sign_digest(ks.signing_private, hash_binding_digest(xray_id, patient.id, reference_hash))

    now = datetime.now(timezone.utc)
    record = XrayRecord(
        id=xray_id,
        patient_id=patient.id,
        uploaded_by=uploader_id,
        file_label=f"XR-{now:%Y%m%d}-{secrets.token_hex(3).upper()}",
        content_type=img.content_type,
        original_size=len(data),
        width=img.width,
        height=img.height,
        upload_sha256=upload_hash,
        client_sha256=client_sha256.lower() if client_sha256 else None,
        quality_warnings=img.warnings or None,
        status="encrypted",
        created_at=now,
    )
    record.encryption = EncryptionMetadata(
        algorithm=AES_ALG,
        storage_path=sealed.relative_path,
        nonce=sealed.nonce,
        tag_length=16,
        aad=aad.decode(),
        ciphertext_size=sealed.ciphertext_size,
        wrapped_key=sealed.wrapped_key,
        key_wrap_algorithm="RSA-OAEP-3072-SHA256",
        wrapping_key_id=sealed.wrapping_key_id,
        original_sha256=reference_hash,
        hash_signature=hash_sig,
        hash_signing_key_id=ks.signing_key_id,
        encrypted_at=now,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@dataclass
class IntegrityStep:
    key: str
    name: str
    ok: bool
    detail: str


@dataclass
class IntegrityReport:
    ok: bool
    steps: list[IntegrityStep] = field(default_factory=list)
    reference_sha256: str = ""
    computed_sha256: str | None = None
    failed_stage: str | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "reference_sha256": self.reference_sha256,
            "computed_sha256": self.computed_sha256,
            "failed_stage": self.failed_stage,
            "checked_at": self.checked_at.isoformat(),
            "steps": [s.__dict__ for s in self.steps],
        }


def decrypt_and_verify(db: Session, record: XrayRecord) -> tuple[bytes | None, IntegrityReport]:
    """Run the full verification pipeline. Returns (plaintext or None, report).
    The plaintext only ever lives in memory."""
    meta = record.encryption
    ks = get_keystore()
    rep = IntegrityReport(ok=False, reference_sha256=meta.original_sha256)

    def fail(stage: str):
        rep.failed_stage = stage
        _persist(db, meta, False)
        return None, rep

    # 1. Reference hash must carry a valid signature (protects the hash itself)
    sig_ok = signatures.verify_digest(
        ks.signing_public, hash_binding_digest(record.id, record.patient_id, meta.original_sha256), meta.hash_signature
    ) and hashes_match(meta.hash_signing_key_id, ks.signing_key_id)
    rep.steps.append(IntegrityStep("hash_signature", "Reference hash signature (RSA-PSS)", sig_ok,
                                   "Stored SHA-256 reference is authentic" if sig_ok
                                   else "Stored reference hash was modified or signed by an unknown key"))
    if not sig_ok:
        return fail("hash_signature")

    # 2-3. Unwrap AES key (RSA-OAEP) and decrypt + authenticate (AES-GCM)
    try:
        plaintext = secure_storage.unseal(meta.storage_path, meta.nonce, meta.wrapped_key,
                                          xray_aad(record.id, record.patient_id))
    except secure_storage.StorageIntegrityError as exc:
        if exc.stage == "storage":
            rep.steps.append(IntegrityStep("storage", "Encrypted file retrieval", False, exc.message))
        elif exc.stage == "key_unwrap":
            rep.steps.append(IntegrityStep("key_unwrap", "AES key unwrap (RSA-OAEP)", False, exc.message))
        else:
            rep.steps.append(IntegrityStep("key_unwrap", "AES key unwrap (RSA-OAEP)", True, "AES-256 key recovered"))
            rep.steps.append(IntegrityStep("aes_gcm", "AES-GCM authentication", False, exc.message))
        return fail(exc.stage)
    rep.steps.append(IntegrityStep("key_unwrap", "AES key unwrap (RSA-OAEP)", True, "AES-256 key recovered"))
    rep.steps.append(IntegrityStep("aes_gcm", "AES-GCM authentication", True,
                                   "128-bit authentication tag valid: ciphertext and AAD untampered"))

    # 4-5. Recompute SHA-256 and compare (constant time)
    computed = sha256_hex(plaintext)
    rep.computed_sha256 = computed
    match = hashes_match(computed, meta.original_sha256)
    rep.steps.append(IntegrityStep("sha256", "SHA-256 integrity comparison", match,
                                   "Recomputed hash matches the reference" if match
                                   else "Recomputed hash differs from the reference"))
    if not match:
        return fail("sha256")
    rep.ok = True
    _persist(db, meta, True)
    return plaintext, rep


def _persist(db: Session, meta: EncryptionMetadata, ok: bool) -> None:
    meta.last_verified_at = datetime.now(timezone.utc)
    meta.last_verification_ok = ok
    db.commit()


def workflow_trace(record: XrayRecord) -> list[dict]:
    """Describe each cryptographic step and its public parameters. Never includes key material."""
    m = record.encryption
    ks = get_keystore()
    return [
        {"step": 1, "title": "Upload received & validated",
         "detail": f"{record.content_type}, {record.original_size:,} bytes, {record.width}x{record.height}px; "
                   "file signature checked, re-encoded to PNG (metadata stripped)"},
        {"step": 2, "title": "Transfer integrity",
         "detail": "Browser SHA-256 matched server SHA-256" if record.client_sha256 else "No browser hash supplied",
         "value": record.upload_sha256[:16] + "…"},
        {"step": 3, "title": "Reference hash (SHA-256)", "detail": "Hash of the canonical plaintext image",
         "value": m.original_sha256},
        {"step": 4, "title": "Reference hash signed (RSA-PSS)",
         "detail": f"Signature length {len(m.hash_signature)} bytes, signing key {m.hash_signing_key_id[:16]}…"},
        {"step": 5, "title": "Image encrypted (AES-256-GCM)",
         "detail": f"Fresh random 256-bit key and 96-bit nonce; ciphertext {m.ciphertext_size:,} bytes incl. 16-byte tag",
         "value": "nonce " + m.nonce.hex()},
        {"step": 6, "title": "Associated data bound", "detail": "AAD ties the ciphertext to this record and patient",
         "value": m.aad},
        {"step": 7, "title": "AES key wrapped (RSA-OAEP-SHA256)",
         "detail": f"Wrapped key {len(m.wrapped_key)} bytes for recipient key {m.wrapping_key_id[:16]}…; "
                   "plaintext AES key discarded",
         "value": "recipient key matches active key" if m.wrapping_key_id == ks.encryption_key_id
                  else "recipient key was rotated"},
        {"step": 8, "title": "Stored", "detail": f"Ciphertext at storage/{m.storage_path}; metadata in encryption_metadata",
         "value": m.encrypted_at.isoformat()},
    ]
