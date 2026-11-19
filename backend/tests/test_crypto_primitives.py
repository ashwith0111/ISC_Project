"""Unit tests for the cryptographic primitives (AES-GCM, RSA-OAEP, RSA-PSS, SHA-256, Argon2id, JWT)."""
import time

import pytest

from app.security import crypto_aes, crypto_rsa, signatures
from app.security.hashing import hashes_match, sha256_hex
from app.security.jwt_tokens import TokenError, create_access_token, decode_access_token
from app.security.keystore import KeyStore, KeyStoreError, get_keystore
from app.security.passwords import hash_password, needs_rehash, password_policy_errors, verify_password
from app.security.rate_limit import SlidingWindowLimiter


# ---------------------------------------------------------------- AES-256-GCM
class TestAESGCM:
    def test_round_trip(self):
        r = crypto_aes.encrypt(b"chest x-ray bytes", aad=b"record-1")
        assert len(r.key) == 32 and len(r.nonce) == 12
        assert r.ciphertext != b"chest x-ray bytes"
        assert len(r.ciphertext) == len(b"chest x-ray bytes") + 16
        assert crypto_aes.decrypt(r.key, r.nonce, r.ciphertext, aad=b"record-1") == b"chest x-ray bytes"

    def test_flipped_ciphertext_bit_detected(self):
        r = crypto_aes.encrypt(b"A" * 1000, aad=b"x")
        bad = bytearray(r.ciphertext)
        bad[500] ^= 0x01
        with pytest.raises(crypto_aes.DecryptionError):
            crypto_aes.decrypt(r.key, r.nonce, bytes(bad), aad=b"x")

    def test_tampered_tag_detected(self):
        r = crypto_aes.encrypt(b"data", aad=b"x")
        bad = r.ciphertext[:-1] + bytes([r.ciphertext[-1] ^ 0xFF])
        with pytest.raises(crypto_aes.DecryptionError):
            crypto_aes.decrypt(r.key, r.nonce, bad, aad=b"x")

    def test_wrong_aad_detected(self):
        r = crypto_aes.encrypt(b"data", aad=b"medsecure:xray:A:patient1")
        with pytest.raises(crypto_aes.DecryptionError):
            crypto_aes.decrypt(r.key, r.nonce, r.ciphertext, aad=b"medsecure:xray:A:patient2")

    def test_wrong_key_detected(self):
        r = crypto_aes.encrypt(b"data")
        with pytest.raises(crypto_aes.DecryptionError):
            crypto_aes.decrypt(crypto_aes.generate_key(), r.nonce, r.ciphertext)

    def test_wrong_nonce_detected(self):
        r = crypto_aes.encrypt(b"data")
        with pytest.raises(crypto_aes.DecryptionError):
            crypto_aes.decrypt(r.key, bytes(12), r.ciphertext)

    def test_fresh_key_and_nonce_every_time(self):
        results = [crypto_aes.encrypt(b"same plaintext") for _ in range(50)]
        assert len({r.key for r in results}) == 50
        assert len({r.nonce for r in results}) == 50
        assert len({r.ciphertext for r in results}) == 50

    def test_rejects_short_key(self):
        with pytest.raises(ValueError):
            crypto_aes.encrypt(b"x", key=b"0" * 16)


# ---------------------------------------------------------------- RSA-OAEP
class TestRSAOAEP:
    def test_wrap_unwrap(self):
        ks = get_keystore()
        k = crypto_aes.generate_key()
        wrapped = crypto_rsa.wrap_key(ks.encryption_public, k)
        assert wrapped != k and len(wrapped) == ks.encryption_public.key_size // 8
        assert crypto_rsa.unwrap_key(ks.encryption_private, wrapped) == k

    def test_oaep_is_randomised(self):
        ks = get_keystore()
        k = crypto_aes.generate_key()
        assert crypto_rsa.wrap_key(ks.encryption_public, k) != crypto_rsa.wrap_key(ks.encryption_public, k)

    def test_wrong_private_key_fails(self):
        ks = get_keystore()
        wrapped = crypto_rsa.wrap_key(ks.encryption_public, crypto_aes.generate_key())
        with pytest.raises(crypto_rsa.KeyUnwrapError):
            crypto_rsa.unwrap_key(ks.signing_private, wrapped)

    def test_tampered_wrapped_key_fails(self):
        ks = get_keystore()
        wrapped = bytearray(crypto_rsa.wrap_key(ks.encryption_public, crypto_aes.generate_key()))
        wrapped[10] ^= 0x01
        with pytest.raises(crypto_rsa.KeyUnwrapError):
            crypto_rsa.unwrap_key(ks.encryption_private, bytes(wrapped))

    def test_key_sizes(self):
        ks = get_keystore()
        assert ks.encryption_public.key_size >= 3072
        assert ks.signing_public.key_size >= 3072


