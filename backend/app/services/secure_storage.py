"""Envelope encryption for files at rest.

    plaintext --AES-256-GCM(random key, random nonce, AAD)--> ciphertext||tag  (written to disk)
    AES key   --RSA-OAEP(SHA-256, recipient public key)----> wrapped key     (stored in DB)

The plaintext AES key exists only in memory for the duration of the call.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.security import crypto_aes, crypto_rsa
from app.security.keystore import get_keystore


class StorageIntegrityError(Exception):
    """The ciphertext is missing, the key could not be unwrapped, or GCM authentication failed."""

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage
        self.message = message


@dataclass(frozen=True)
class SealedBlob:
    relative_path: str
    nonce: bytes
    wrapped_key: bytes
    ciphertext_size: int
    wrapping_key_id: str


def _root() -> Path:
    root = get_settings().storage_dir
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_path(relative_path: str) -> Path:
    root = _root().resolve()
    p = (root / relative_path).resolve()
    if root not in p.parents:
        raise StorageIntegrityError("storage", "Invalid storage path")
    return p


def seal(plaintext: bytes, relative_path: str, aad: bytes) -> SealedBlob:
    ks = get_keystore()
    result = crypto_aes.encrypt(plaintext, aad=aad)
    wrapped = crypto_rsa.wrap_key(ks.encryption_public, result.key)
    path = _safe_path(relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(result.ciphertext)
    tmp.replace(path)
    return SealedBlob(relative_path, result.nonce, wrapped, len(result.ciphertext), ks.encryption_key_id)


def read_ciphertext(relative_path: str) -> bytes:
    path = _safe_path(relative_path)
    if not path.exists():
        raise StorageIntegrityError("storage", "Encrypted file is missing from storage")
    return path.read_bytes()


def unseal(relative_path: str, nonce: bytes, wrapped_key: bytes, aad: bytes) -> bytes:
    ciphertext = read_ciphertext(relative_path)
    ks = get_keystore()
    try:
        key = crypto_rsa.unwrap_key(ks.encryption_private, wrapped_key)
    except crypto_rsa.KeyUnwrapError as exc:
        raise StorageIntegrityError("key_unwrap", "RSA-OAEP key unwrap failed") from exc
    try:
        return crypto_aes.decrypt(key, nonce, ciphertext, aad=aad)
    except crypto_aes.DecryptionError as exc:
        raise StorageIntegrityError("aes_gcm", "AES-GCM authentication failed: ciphertext or metadata was altered") from exc
    finally:
        del key
