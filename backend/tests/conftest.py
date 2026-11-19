"""Test configuration.

Uses PostgreSQL when TEST_DATABASE_URL is set (the schema is recreated and the
append-only audit trigger is installed). Otherwise it falls back to a temporary
SQLite file, and the PostgreSQL-only trigger tests are skipped.
Keys, storage and the (absent) model live in a temporary directory, so the AI runs in demo mode.
"""
import io
import os
import secrets
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

_TMP = Path(tempfile.mkdtemp(prefix="medsecure-test-"))
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["KEY_PASSPHRASE"] = secrets.token_urlsafe(24)
os.environ["KEYS_DIR"] = str(_TMP / "keys")
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["MODEL_PATH"] = str(_TMP / "no_model.pt")
os.environ["LOGIN_RATE_LIMIT_REQUESTS"] = "1000"

from app.config import get_settings  # noqa: E402
from app.security.keystore import KeyStore  # noqa: E402

KeyStore.generate(get_settings().keys_dir, get_settings().key_passphrase)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.models  # noqa: E402,F401
from app.database.session import Base, SessionLocal, engine  # noqa: E402
from app.database.triggers import AUDIT_APPEND_ONLY_SQL  # noqa: E402
from app.main import app  # noqa: E402

IS_POSTGRES = engine.dialect.name == "postgresql"
PASSWORD = "Str0ng!Passw0rd"


def _create_schema() -> None:
    if IS_POSTGRES:
        with engine.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    Base.metadata.create_all(engine)
    if IS_POSTGRES:
        with engine.begin() as c:
            for stmt in AUDIT_APPEND_ONLY_SQL:
                c.execute(text(stmt))


_create_schema()


@pytest.fixture(scope="session")
def client():
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}.{uuid.uuid4().hex[:10]}@test.example"


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def register_and_login(client, prefix: str = "patient") -> tuple[str, dict]:
    email = unique_email(prefix)
    r = client.post("/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Test Patient"})
    assert r.status_code == 201, r.text
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"], r.json()["user"]


def create_staff(role: str, prefix: str) -> tuple[str, str]:
    """Create a doctor/admin directly in the DB; returns (email, user_id)."""
    from app.models import Doctor, User
    from app.security.passwords import hash_password

    s = SessionLocal()
    email = unique_email(prefix)
    u = User(email=email, full_name=f"Test {role.title()}", role=role, password_hash=hash_password(PASSWORD))
    s.add(u)
    s.flush()
    if role == "doctor":
        s.add(Doctor(user_id=u.id, license_number=f"LIC-{uuid.uuid4().hex[:8]}"))
    s.commit()
    uid = str(u.id)
    s.close()
    return email, uid


def login(client, email: str) -> tuple[str, dict]:
    r = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"], r.json()["user"]


@pytest.fixture(scope="session")
def sample_png() -> bytes:
    sys.path.insert(0, str(BACKEND / "scripts"))
    from make_sample_images import synth
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(synth(7, True)).save(buf, format="PNG")
    return buf.getvalue()
