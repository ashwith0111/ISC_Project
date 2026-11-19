from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Role(str, enum.Enum):
    PATIENT = "patient"
    DOCTOR = "doctor"
    ADMIN = "admin"


TS = DateTime(timezone=True)


# ---------------------------------------------------------------- identity
class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))  # Argon2id encoded hash, never plaintext
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(16), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    password_changed_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)

    patient: Mapped[Patient | None] = relationship(back_populates="user", uselist=False)
    doctor: Mapped[Doctor | None] = relationship(back_populates="user", uselist=False)


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    pseudonym_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)  # e.g. PT-7F3A9C
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    sex: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    user: Mapped[User] = relationship(back_populates="patient")


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    license_number: Mapped[str] = mapped_column(String(64), unique=True)
    specialization: Mapped[str] = mapped_column(String(120), default="Radiology")
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    user: Mapped[User] = relationship(back_populates="doctor")


class PatientDoctorPermission(Base):
    __tablename__ = "patient_doctor_permissions"
    __table_args__ = (UniqueConstraint("patient_id", "doctor_id", name="uq_patient_doctor"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctors.id", ondelete="CASCADE"), index=True)
    granted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | revoked
    granted_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)

    patient: Mapped[Patient] = relationship()
    doctor: Mapped[Doctor] = relationship()


# ---------------------------------------------------------------- imaging
class XrayRecord(Base):
    __tablename__ = "xray_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    file_label: Mapped[str] = mapped_column(String(64))  # e.g. XR-20261105-AB12; original filename not kept
    content_type: Mapped[str] = mapped_column(String(32))
    original_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    upload_sha256: Mapped[str] = mapped_column(String(64))  # hash of the bytes received over the wire
    client_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # browser-computed hash
    status: Mapped[str] = mapped_column(String(24), default="encrypted")  # encrypted | analyzed
    quality_warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)

    patient: Mapped[Patient] = relationship()
    encryption: Mapped[EncryptionMetadata] = relationship(back_populates="xray", uselist=False)
    predictions: Mapped[list[Prediction]] = relationship(
        back_populates="xray", order_by="Prediction.created_at.desc()"
    )


class EncryptionMetadata(Base):
    """Encryption parameters for one encrypted image. Stores no plaintext key."""

    __tablename__ = "encryption_metadata"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    xray_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("xray_records.id", ondelete="CASCADE"), unique=True)
    algorithm: Mapped[str] = mapped_column(String(32), default="AES-256-GCM")
    storage_path: Mapped[str] = mapped_column(String(255))  # relative to STORAGE_DIR
    nonce: Mapped[bytes] = mapped_column(LargeBinary)  # 96-bit GCM nonce
    tag_length: Mapped[int] = mapped_column(Integer, default=16)  # tag is appended to the ciphertext
    aad: Mapped[str] = mapped_column(String(160))  # associated data binding ciphertext to record & patient
    ciphertext_size: Mapped[int] = mapped_column(Integer)
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)  # AES key encrypted with RSA-OAEP
    key_wrap_algorithm: Mapped[str] = mapped_column(String(48))
    wrapping_key_id: Mapped[str] = mapped_column(String(64))  # SHA-256 fingerprint of recipient public key
    original_sha256: Mapped[str] = mapped_column(String(64))  # reference hash of the stored plaintext
    hash_signature: Mapped[bytes] = mapped_column(LargeBinary)  # RSA-PSS signature protecting the hash
    hash_signing_key_id: Mapped[str] = mapped_column(String(64))
    encrypted_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
    last_verified_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    last_verification_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    xray: Mapped[XrayRecord] = relationship(back_populates="encryption")


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    xray_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("xray_records.id", ondelete="CASCADE"), index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(String(16))  # NORMAL | PNEUMONIA
    confidence: Mapped[float] = mapped_column(Float)
    prob_pneumonia: Mapped[float] = mapped_column(Float)
    is_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    model_version: Mapped[str] = mapped_column(String(64))
    inference_ms: Mapped[int] = mapped_column(Integer, default=0)
    # Grad-CAM heatmap (RGBA PNG), encrypted at rest the same way as the X-ray
    gradcam_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    gradcam_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    gradcam_wrapped_key: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    gradcam_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)

    xray: Mapped[XrayRecord] = relationship(back_populates="predictions")


class DoctorComment(Base):
    __tablename__ = "doctor_comments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    xray_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("xray_records.id", ondelete="CASCADE"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("doctors.id", ondelete="CASCADE"), index=True)
    comment: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    doctor: Mapped[Doctor] = relationship()


# ---------------------------------------------------------------- reports
class MedicalReport(Base):
    __tablename__ = "medical_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    prediction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    xray_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("xray_records.id", ondelete="CASCADE"), index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    generated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # PDF is encrypted at rest (AES-256-GCM, key wrapped with RSA-OAEP)
    storage_path: Mapped[str] = mapped_column(String(255))
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    wrapped_key: Mapped[bytes] = mapped_column(LargeBinary)
    pdf_sha256: Mapped[str] = mapped_column(String(64))
    file_size: Mapped[int] = mapped_column(Integer)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)

    signature: Mapped[DigitalSignature] = relationship(back_populates="report", uselist=False)
    prediction: Mapped[Prediction] = relationship()
    patient: Mapped[Patient] = relationship()


class DigitalSignature(Base):
    __tablename__ = "digital_signatures"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medical_reports.id", ondelete="CASCADE"), unique=True)
    algorithm: Mapped[str] = mapped_column(String(48))
    signed_sha256: Mapped[str] = mapped_column(String(64))
    signature: Mapped[bytes] = mapped_column(LargeBinary)
    signing_key_id: Mapped[str] = mapped_column(String(64), index=True)  # public key fingerprint (reference)
    public_key_pem: Mapped[str] = mapped_column(Text)  # public half only
    signer_identity: Mapped[str] = mapped_column(String(120))
    signed_at: Mapped[datetime] = mapped_column(TS, default=utcnow)

    report: Mapped[MedicalReport] = relationship(back_populates="signature")


# ---------------------------------------------------------------- monitoring
class AuditLog(Base):
    """Append-only, hash-chained audit trail. Holds identifiers only, never medical content."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_event_type_created", "event_type", "created_at"),)

    seq: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    user_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    event_type: Mapped[str] = mapped_column(String(48))
    result: Mapped[str] = mapped_column(String(16))  # success | failure | denied
    record_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    record_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)


class SecurityEvent(Base):
    __tablename__ = "security_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    event_type: Mapped[str] = mapped_column(String(48), index=True)
    severity: Mapped[str] = mapped_column(String(16))  # low | medium | high | critical
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(500))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow, index=True)


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    expires_at: Mapped[datetime] = mapped_column(TS)
    revoked_at: Mapped[datetime] = mapped_column(TS, default=utcnow)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256 of the token; raw token never stored
    expires_at: Mapped[datetime] = mapped_column(TS)
    used_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=utcnow)
