"""MedSecure AI: FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, ai, auth, doctor, patient, reports, security, xray
from app.config import get_settings
from app.security.keystore import get_keystore
from app.services.analysis_service import IntegrityFailure
from app.utils.errors import AppError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("medsecure")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ks = get_keystore()  # fail fast if keys are missing or the passphrase is wrong
    log.info("Key store loaded. encryption key %s..., signing key %s...", ks.encryption_key_id[:16], ks.signing_key_id[:16])
    from app.ai.inference import get_model_service

    status = get_model_service().status()
    log.info("AI mode: %s (%s)", status["mode"].upper(), status["reason"])
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="MedSecure AI API",
        version="1.0.0",
        description=(
            "Cryptographically secure AI chest X-ray analysis. Images are encrypted with AES-256-GCM, keys are "
            "wrapped with RSA-OAEP, integrity is checked with SHA-256, reports are signed with RSA-PSS, and access "
            "uses JWT authentication with role-based authorization.\n\n**Not a medical device.**"
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition", "X-Report-SHA256", "X-Signing-Key", "X-Image-SHA256"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        h = response.headers
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
            h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
            h.setdefault("Cache-Control", "no-store")
        if request.url.scheme == "https":
            h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(IntegrityFailure)
    async def _integrity(_req: Request, exc: IntegrityFailure):
        return JSONResponse(status_code=exc.status_code,
                            content={"detail": exc.message, "code": exc.code, "integrity": exc.report})

    @app.exception_handler(AppError)
    async def _app_error(_req: Request, exc: AppError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code},
                            headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_req: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"].removeprefix("Value error, ")}
                  for e in exc.errors()]
        msg = "; ".join(f"{e['field']}: {e['message']}" if e["field"] else e["message"] for e in errors)
        return JSONResponse(status_code=422, content={"detail": msg or "Invalid request", "code": "validation_failed",
                                                      "errors": errors})

    @app.exception_handler(Exception)
    async def _unhandled(_req: Request, exc: Exception):
        log.exception("Unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "code": "internal_error"})

    for r in (auth, patient, doctor, xray, ai, reports, security, admin):
        app.include_router(r.router)

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok", "service": s.app_name}

    return app


app = create_app()
