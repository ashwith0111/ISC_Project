"""RSA key utilities and RSA-OAEP (SHA-256) key wrapping."""
from __future__ import annotations

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.security.hashing import sha256_hex

KEY_WRAP_ALGORITHM = "RSA-OAEP (MGF1-SHA256, SHA-256)"
RSA_KEY_BITS = 3072


class KeyUnwrapError(Exception):
    """Raised when RSA-OAEP decryption of a wrapped key fails."""


def _oaep() -> padding.OAEP:
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def generate_keypair(bits: int = RSA_KEY_BITS) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=bits)


def wrap_key(public_key: rsa.RSAPublicKey, key: bytes) -> bytes:
    """Encrypt a symmetric key with the recipient's RSA public key."""
    return public_key.encrypt(key, _oaep())


def unwrap_key(private_key: rsa.RSAPrivateKey, wrapped: bytes) -> bytes:
    try:
        return private_key.decrypt(wrapped, _oaep())
    except ValueError as exc:
        raise KeyUnwrapError("RSA-OAEP key unwrap failed") from exc


def public_key_der(public_key: rsa.RSAPublicKey) -> bytes:
    return public_key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def public_key_pem(public_key: rsa.RSAPublicKey) -> str:
    return public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("ascii")


def fingerprint(public_key: rsa.RSAPublicKey) -> str:
    """SHA-256 fingerprint of the DER SubjectPublicKeyInfo (hex). Safe to display."""
    return sha256_hex(public_key_der(public_key))


def private_key_to_encrypted_pem(private_key: rsa.RSAPrivateKey, passphrase: bytes) -> bytes:
    return private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.BestAvailableEncryption(passphrase),
    )


def load_encrypted_private_key(pem: bytes, passphrase: bytes) -> rsa.RSAPrivateKey:
    key = serialization.load_pem_private_key(pem, password=passphrase)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise TypeError("Expected an RSA private key")
    return key


def load_public_key(pem: bytes) -> rsa.RSAPublicKey:
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, rsa.RSAPublicKey):
        raise TypeError("Expected an RSA public key")
    return key
