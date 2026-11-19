"""Tamper-evident audit logging.

Every entry is chained to the previous one:
    entry_hash = SHA-256(prev_hash || canonical_json(entry fields))
Changing or deleting a past row breaks the chain, and :func:`verify_chain`
reports where. On PostgreSQL a trigger also rejects UPDATE, DELETE and
TRUNCATE on the table (see app/database/triggers.py).

Audit entries are written in their own session and transaction, so a failed or
rolled-back business operation still leaves its audit record.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import session as db_session
from app.models import AuditLog, SecurityEvent
from app.security.hashing import hashes_match, sha256_hex

GENESIS_HASH = "0" * 64
_local_lock = threading.Lock()  # serialises writers for SQLite; Postgres uses an advisory lock


class EventType:
    LOGIN_SUCCESS = "LOGIN_SUCCESS"
    LOGIN_FAILURE = "LOGIN_FAILURE"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    LOGOUT = "LOGOUT"
    REGISTER = "REGISTER"
    PASSWORD_RESET_REQUEST = "PASSWORD_RESET_REQUEST"
    PASSWORD_RESET = "PASSWORD_RESET"
    PASSWORD_CHANGE = "PASSWORD_CHANGE"
    XRAY_UPLOAD = "XRAY_UPLOAD"
    IMAGE_ACCESS = "IMAGE_ACCESS"
    IMAGE_DECRYPTION = "IMAGE_DECRYPTION"
    INTEGRITY_CHECK = "INTEGRITY_CHECK"
    AI_PREDICTION = "AI_PREDICTION"
    REPORT_GENERATION = "REPORT_GENERATION"
    REPORT_DOWNLOAD = "REPORT_DOWNLOAD"
    SIGNATURE_VERIFICATION = "SIGNATURE_VERIFICATION"
    UNAUTHORIZED_ACCESS = "UNAUTHORIZED_ACCESS"
    PERMISSION_GRANT = "PERMISSION_GRANT"
    PERMISSION_REVOKE = "PERMISSION_REVOKE"
    DOCTOR_COMMENT = "DOCTOR_COMMENT"
    ADMIN_ACTION = "ADMIN_ACTION"
    AUDIT_CHAIN_VERIFY = "AUDIT_CHAIN_VERIFY"


def _ts(dt: datetime) -> str:
    if dt.tzinfo is None:  # SQLite returns naive datetimes; values are always stored as UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _canonical(entry: AuditLog) -> str:
    return json.dumps(
        {
            "event_id": str(entry.event_id),
            "user_id": str(entry.user_id) if entry.user_id else None,
            "user_role": entry.user_role,
            "event_type": entry.event_type,
            "result": entry.result,
            "record_type": entry.record_type,
            "record_id": entry.record_id,
            "ip_address": entry.ip_address,
            "details": entry.details,
            "created_at": _ts(entry.created_at),
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def compute_entry_hash(prev_hash: str, entry: AuditLog) -> str:
    return sha256_hex((prev_hash + "|" + _canonical(entry)).encode())


def log_event(
    event_type: str,
    result: str = "success",
    *,
    user_id: uuid.UUID | None = None,
    user_role: str | None = None,
    record_type: str | None = None,
    record_id: Any = None,
    ip_address: str | None = None,
    details: dict | None = None,
) -> AuditLog:
    with _local_lock:
        db: Session = db_session.SessionLocal()
        try:
            if db.bind.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(7243001)"))
            last = db.execute(select(AuditLog.entry_hash).order_by(AuditLog.seq.desc()).limit(1)).scalar()
            entry = AuditLog(
                event_id=uuid.uuid4(),
                user_id=user_id,
                user_role=user_role,
                event_type=event_type,
                result=result,
                record_type=record_type,
                record_id=str(record_id) if record_id is not None else None,
                ip_address=ip_address,
                details=details or None,
                created_at=datetime.now(timezone.utc),
            )
            entry.prev_hash = last or GENESIS_HASH
            entry.entry_hash = compute_entry_hash(entry.prev_hash, entry)
            db.add(entry)
            db.commit()
            return entry
        finally:
            db.close()


def log_security_event(
    event_type: str,
    severity: str,
    description: str,
    *,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> None:
    db: Session = db_session.SessionLocal()
    try:
        db.add(SecurityEvent(event_type=event_type, severity=severity, description=description[:500],
                             user_id=user_id, ip_address=ip_address))
        db.commit()
    finally:
        db.close()


def verify_chain(db: Session) -> dict:
    """Recompute every hash in sequence order. Streams the rows so memory use stays flat."""
    prev = GENESIS_HASH
    count = 0
    for entry in db.execute(select(AuditLog).order_by(AuditLog.seq)).scalars().yield_per(500):
        count += 1
        if not hashes_match(entry.prev_hash, prev):
            return {"intact": False, "entries_checked": count, "broken_at_seq": entry.seq,
                    "reason": "prev_hash does not link to the preceding entry (entry removed or reordered)"}
        if not hashes_match(compute_entry_hash(prev, entry), entry.entry_hash):
            return {"intact": False, "entries_checked": count, "broken_at_seq": entry.seq,
                    "reason": "entry contents do not match their stored hash (entry modified)"}
        prev = entry.entry_hash
    return {"intact": True, "entries_checked": count, "broken_at_seq": None, "head_hash": prev}