# ---------------------------------------------------------------- key store
class TestKeyStore:
    def test_separate_key_pairs(self):
        ks = get_keystore()
        assert ks.encryption_key_id != ks.signing_key_id

    def test_private_keys_encrypted_on_disk(self):
        from app.config import get_settings

        pem = (get_settings().keys_dir / "signing_private.pem").read_text()
        assert "ENCRYPTED PRIVATE KEY" in pem

    def test_wrong_passphrase_rejected(self):
        from app.config import get_settings

        with pytest.raises(KeyStoreError):
            KeyStore.load(get_settings().keys_dir, "definitely-the-wrong-passphrase")

    def test_refuses_to_overwrite(self):
        from app.config import get_settings

        with pytest.raises(KeyStoreError):
            KeyStore.generate(get_settings().keys_dir, get_settings().key_passphrase)


# ---------------------------------------------------------------- RSA-PSS
class TestRSAPSS:
    def test_sign_verify(self):
        ks = get_keystore()
        pdf = b"%PDF-1.4 report content"
        sig = signatures.sign_data(ks.signing_private, pdf)
        assert signatures.verify_data(ks.signing_public, pdf, sig)

    def test_pss_is_randomised(self):
        ks = get_keystore()
        assert signatures.sign_data(ks.signing_private, b"x") != signatures.sign_data(ks.signing_private, b"x")

    def test_single_byte_change_fails(self):
        ks = get_keystore()
        pdf = bytearray(b"%PDF-1.4 " + b"report " * 200)
        sig = signatures.sign_data(ks.signing_private, bytes(pdf))
        pdf[100] ^= 0x01
        assert not signatures.verify_data(ks.signing_public, bytes(pdf), sig)

    def test_tampered_signature_fails(self):
        ks = get_keystore()
        sig = bytearray(signatures.sign_data(ks.signing_private, b"report"))
        sig[0] ^= 0x01
        assert not signatures.verify_data(ks.signing_public, b"report", bytes(sig))

    def test_signature_from_other_key_fails(self):
        ks = get_keystore()
        sig = signatures.sign_data(ks.encryption_private, b"report")  # wrong key
        assert not signatures.verify_data(ks.signing_public, b"report", sig)


# ---------------------------------------------------------------- SHA-256
class TestSHA256:
    def test_known_answer(self):
        assert sha256_hex(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    def test_compare(self):
        h = sha256_hex(b"image")
        assert hashes_match(h, h.upper())
        assert not hashes_match(h, sha256_hex(b"image!"))


# ---------------------------------------------------------------- Argon2id
class TestArgon2id:
    def test_hash_format_and_verify(self):
        h = hash_password("Str0ng!Passw0rd")
        assert h.startswith("$argon2id$")
        assert "Str0ng!Passw0rd" not in h
        assert verify_password(h, "Str0ng!Passw0rd")
        assert not verify_password(h, "Str0ng!Passw0rD")
        assert not needs_rehash(h)

    def test_salted(self):
        assert hash_password("Same!Passw0rd1") != hash_password("Same!Passw0rd1")

    def test_garbage_hash_does_not_raise(self):
        assert not verify_password("not-a-hash", "x")

    def test_policy(self):
        assert password_policy_errors("short") != []
        assert password_policy_errors("alllowercase123!") != []
        assert password_policy_errors("Str0ng!Passw0rd") == []


# ---------------------------------------------------------------- JWT
class TestJWT:
    def test_round_trip(self):
        import uuid

        uid = uuid.uuid4()
        t = create_access_token(uid, "patient")
        p = decode_access_token(t.token)
        assert p["sub"] == str(uid) and p["role"] == "patient" and p["jti"] == t.jti

    def test_expired(self):
        import uuid

        t = create_access_token(uuid.uuid4(), "patient", expires_minutes=-1)
        with pytest.raises(TokenError, match="expired"):
            decode_access_token(t.token)

    def test_wrong_secret(self):
        import uuid

        t = create_access_token(uuid.uuid4(), "admin", secret="x" * 48)
        with pytest.raises(TokenError):
            decode_access_token(t.token)

    def test_tampered_payload(self):
        import base64
        import json
        import uuid

        t = create_access_token(uuid.uuid4(), "patient").token
        h, p, s = t.split(".")
        payload = json.loads(base64.urlsafe_b64decode(p + "=="))
        payload["role"] = "admin"
        p2 = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        with pytest.raises(TokenError):
            decode_access_token(f"{h}.{p2}.{s}")

    def test_alg_none_rejected(self):
        import jwt as pyjwt

        forged = pyjwt.encode({"sub": "x", "role": "admin", "jti": "j", "iat": int(time.time()),
                               "exp": int(time.time()) + 60, "iss": "medsecure-ai"}, key=None, algorithm="none")
        with pytest.raises(TokenError):
            decode_access_token(forged)


def test_rate_limiter():
    lim = SlidingWindowLimiter(3, 60)
    assert all(lim.hit("k")[0] for _ in range(3))
    allowed, retry = lim.hit("k")
    assert not allowed and retry > 0
    assert lim.hit("other")[0]
