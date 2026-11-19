"""Run the MedSecure AI backend with one command (from the backend/ folder):

    python app/server.py              # HTTPS on https://localhost:8443 (uses ../certs if present)
    python app/server.py --http       # plain HTTP on http://localhost:8443
    python app/server.py --port 9000 --reload

On start it creates/migrates the database (SQLite by default, see DATABASE_URL in .env),
seeds the demo accounts once, and starts Uvicorn. Without a trained model in
ml/models/best_model.pt the AI runs in DEMO MODE, so no dataset download is needed.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
CERTS_DIR = BACKEND_DIR.parent / "certs"

# Running "python app/server.py" puts backend/app on sys.path, which would let app's sub-packages
# (api, models, utils, ...) shadow real packages. Use the backend folder instead.
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != Path(__file__).resolve().parent]
sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)


def _run(*args: str) -> None:
    result = subprocess.run([sys.executable, *args], cwd=BACKEND_DIR)
    if result.returncode != 0:
        sys.exit(f"[!] Startup step failed: python {' '.join(args)}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Start the MedSecure AI backend")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--http", action="store_true", help="serve plain HTTP instead of HTTPS")
    ap.add_argument("--reload", action="store_true", help="auto-reload on code changes")
    ap.add_argument("--skip-setup", action="store_true", help="skip migrations, key generation and seeding")
    args = ap.parse_args()

    from app.config import get_settings

    s = get_settings()
    print(f"[i] Database: {s.database_url.split('@')[-1] if '@' in s.database_url else s.database_url}")

    if not args.skip_setup:
        if not (s.keys_dir / "encryption_private.pem").exists() or not (s.keys_dir / "signing_private.pem").exists():
            _run("scripts/generate_keys.py")
        _run("-m", "alembic", "upgrade", "head")
        if not list((BACKEND_DIR / "sample_data").glob("*.png")):
            _run("scripts/make_sample_images.py")
        _run("scripts/seed.py")

    ssl = {}
    if not args.http:
        key, cert = CERTS_DIR / "dev-key.pem", CERTS_DIR / "dev-cert.pem"
        if not (key.exists() and cert.exists()):
            _run("scripts/generate_dev_cert.py")
        ssl = {"ssl_keyfile": str(key), "ssl_certfile": str(cert)}

    scheme = "http" if args.http else "https"
    print(f"\n[i] API docs: {scheme}://localhost:{args.port}/docs"
          + ("" if args.http else "   (accept the self-signed certificate warning once)"))

    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload,
                reload_dirs=[str(BACKEND_DIR / "app")] if args.reload else None, **ssl)


if __name__ == "__main__":
    main()
