"""SHA-256 helpers with constant-time comparison."""
from __future__ import annotations

import hashlib
import hmac

HASH_ALGORITHM = "SHA-256"


def sha256_bytes(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hashes_match(a_hex: str, b_hex: str) -> bool:
    """Constant-time comparison of two hex digests."""
    return hmac.compare_digest(a_hex.lower().encode(), b_hex.lower().encode())
