"""Pydantic request/response schemas. Response models never include key material or password hashes."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.security.passwords import password_policy_errors


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _check_password(v: str) -> str:
    errs = password_policy_errors(v)
    if errs:
        raise ValueError("Password must contain " + ", ".join(errs))
    return v


# ---------------------------------------------------------------- auth
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120, pattern=r"^[\w .,'\-]+$")
    date_of_birth: date | None = None
    sex: Literal["female", "male", "other", "undisclosed"] | None = None

    check_pw = field_validator("password")(_check_password)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class MeOut(UserOut):
    patient_pseudonym: str | None = None
    patient_id: uuid.UUID | None = None
    doctor_id: uuid.UUID | None = None
    specialization: str | None = None
    license_number: str | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: MeOut


class UpdateProfileRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120, pattern=r"^[\w .,'\-]+$")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=10, max_length=128)
    check_pw = field_validator("new_password")(_check_password)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)
    check_pw = field_validator("new_password")(_check_password)


class MessageOut(BaseModel):
    message: str


# ---------------------------------------------------------------- xray / AI
class EncryptionOut(ORM):
    algorithm: str
    key_wrap_algorithm: str
    wrapping_key_id: str
    hash_signing_key_id: str
    original_sha256: str
    ciphertext_size: int
    tag_length: int
    encrypted_at: datetime
    last_verified_at: datetime | None
    last_verification_ok: bool | None


class PredictionOut(ORM):
    id: uuid.UUID
    xray_id: uuid.UUID
    label: str
    confidence: float
    prob_pneumonia: float
    is_uncertain: bool
    is_demo: bool
    model_version: str
    inference_ms: int
    created_at: datetime


class XrayOut(ORM):
    id: uuid.UUID
    patient_id: uuid.UUID
    file_label: str
    content_type: str
    original_size: int
    width: int
    height: int
    status: str
    upload_sha256: str
    client_sha256: str | None
    quality_warnings: list[str] | None
    created_at: datetime
    encryption: EncryptionOut | None = None
    latest_prediction: PredictionOut | None = None
    patient_pseudonym: str | None = None
    report_id: uuid.UUID | None = None


class PredictRequest(BaseModel):
    xray_id: uuid.UUID


class CommentRequest(BaseModel):
    comment: str = Field(min_length=2, max_length=2000)


class CommentOut(BaseModel):
    id: uuid.UUID
    xray_id: uuid.UUID
    doctor_name: str
    comment: str
    created_at: datetime


# ---------------------------------------------------------------- reports
class GenerateReportRequest(BaseModel):
    prediction_id: uuid.UUID


class SignatureOut(ORM):
    algorithm: str
    signed_sha256: str
    signing_key_id: str
    signer_identity: str
    signed_at: datetime


class ReportOut(ORM):
    id: uuid.UUID
    report_number: str
    prediction_id: uuid.UUID
    xray_id: uuid.UUID
    patient_id: uuid.UUID
    pdf_sha256: str
    file_size: int
    is_demo: bool
    created_at: datetime
    signature: SignatureOut | None = None
    label: str | None = None
    confidence: float | None = None
    patient_pseudonym: str | None = None


# ---------------------------------------------------------------- admin
class AdminCreateUser(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120, pattern=r"^[\w .,'\-]+$")
    password: str = Field(min_length=10, max_length=128)
    role: Literal["doctor", "admin", "patient"]
    license_number: str | None = Field(default=None, max_length=64)
    specialization: str | None = Field(default=None, max_length=120)
    check_pw = field_validator("password")(_check_password)


class AdminUpdateUser(BaseModel):
    is_active: bool | None = None
    unlock: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class PermissionRequest(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID


class GrantDoctorRequest(BaseModel):
    doctor_id: uuid.UUID


class AuditLogOut(ORM):
    seq: int
    event_id: uuid.UUID
    user_id: uuid.UUID | None
    user_role: str | None
    event_type: str
    result: str
    record_type: str | None
    record_id: str | None
    ip_address: str | None
    details: dict | None
    created_at: datetime
    prev_hash: str
    entry_hash: str


class SecurityEventOut(ORM):
    id: uuid.UUID
    event_type: str
    severity: str
    user_id: uuid.UUID | None
    ip_address: str | None
    description: str
    resolved: bool
    created_at: datetime


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
