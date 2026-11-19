"""API-level tests: authentication, RBAC, the encrypted storage workflow, tamper detection and signatures."""
import base64
import json
import uuid

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.models import AuditLog, EncryptionMetadata, User, XrayRecord
from app.security.hashing import sha256_hex
from app.services import audit_service
from tests.conftest import IS_POSTGRES, PASSWORD, auth, create_staff, login, register_and_login, unique_email


def upload(client, token, png, client_hash=True):
    data = {"client_sha256": sha256_hex(png)} if client_hash else {}
    return client.post("/xray/upload", headers=auth(token), files={"file": ("cxr.png", png, "image/png")}, data=data)


# ---------------------------------------------------------------- authentication
class TestAuth:
    def test_password_stored_as_argon2id(self, client, db):
        email = unique_email()
        client.post("/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Pat"})
        u = db.execute(select(User).where(User.email == email)).scalar_one()
        assert u.password_hash.startswith("$argon2id$") and PASSWORD not in u.password_hash

    def test_weak_password_rejected(self, client):
        r = client.post("/auth/register", json={"email": unique_email(), "password": "password", "full_name": "Pat"})
        assert r.status_code == 422

    def test_no_token_401(self, client):
        assert client.get("/auth/me").status_code == 401

    def test_garbage_token_401(self, client):
        assert client.get("/auth/me", headers=auth("abc.def.ghi")).status_code == 401

    def test_generic_login_error(self, client):
        r1 = client.post("/auth/login", json={"email": unique_email(), "password": "Wrong!Passw0rd"})
        token, user = register_and_login(client)
        r2 = client.post("/auth/login", json={"email": user["email"], "password": "Wrong!Passw0rd"})
        assert r1.status_code == r2.status_code == 401
        assert r1.json()["detail"] == r2.json()["detail"]  # no user enumeration

    def test_logout_revokes_token(self, client):
        token, _ = register_and_login(client)
        assert client.get("/auth/me", headers=auth(token)).status_code == 200
        assert client.post("/auth/logout", headers=auth(token)).status_code == 200
        assert client.get("/auth/me", headers=auth(token)).status_code == 401

    def test_brute_force_lockout(self, client, db):
        _, user = register_and_login(client)
        for _ in range(get_settings().login_max_failed_attempts):
            assert client.post("/auth/login", json={"email": user["email"], "password": "Wrong!Passw0rd"}).status_code == 401
        r = client.post("/auth/login", json={"email": user["email"], "password": PASSWORD})
        assert r.status_code == 401 and "locked" in r.json()["detail"].lower()
        events = db.execute(select(AuditLog).where(AuditLog.user_id == uuid.UUID(user["id"]),
                                                   AuditLog.event_type == "ACCOUNT_LOCKED")).scalars().all()
        assert len(events) == 1

    def test_password_reset_flow(self, client, db, capsys):
        _, user = register_and_login(client)
        assert client.post("/auth/forgot-password", json={"email": user["email"]}).status_code == 200
        out = capsys.readouterr().out
        token = out.split("token=")[1].split()[0]
        r = client.post("/auth/reset-password", json={"token": token, "new_password": "N3w!Password99"})
        assert r.status_code == 200
        assert client.post("/auth/reset-password", json={"token": token, "new_password": "N3w!Password98"}).status_code == 422
        assert client.post("/auth/login", json={"email": user["email"], "password": "N3w!Password99"}).status_code == 200


