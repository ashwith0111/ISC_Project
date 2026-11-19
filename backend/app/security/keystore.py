"""Key store: loads the passphrase-protected RSA key pairs from disk.

There are two separate key pairs, as the brief requires:
  * encryption key pair: RSA-OAEP wrapping of per-image AES keys
  * signing key pair:    RSA-PSS signatures on reports and on reference hashes

Private keys stay on the server as PKCS#8 PEM encrypted with KEY_PASSPHRASE.
They are never written to the database and never returned by the API.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import rsa

from app.security import crypto_rsa

ENC_PRIVATE = "encryption_private.pem"
ENC_PUBLIC = "encryption_public.pem"
SIGN_PRIVATE = "signing_private.pem"
SIGN_PUBLIC = "signing_public.pem"


class KeyStoreError(Exception):
    pass


@dataclass(frozen=True)
class KeyStore:
    encryption_private: rsa.RSAPrivateKey
    encryption_public: rsa.RSAPublicKey
    signing_private: rsa.RSAPrivateKey
    signing_public: rsa.RSAPublicKey

    @property
    def encryption_key_id(self) -> str:
        return crypto_rsa.fingerprint(self.encryption_public)

    @property
    def signing_key_id(self) -> str:
        return crypto_rsa.fingerprint(self.signing_public)

    @property
    def signing_public_pem(self) -> str:
        return crypto_rsa.public_key_pem(self.signing_public)

    @classmethod
    def load(cls, keys_dir: Path, passphrase: str) -> "KeyStore":
        missing = [n for n in (ENC_PRIVATE, ENC_PUBLIC, SIGN_PRIVATE, SIGN_PUBLIC) if not (keys_dir / n).exists()]
        if missing:
            raise KeyStoreError(
                f"Missing key files in {keys_dir}: {', '.join(missing)}. "
                "Run `python scripts/generate_keys.py` first."
            )
        pw = passphrase.encode()
        try:
            enc_priv = crypto_rsa.load_encrypted_private_key((keys_dir / ENC_PRIVATE).read_bytes(), pw)
            sign_priv = crypto_rsa.load_encrypted_private_key((keys_dir / SIGN_PRIVATE).read_bytes(), pw)
        except (ValueError, TypeError) as exc:
            raise KeyStoreError("Could not decrypt private keys: wrong KEY_PASSPHRASE?") from exc
        enc_pub = crypto_rsa.load_public_key((keys_dir / ENC_PUBLIC).read_bytes())
        sign_pub = crypto_rsa.load_public_key((keys_dir / SIGN_PUBLIC).read_bytes())

        if crypto_rsa.fingerprint(enc_priv.public_key()) != crypto_rsa.fingerprint(enc_pub):
            raise KeyStoreError("Encryption public key does not match its private key")
        if crypto_rsa.fingerprint(sign_priv.public_key()) != crypto_rsa.fingerprint(sign_pub):
            raise KeyStoreError("Signing public key does not match its private key")
        if crypto_rsa.fingerprint(enc_pub) == crypto_rsa.fingerprint(sign_pub):
            raise KeyStoreError("Encryption and signing must use separate key pairs")
        return cls(enc_priv, enc_pub, sign_priv, sign_pub)

    @staticmethod
    def generate(keys_dir: Path, passphrase: str, *, overwrite: bool = False, bits: int = crypto_rsa.RSA_KEY_BITS) -> None:
        keys_dir.mkdir(parents=True, exist_ok=True)
        if not overwrite and any((keys_dir / n).exists() for n in (ENC_PRIVATE, SIGN_PRIVATE)):
            raise KeyStoreError(f"Keys already exist in {keys_dir}; pass overwrite=True to replace them")
        pw = passphrase.encode()
        for priv_name, pub_name in ((ENC_PRIVATE, ENC_PUBLIC), (SIGN_PRIVATE, SIGN_PUBLIC)):
            priv = crypto_rsa.generate_keypair(bits)
            (keys_dir / priv_name).write_bytes(crypto_rsa.private_key_to_encrypted_pem(priv, pw))
            (keys_dir / pub_name).write_text(crypto_rsa.public_key_pem(priv.public_key()))


@lru_cache
def get_keystore() -> KeyStore:
    from app.config import get_settings

    s = get_settings()
    return KeyStore.load(s.keys_dir, s.key_passphrase)
