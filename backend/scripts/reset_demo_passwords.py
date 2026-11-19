"""Reset the seeded demo accounts to a known password (local development only).

    python scripts/reset_demo_passwords.py                  # uses SEED_PASSWORD or the default below
    python scripts/reset_demo_passwords.py "MyNewPass#2026"

Also clears failed-login counters and lockouts. Passwords are stored as Argon2id hashes,
so the old password cannot be recovered, only replaced.
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.database.session import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.security.passwords import hash_password, password_policy_errors  # noqa: E402

DEMO_EMAILS = [
    "admin@medsecure.example",
    "dr.carter@medsecure.example",
    "dr.okafor@medsecure.example",
    "alex.morgan@medsecure.example",
    "sam.rivera@medsecure.example",
]
DEFAULT_PASSWORD = "MedSecure#Demo2026"


def main() -> None:
    pw = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SEED_PASSWORD", DEFAULT_PASSWORD)
    errs = password_policy_errors(pw)
    if errs:
        sys.exit(f"Password does not meet policy: needs {', '.join(errs)}")
    h = hash_password(pw)
    db = SessionLocal()
    users = db.execute(select(User).where(User.email.in_(DEMO_EMAILS))).scalars().all()
    for u in users:
        u.password_hash = h
        u.failed_login_attempts = 0
        u.locked_until = None
        u.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    print(f"[+] Reset {len(users)} demo account(s):")
    for u in sorted(users, key=lambda u: u.role):
        print(f"    {u.role:8} {u.email}")
    print(f"    password: {pw}")


if __name__ == "__main__":
    main()