# ---------------------------------------------------------------- RBAC
class TestRBAC:
    def test_patient_cannot_use_admin_endpoints(self, client):
        token, _ = register_and_login(client)
        for path in ("/admin/dashboard", "/admin/users", "/admin/security-events", "/security/audit-logs"):
            assert client.get(path, headers=auth(token)).status_code == 403, path

    def test_doctor_cannot_use_admin_endpoints(self, client):
        email, _ = create_staff("doctor", "doc")
        token, _ = login(client, email)
        assert client.get("/admin/users", headers=auth(token)).status_code == 403

    def test_admin_can_use_admin_endpoints(self, client):
        email, _ = create_staff("admin", "adm")
        token, _ = login(client, email)
        assert client.get("/admin/dashboard", headers=auth(token)).status_code == 200

    def test_only_patients_upload(self, client, sample_png):
        email, _ = create_staff("doctor", "doc")
        token, _ = login(client, email)
        assert upload(client, token, sample_png).status_code == 403

    def test_patient_cannot_access_other_patients_xray(self, client, sample_png):
        t1, _ = register_and_login(client)
        t2, _ = register_and_login(client)
        xid = upload(client, t1, sample_png).json()["id"]
        for method, path in (("get", f"/xray/{xid}"), ("get", f"/xray/{xid}/image"),
                             ("post", f"/xray/{xid}/analyze"), ("get", f"/xray/{xid}/integrity")):
            assert getattr(client, method)(path, headers=auth(t2)).status_code == 403, path

    def test_doctor_needs_explicit_permission(self, client, sample_png):
        pt, puser = register_and_login(client)
        xid = upload(client, pt, sample_png).json()["id"]
        email, _ = create_staff("doctor", "doc")
        dt, duser = login(client, email)
        assert client.get(f"/xray/{xid}/image", headers=auth(dt)).status_code == 403
        r = client.post("/patient/permissions", headers=auth(pt), json={"doctor_id": duser["doctor_id"]})
        assert r.status_code == 200
        assert client.get(f"/xray/{xid}/image", headers=auth(dt)).status_code == 200
        client.delete(f"/patient/permissions/{duser['doctor_id']}", headers=auth(pt))
        assert client.get(f"/xray/{xid}/image", headers=auth(dt)).status_code == 403

    def test_admin_cannot_decrypt_images(self, client, sample_png):
        pt, _ = register_and_login(client)
        xid = upload(client, pt, sample_png).json()["id"]
        email, _ = create_staff("admin", "adm")
        at, _ = login(client, email)
        assert client.get(f"/xray/{xid}", headers=auth(at)).status_code == 200  # metadata ok
        assert client.get(f"/xray/{xid}/image", headers=auth(at)).status_code == 403

    def test_unauthorized_attempts_are_logged(self, client, db, sample_png):
        t1, _ = register_and_login(client)
        t2, u2 = register_and_login(client)
        xid = upload(client, t1, sample_png).json()["id"]
        client.get(f"/xray/{xid}/image", headers=auth(t2))
        rows = db.execute(select(AuditLog).where(AuditLog.user_id == uuid.UUID(u2["id"]),
                                                 AuditLog.event_type == "UNAUTHORIZED_ACCESS")).scalars().all()
        assert rows and rows[0].result == "denied"


