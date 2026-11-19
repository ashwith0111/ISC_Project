"""Authentication and role-based authorization dependencies.

Every protected endpoint depends on :func:`get_current_user` (it validates the JWT,
checks revocation and checks the account is active) and usually on :func:`require_roles`.
Record-level checks such as "this patient owns this X-ray" or "this doctor holds an
active permission" live in app/services/access_service.py.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timezone

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import RevokedToken, Role, User
from app.security.jwt_tokens import TokenError, decode_access_token
from app.services import audit_service
from app.services.audit_service import EventType
from app.utils.errors import Forbidden, Unauthorized
from app.utils.request import client_ip

bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    user: User
    jti: str
    token_exp: int

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> str:
        return self.user.role


def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Authentication required")
    try:
        payload = decode_access_token(creds.credentials)
    except TokenError as exc:
        raise Unauthorized(str(exc)) from exc

    if db.get(RevokedToken, payload["jti"]) is not None:
        raise Unauthorized("Session has been logged out")
    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise Unauthorized("Invalid token subject") from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise Unauthorized("Account is not active")
    if payload.get("role") != user.role:
        raise Unauthorized("Role changed; please log in again")
    pca = user.password_changed_at
    if pca is not None and pca.tzinfo is None:  # SQLite returns naive UTC datetimes
        pca = pca.replace(tzinfo=timezone.utc)
    if pca is not None and payload["iat"] < int(pca.timestamp()):
        raise Unauthorized("Password changed; please log in again")
    request.state.user_id = user.id
    return CurrentUser(user=user, jti=payload["jti"], token_exp=payload["exp"])


def require_roles(*roles: Role):
    allowed = {r.value for r in roles}

    def _dep(request: Request, current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current.role not in allowed:
            deny(request, current, f"role '{current.role}' attempted {request.method} {request.url.path}")
            raise Forbidden("You do not have permission to access this resource")
        return current

    return _dep


def deny(request: Request | None, current: CurrentUser | None, description: str,
         record_type: str | None = None, record_id=None) -> None:
    """Record an unauthorized access attempt in both the audit log and the security events table."""
    ip = client_ip(request)
    uid = current.id if current else None
    audit_service.log_event(
        EventType.UNAUTHORIZED_ACCESS, "denied", user_id=uid, user_role=current.role if current else None,
        record_type=record_type, record_id=record_id, ip_address=ip,
        details={"path": request.url.path if request else None, "method": request.method if request else None},
    )
    audit_service.log_security_event("UNAUTHORIZED_ACCESS", "medium", description, user_id=uid, ip_address=ip)


require_patient = require_roles(Role.PATIENT)
require_doctor = require_roles(Role.DOCTOR)
require_admin = require_roles(Role.ADMIN)
require_clinical = require_roles(Role.PATIENT, Role.DOCTOR)
require_any = require_roles(Role.PATIENT, Role.DOCTOR, Role.ADMIN)
