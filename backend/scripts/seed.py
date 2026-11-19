"""Seed demonstration data through the REAL security pipeline (Argon2id, AES-GCM, RSA-OAEP, RSA-PSS).

Creates:
  admin@medsecure.example       (admin)
  dr.carter@medsecure.example   (doctor, authorised by patient Alex)
  dr.okafor@medsecure.example   (doctor, NOT authorised: for demonstrating RBAC denial)
  alex.morgan@medsecure.example (patient, with an analysed scan and a signed report)
  sam.rivera@medsecure.example  (patient)

Passwords come from SEED_PASSWORD in the environment. If it is unset, a strong random
password is generated and printed once.
"""
import os
import secrets
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.database.session import SessionLocal  # noqa: E402
from app.models import Doctor, Patient, PatientDoctorPermission, User  # noqa: E402
from app.security.passwords import hash_password, password_policy_errors  # noqa: E402
from app.services import analysis_service, report_service, xray_service  # noqa: E402


def _password() -> str:
    pw = os.environ.get("SEED_PASSWORD")
    if pw:
        errs = password_policy_errors(pw)
        if errs:
            sys.exit(f"SEED_PASSWORD does not meet policy: needs {', '.join(errs)}")
        return pw
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14)) + "!7a"
        if not password_policy_errors(pw):
            return pw


def main() -> None:
    db = SessionLocal()
    if db.execute(select(User.id).where(User.email == "admin@medsecure.example")).first():
        print("[=] Seed data already present; nothing to do.")
        return
    pw = _password()
    h = hash_password(pw)

    def user(email, name, role):
        u = User(email=email, full_name=name, role=role, password_hash=h)
        db.add(u)
        db.flush()
        return u

    user("admin@medsecure.example", "System Administrator", "admin")
    d1u = user("dr.carter@medsecure.example", "Dr. Emily Carter", "doctor")
    d2u = user("dr.okafor@medsecure.example", "Dr. Daniel Okafor", "doctor")
    p1u = user("alex.morgan@medsecure.example", "Alex Morgan", "patient")
    p2u = user("sam.rivera@medsecure.example", "Sam Rivera", "patient")
    d1 = Doctor(user_id=d1u.id, license_number="RAD-100234", specialization="Radiology")
    d2 = Doctor(user_id=d2u.id, license_number="PUL-200871", specialization="Pulmonology")
    p1 = Patient(user_id=p1u.id, pseudonym_id=f"PT-{secrets.token_hex(3).upper()}", sex="female")
    p2 = Patient(user_id=p2u.id, pseudonym_id=f"PT-{secrets.token_hex(3).upper()}", sex="male")
    db.add_all([d1, d2, p1, p2])
    db.flush()
    db.add(PatientDoctorPermission(patient_id=p1.id, doctor_id=d1.id, granted_by=p1u.id))
    db.commit()
    print("[+] Users created")

    samples = sorted((ROOT / "sample_data").glob("synthetic_xray_*.png"))
    if not samples:
        print("[i] No sample images; run scripts/make_sample_images.py to add a demo scan")
    for i, path in enumerate(samples[:2]):
        rec = xray_service.upload_xray(db, patient=p1, uploader_id=p1u.id, data=path.read_bytes(), client_sha256=None)
        print(f"[+] Uploaded & encrypted {path.name} -> {rec.file_label}")
        if i == 0:
            pred = analysis_service.analyze(db, rec, user_id=p1u.id, role="patient", ip="seed")
            png, _ = analysis_service.load_verified_image(db, rec, user_id=p1u.id, role="patient", ip="seed")
            rep = report_service.generate_report(db, pred=pred, xray_png=png, generated_by=p1u.id)
            print(f"[+] Analysed ({'DEMO' if pred.is_demo else pred.model_version}) and signed report {rep.report_number}")

    print("\n================ DEMO ACCOUNTS ================")
    for e in ["admin@medsecure.example", "dr.carter@medsecure.example", "dr.okafor@medsecure.example",
              "alex.morgan@medsecure.example", "sam.rivera@medsecure.example"]:
        print(f"  {e}")
    if os.environ.get("SEED_PASSWORD"):
        print("  password: (value of SEED_PASSWORD)")
    else:
        print(f"  password for all demo accounts: {pw}")
        print("  (shown once; set SEED_PASSWORD to choose your own)")
    print("===============================================")


if __name__ == "__main__":
    main()
