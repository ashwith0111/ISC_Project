"""AES-256-GCM authenticated encryption.

Every call to :func:`encrypt` generates a fresh random 256-bit key and a fresh
96-bit nonce, so a (key, nonce) pair is never reused. The returned ciphertext
is ``ciphertext || 16-byte GCM tag`` exactly as produced by ``AESGCM``.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ALGORITHM = "AES-256-GCM"
KEY_SIZE_BYTES = 32
NONCE_SIZE_BYTES = 12
TAG_SIZE_BYTES = 16


class DecryptionError(Exception):
    """Raised when GCM authentication fails (tampered ciphertext, wrong key/nonce/AAD)."""


@dataclass(frozen=True)
class AESGCMResult:
    key: bytes
    nonce: bytes
    ciphertext: bytes  # includes the 16-byte authentication tag

    @property
    def tag(self) -> bytes:
        return self.ciphertext[-TAG_SIZE_BYTES:]


def generate_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def encrypt(plaintext: bytes, aad: bytes | None = None, key: bytes | None = None) -> AESGCMResult:
    key = key or generate_key()
    if len(key) != KEY_SIZE_BYTES:
        raise ValueError("AES-256 requires a 32-byte key")
    nonce = os.urandom(NONCE_SIZE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return AESGCMResult(key=key, nonce=nonce, ciphertext=ciphertext)


def decrypt(key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes | None = None) -> bytes:
    if len(key) != KEY_SIZE_BYTES:
        raise DecryptionError("Invalid AES key length")
    if len(nonce) != NONCE_SIZE_BYTES:
        raise DecryptionError("Invalid GCM nonce length")
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise DecryptionError("AES-GCM authentication tag verification failed") from exc