# ---------------------------------------------------------------- encryption workflow
class TestSecureStorage:
    def test_upload_is_really_encrypted(self, client, db, sample_png):
        token, _ = register_and_login(client)
        r = upload(client, token, sample_png)
        assert r.status_code == 201, r.text
        body = r.json()
        meta = db.execute(select(EncryptionMetadata).where(EncryptionMetadata.xray_id == uuid.UUID(body["id"]))).scalar_one()
        ct = (get_settings().storage_dir / meta.storage_path).read_bytes()
        assert b"PNG" not in ct[:16] and b"IHDR" not in ct          # not plaintext
        assert len(meta.nonce) == 12
        assert len(meta.wrapped_key) == 384                           # RSA-3072 OAEP output, not a raw 32-byte key
        assert body["encryption"]["algorithm"] == "AES-256-GCM"
        assert "wrapped_key" not in json.dumps(body) and "nonce" not in body["encryption"]

    def test_decrypted_image_matches_reference_hash(self, client, db, sample_png):
        token, _ = register_and_login(client)
        xid = upload(client, token, sample_png).json()["id"]
        r = client.get(f"/xray/{xid}/image", headers=auth(token))
        assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
        assert sha256_hex(r.content) == r.headers["X-Image-SHA256"]

    def test_client_hash_mismatch_rejected(self, client, sample_png):
        token, _ = register_and_login(client)
        r = client.post("/xray/upload", headers=auth(token), files={"file": ("a.png", sample_png, "image/png")},
                        data={"client_sha256": "0" * 64})
        assert r.status_code == 422 and "integrity" in r.json()["detail"].lower()

    def test_rejects_non_image(self, client):
        token, _ = register_and_login(client)
        r = client.post("/xray/upload", headers=auth(token), files={"file": ("x.png", b"MZ\x90\x00 not png", "image/png")})
        assert r.status_code == 422

    def test_rejects_blank_image(self, client):
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("L", (512, 512), 128).save(buf, format="PNG")
        token, _ = register_and_login(client)
        assert upload(client, token, buf.getvalue()).status_code == 422

    def test_ciphertext_tampering_detected(self, client, db, sample_png):
        token, _ = register_and_login(client)
        xid = upload(client, token, sample_png).json()["id"]
        meta = db.execute(select(EncryptionMetadata).where(EncryptionMetadata.xray_id == uuid.UUID(xid))).scalar_one()
        path = get_settings().storage_dir / meta.storage_path
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 0x01
        path.write_bytes(bytes(data))
        r = client.get(f"/xray/{xid}/integrity", headers=auth(token))
        assert r.json()["ok"] is False and r.json()["failed_stage"] == "aes_gcm"
        r = client.post(f"/xray/{xid}/analyze", headers=auth(token))
        assert r.status_code == 409  # refuses to analyse a tampered image

    def test_reference_hash_tampering_detected(self, client, db, sample_png):
        token, _ = register_and_login(client)
        xid = upload(client, token, sample_png).json()["id"]
        meta = db.execute(select(EncryptionMetadata).where(EncryptionMetadata.xray_id == uuid.UUID(xid))).scalar_one()
        meta.original_sha256 = sha256_hex(b"attacker substituted hash")
        db.commit()
        r = client.get(f"/xray/{xid}/integrity", headers=auth(token)).json()
        assert r["ok"] is False and r["failed_stage"] == "hash_signature"

    def test_swapped_ciphertext_between_records_detected(self, client, db, sample_png):
        """AAD binds the ciphertext to its record: copying another record's file + metadata fails."""
        token, _ = register_and_login(client)
        a = upload(client, token, sample_png).json()["id"]
        b = upload(client, token, sample_png).json()["id"]
        ma = db.execute(select(EncryptionMetadata).where(EncryptionMetadata.xray_id == uuid.UUID(a))).scalar_one()
        mb = db.execute(select(EncryptionMetadata).where(EncryptionMetadata.xray_id == uuid.UUID(b))).scalar_one()
        mb.storage_path, mb.nonce, mb.wrapped_key = ma.storage_path, ma.nonce, ma.wrapped_key
        mb.original_sha256, mb.hash_signature = ma.original_sha256, ma.hash_signature
        db.commit()
        r = client.get(f"/xray/{b}/integrity", headers=auth(token)).json()
        assert r["ok"] is False


