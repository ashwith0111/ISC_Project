"""JWT access tokens (HS256) with expiry, issuer and a unique jti for revocation."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings


class TokenError(Exception):
    pass


@dataclass(frozen=True)
class IssuedToken:
    token: str
    jti: str
    expires_at: datetime


def create_access_token(user_id: uuid.UUID, role: str, *, expires_minutes: int | None = None,
                        secret: str | None = None) -> IssuedToken:
    s = get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes if expires_minutes is not None else s.jwt_expire_minutes)
    jti = uuid.uuid4().hex
    payload = {
        "sub": str(user_id),
        "role": role,
        "jti": jti,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "iss": s.jwt_issuer,
    }
    token = jwt.encode(payload, secret or s.jwt_secret, algorithm=s.jwt_algorithm)
    return IssuedToken(token=token, jti=jti, expires_at=exp)


def decode_access_token(token: str, *, secret: str | None = None) -> dict:
    s = get_settings()
    try:
        return jwt.decode(
            token,
            secret or s.jwt_secret,
            algorithms=[s.jwt_algorithm],  # explicit allow-list: blocks alg=none / alg confusion
            issuer=s.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "jti", "iss"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Session expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid token") from exc
