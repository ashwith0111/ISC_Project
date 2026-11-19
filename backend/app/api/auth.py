from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.serializers import me_out
from app.config import get_settings
from app.database.session import get_db
from app.models import PasswordResetToken, Patient, RevokedToken, Role, User
from app.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MeOut,
    MessageOut,
    RegisterRequest,
    ResetPasswordRequest,
    TokenOut,
    UpdateProfileRequest,
)
from app.security import passwords
from app.security.hashing import sha256_hex
from app.security.jwt_tokens import create_access_token
from app.security.rate_limit import SlidingWindowLimiter
from app.security.rbac import CurrentUser, get_current_user
from app.services import audit_service
from app.services.audit_service import EventType
from app.utils.errors import Conflict, TooManyRequests, Unauthorized, ValidationFailed
from app.utils.request import client_ip

router = APIRouter(prefix="/auth", tags=["Authentication"])
log = logging.getLogger("medsecure.auth")
_s = get_settings()
login_limiter = SlidingWindowLimiter(_s.login_rate_limit_requests, _s.login_rate_limit_window_seconds)
reset_limiter = SlidingWindowLimiter(5, 900)

GENERIC_LOGIN_ERROR = "Invalid email or password"


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _new_pseudonym(db: Session) -> str:
    while True:
        pid = f"PT-{secrets.token_hex(3).upper()}"
        if not db.execute(select(Patient.id).where(Patient.pseudonym_id == pid)).first():
            return pid


@router.post("/register", response_model=MeOut, status_code=201, summary="Self-register a patient account")
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.execute(select(User.id).where(func.lower(User.email) == email)).first():
        raise Conflict("An account with this email already exists")
    user = User(email=email, password_hash=passwords.hash_password(body.password), full_name=body.full_name.strip(),
                role=Role.PATIENT.value)
    db.add(user)
    db.flush()
    db.add(Patient(user_id=user.id, pseudonym_id=_new_pseudonym(db), date_of_birth=body.date_of_birth, sex=body.sex))
    db.commit()
    audit_service.log_event(EventType.REGISTER, user_id=user.id, user_role=user.role, record_type="user",
                            record_id=user.id, ip_address=client_ip(request))
    return me_out(db, user)


