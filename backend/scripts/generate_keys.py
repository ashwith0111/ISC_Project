"""Generate the two separate RSA-3072 key pairs (encryption and signing).

Private keys are written as PKCS#8 PEM encrypted with KEY_PASSPHRASE from backend/.env.

    python scripts/generate_keys.py            # refuses to overwrite existing keys
    python scripts/generate_keys.py --force    # rotate (existing encrypted data becomes unreadable!)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.security.keystore import KeyStore, KeyStoreError  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="overwrite existing keys")
    args = ap.parse_args()
    s = get_settings()
    try:
        KeyStore.generate(s.keys_dir, s.key_passphrase, overwrite=args.force)
    except KeyStoreError as exc:
        print(f"[!] {exc}")
        sys.exit(1)
    ks = KeyStore.load(s.keys_dir, s.key_passphrase)
    print(f"[+] Keys written to {s.keys_dir}")
    print(f"    encryption key (RSA-OAEP) fingerprint: {ks.encryption_key_id}")
    print(f"    signing key    (RSA-PSS)  fingerprint: {ks.signing_key_id}")


if __name__ == "__main__":
    main()
