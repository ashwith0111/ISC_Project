"""Create a self-signed TLS certificate for local HTTPS development (localhost / 127.0.0.1).

Writes medsecure-ai/certs/dev-cert.pem and dev-key.pem. Uvicorn (backend) and Vite (frontend) both use them.
Browsers show a warning for self-signed certificates; accept it once for https://localhost:8443 and :5173.
"""
import datetime
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CERT_DIR = Path(__file__).resolve().parents[2] / "certs"


def main() -> None:
    CERT_DIR.mkdir(exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MedSecure AI (development)")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    (CERT_DIR / "dev-key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (CERT_DIR / "dev-cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    print(f"[+] Development TLS certificate written to {CERT_DIR}")
    print(f"    SHA-256 fingerprint: {cert.fingerprint(hashes.SHA256()).hex(':').upper()}")


if __name__ == "__main__":
    main()