@router.post("/login", response_model=TokenOut, summary="Authenticate and receive a JWT access token")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request) or "unknown"
    email = body.email.lower()
    allowed, retry = login_limiter.hit(f"{ip}|{email}")
    ip_allowed, ip_retry = login_limiter.hit(f"ip|{ip}") if allowed else (True, 0)
    if not allowed or not ip_allowed:
        audit_service.log_security_event("LOGIN_RATE_LIMITED", "medium", "Login rate limit exceeded", ip_address=ip)
        raise TooManyRequests(f"Too many login attempts. Try again in {max(retry, ip_retry)} seconds.")

    user = db.execute(select(User).where(func.lower(User.email) == email)).scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if user is None:
        passwords.dummy_verify(body.password)  # equalise timing to prevent user enumeration
        audit_service.log_event(EventType.LOGIN_FAILURE, "failure", ip_address=ip, details={"reason": "unknown_account"})
        raise Unauthorized(GENERIC_LOGIN_ERROR)

    locked_until = _aware(user.locked_until)
    if locked_until and locked_until > now:
        passwords.dummy_verify(body.password)
        audit_service.log_event(EventType.LOGIN_FAILURE, "denied", user_id=user.id, user_role=user.role,
                                ip_address=ip, details={"reason": "account_locked"})
        minutes = max(1, int((locked_until - now).total_seconds() // 60) + 1)
        raise Unauthorized(f"Account temporarily locked after repeated failed logins. Try again in {minutes} minute(s).")

    if not passwords.verify_password(user.password_hash, body.password):
        user.failed_login_attempts += 1
        reason = "bad_password"
        if user.failed_login_attempts >= s.login_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=s.lockout_minutes)
            user.failed_login_attempts = 0
            reason = "locked"
            audit_service.log_event(EventType.ACCOUNT_LOCKED, "success", user_id=user.id, user_role=user.role,
                                    record_type="user", record_id=user.id, ip_address=ip)
            audit_service.log_security_event(
                "BRUTE_FORCE_LOCKOUT", "high",
                f"Account locked for {s.lockout_minutes} min after {s.login_max_failed_attempts} failed logins",
                user_id=user.id, ip_address=ip)
        db.commit()
        audit_service.log_event(EventType.LOGIN_FAILURE, "failure", user_id=user.id, user_role=user.role,
                                ip_address=ip, details={"reason": reason})
        raise Unauthorized(GENERIC_LOGIN_ERROR)

    if not user.is_active:
        audit_service.log_event(EventType.LOGIN_FAILURE, "denied", user_id=user.id, user_role=user.role,
                                ip_address=ip, details={"reason": "inactive"})
        raise Unauthorized("This account has been disabled. Contact an administrator.")

    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(body.password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()
    login_limiter.reset(f"{ip}|{email}")
    issued = create_access_token(user.id, user.role)
    audit_service.log_event(EventType.LOGIN_SUCCESS, user_id=user.id, user_role=user.role, ip_address=ip)
    return TokenOut(access_token=issued.token, expires_at=issued.expires_at, user=me_out(db, user))


@router.post("/logout", response_model=MessageOut, summary="Revoke the current access token")
def logout(request: Request, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    db.add(RevokedToken(jti=current.jti, user_id=current.id,
                        expires_at=datetime.fromtimestamp(current.token_exp, tz=timezone.utc)))
    # Housekeeping: drop revocations for tokens that have expired anyway
    db.query(RevokedToken).filter(RevokedToken.expires_at < datetime.now(timezone.utc)).delete()
    db.commit()
    audit_service.log_event(EventType.LOGOUT, user_id=current.id, user_role=current.role, ip_address=client_ip(request))
    return MessageOut(message="Logged out")


@router.get("/me", response_model=MeOut, summary="Current user profile")
def me(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return me_out(db, current.user)


@router.patch("/me", response_model=MeOut, summary="Update own profile")
def update_me(body: UpdateProfileRequest, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    current.user.full_name = body.full_name.strip()
    db.commit()
    return me_out(db, current.user)


@router.post("/change-password", response_model=MessageOut, summary="Change own password (invalidates sessions)")
def change_password(body: ChangePasswordRequest, request: Request, current: CurrentUser = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not passwords.verify_password(current.user.password_hash, body.current_password):
        audit_service.log_event(EventType.PASSWORD_CHANGE, "failure", user_id=current.id, user_role=current.role,
                                ip_address=client_ip(request))
        raise ValidationFailed("Current password is incorrect")
    if body.current_password == body.new_password:
        raise ValidationFailed("New password must differ from the current password")
    current.user.password_hash = passwords.hash_password(body.new_password)
    current.user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    audit_service.log_event(EventType.PASSWORD_CHANGE, user_id=current.id, user_role=current.role,
                            ip_address=client_ip(request))
    return MessageOut(message="Password changed. Please sign in again.")


@router.post("/forgot-password", response_model=MessageOut, summary="Request a one-time password reset link")
def forgot_password(body: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request) or "unknown"
    allowed, _ = reset_limiter.hit(ip)
    generic = MessageOut(message="If an account exists for this email, a reset link has been issued.")
    if not allowed:
        raise TooManyRequests("Too many reset requests; try again later")
    user = db.execute(select(User).where(func.lower(User.email) == body.email.lower())).scalar_one_or_none()
    if user is None or not user.is_active:
        return generic
    raw = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(user_id=user.id, token_hash=sha256_hex(raw.encode()),
                              expires_at=datetime.now(timezone.utc) + timedelta(minutes=15)))
    db.commit()
    audit_service.log_event(EventType.PASSWORD_RESET_REQUEST, user_id=user.id, user_role=user.role, ip_address=ip)
    # No mail server in this demo: the link goes to the server console (never to the API response).
    log.warning("PASSWORD RESET LINK for %s (valid 15 min): %s/reset-password?token=%s",
                user.email, get_settings().frontend_url, raw)
    print(f"\n[MedSecure] Password reset link for {user.email}: {get_settings().frontend_url}/reset-password?token={raw}\n",
          flush=True)
    return generic


@router.post("/reset-password", response_model=MessageOut, summary="Reset password with a one-time token")
def reset_password(body: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    tok = db.execute(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == sha256_hex(body.token.encode()))).scalar_one_or_none()
    if tok is None or tok.used_at is not None or _aware(tok.expires_at) < now:
        audit_service.log_event(EventType.PASSWORD_RESET, "failure", ip_address=client_ip(request))
        raise ValidationFailed("Reset link is invalid or has expired")
    user = db.get(User, tok.user_id)
    user.password_hash = passwords.hash_password(body.new_password)
    user.password_changed_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    tok.used_at = now
    db.commit()
    audit_service.log_event(EventType.PASSWORD_RESET, user_id=user.id, user_role=user.role, ip_address=client_ip(request))
    return MessageOut(message="Password has been reset. You can now sign in.")
