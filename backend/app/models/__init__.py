"""SQLAlchemy ORM models. Importing this package registers every table on Base.metadata."""
from app.models.entities import (  # noqa: F401
    AuditLog,
    Doctor,
    DoctorComment,
    DigitalSignature,
    EncryptionMetadata,
    MedicalReport,
    PasswordResetToken,
    Patient,
    PatientDoctorPermission,
    Prediction,
    RevokedToken,
    Role,
    SecurityEvent,
    User,
    XrayRecord,
)
