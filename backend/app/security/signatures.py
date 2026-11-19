"""RSA-PSS (MGF1-SHA256, max salt) digital signatures over SHA-256 digests.

The data is hashed with SHA-256 first and the *digest* is signed with
``Prehashed(SHA256)``. That matches the workflow "hash the report, then sign the hash".
"""
from __future__ import annotations

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa, utils

from app.security.hashing import sha256_bytes

SIGNATURE_ALGORITHM = "RSA-PSS (MGF1-SHA256, SHA-256)"


def _pss() -> padding.PSS:
    return padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH)


def sign_digest(private_key: rsa.RSAPrivateKey, digest: bytes) -> bytes:
    if len(digest) != 32:
        raise ValueError("Expected a 32-byte SHA-256 digest")
    return private_key.sign(digest, _pss(), utils.Prehashed(hashes.SHA256()))


def verify_digest(public_key: rsa.RSAPublicKey, digest: bytes, signature: bytes) -> bool:
    if len(digest) != 32:
        return False
    try:
        public_key.verify(signature, digest, _pss(), utils.Prehashed(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def sign_data(private_key: rsa.RSAPrivateKey, data: bytes) -> bytes:
    return sign_digest(private_key, sha256_bytes(data))


def verify_data(public_key: rsa.RSAPublicKey, data: bytes, signature: bytes) -> bool:
    return verify_digest(public_key, sha256_bytes(data), signature)