# ---------------------------------------------------------------- end-to-end + signatures
class TestEndToEnd:
    def test_full_workflow_and_signature_verification(self, client, sample_png):
        pt, _ = register_and_login(client)
        xid = upload(client, pt, sample_png).json()["id"]

        pred = client.post(f"/xray/{xid}/analyze", headers=auth(pt))
        assert pred.status_code == 200, pred.text
        pred = pred.json()
        assert pred["is_demo"] is True and pred["model_version"] == "DEMO"   # no model in tests: clearly flagged
        assert pred["label"] in ("NORMAL", "PNEUMONIA")

        heat = client.get(f"/ai/gradcam/{pred['id']}", headers=auth(pt))
        assert heat.status_code == 200 and heat.content.startswith(b"\x89PNG")

        rep = client.post("/reports/generate", headers=auth(pt), json={"prediction_id": pred["id"]})
        assert rep.status_code == 201, rep.text
        rep = rep.json()
        assert rep["signature"]["algorithm"].startswith("RSA-PSS")

        pdf = client.get(f"/reports/{rep['id']}/download", headers=auth(pt))
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        assert sha256_hex(pdf.content) == rep["pdf_sha256"] == pdf.headers["X-Report-SHA256"]

        # stored copy verifies
        v = client.post(f"/reports/{rep['id']}/verify", headers=auth(pt)).json()
        assert v["valid"] and v["signature_valid"] and v["integrity_valid"] and v["trusted_signer"]

        # unmodified upload verifies (report ID extracted from the PDF)
        v = client.post("/reports/verify-upload", headers=auth(pt),
                        files={"file": ("r.pdf", pdf.content, "application/pdf")}).json()
        assert v["valid"] is True and v["report_number"] == rep["report_number"]

        # a single modified byte makes verification fail
        tampered = bytearray(pdf.content)
        tampered[len(tampered) // 2] ^= 0x01
        v = client.post("/reports/verify-upload", headers=auth(pt),
                        files={"file": ("r.pdf", bytes(tampered), "application/pdf")}).json()
        assert v["valid"] is False and v["integrity_valid"] is False and v["signature_valid"] is False

        # detached signature bundle verifies independently with the public key
        bundle = client.get(f"/reports/{rep['id']}/signature", headers=auth(pt)).json()
        from app.security import crypto_rsa, signatures

        pub = crypto_rsa.load_public_key(bundle["public_key_pem"].encode())
        assert signatures.verify_data(pub, pdf.content, base64.b64decode(bundle["signature_base64"]))
        assert crypto_rsa.fingerprint(pub) == bundle["signing_key_fingerprint_sha256"]

    def test_other_patient_cannot_download_report(self, client, sample_png):
        pt, _ = register_and_login(client)
        other, _ = register_and_login(client)
        xid = upload(client, pt, sample_png).json()["id"]
        pid = client.post(f"/xray/{xid}/analyze", headers=auth(pt)).json()["id"]
        rid = client.post("/reports/generate", headers=auth(pt), json={"prediction_id": pid}).json()["id"]
        assert client.get(f"/reports/{rid}/download", headers=auth(other)).status_code == 403

    def test_security_status_self_tests(self, client):
        token, _ = register_and_login(client)
        r = client.get("/security/status", headers=auth(token)).json()
        controls = {c["key"]: c for c in r["controls"]}
        for k in ("aes", "rsa_oaep", "sha256", "signature", "jwt", "rbac"):
            assert controls[k]["ok"], k
        assert controls["tls"]["ok"]  # test client uses https://testserver


# ---------------------------------------------------------------- audit trail
class TestAuditLog:
    def test_chain_intact_and_detects_tampering(self, client, db):
        email, _ = create_staff("admin", "adm")
        token, _ = login(client, email)
        r = client.get("/security/audit-logs/verify-chain", headers=auth(token)).json()
        assert r["intact"] is True and r["entries_checked"] > 0

        if IS_POSTGRES:
            pytest.skip("tampering simulation needs UPDATE, which the PostgreSQL trigger blocks (tested separately)")
        entry = db.execute(select(AuditLog).order_by(AuditLog.seq).limit(1)).scalar_one()
        original = entry.result
        entry.result = "success" if original != "success" else "failure"
        db.commit()
        broken = audit_service.verify_chain(db)
        assert broken["intact"] is False and broken["broken_at_seq"] == entry.seq
        entry.result = original
        db.commit()
        assert audit_service.verify_chain(db)["intact"] is True

    def test_audit_logs_contain_no_medical_content(self, client, db, sample_png):
        token, _ = register_and_login(client)
        upload(client, token, sample_png)
        for row in db.execute(select(AuditLog)).scalars():
            blob = json.dumps(row.details or {})
            assert "PNEUMONIA" not in blob and "confidence" not in blob

    @pytest.mark.skipif(not IS_POSTGRES, reason="append-only trigger is PostgreSQL-specific")
    def test_postgres_trigger_blocks_update_and_delete(self, db):
        from sqlalchemy.exc import DBAPIError

        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE audit_logs SET result='success'"))
        db.rollback()
        with pytest.raises(DBAPIError):
            db.execute(text("DELETE FROM audit_logs"))
        db.rollback()
