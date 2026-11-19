"""Application configuration loaded from environment variables / backend/.env.

No secret has a default value: the application refuses to start if JWT_SECRET or
KEY_PASSPHRASE are missing or too weak.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "MedSecure AI"
    app_env: str = "development"

    # Database
    database_url: str = Field(..., description="SQLAlchemy URL, e.g. postgresql+psycopg://...")

    # JWT
    jwt_secret: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 30
    jwt_issuer: str = "medsecure-ai"

    # Key management: private keys on disk are encrypted with this passphrase
    key_passphrase: str = Field(..., min_length=12)
    keys_dir: Path = BACKEND_DIR / "keys"

    # Storage
    storage_dir: Path = PROJECT_ROOT / "storage" / "encrypted"
    max_upload_mb: int = 10

    # AI
    model_path: Path = PROJECT_ROOT / "ml" / "models" / "best_model.pt"
    uncertainty_threshold: float = 0.70

    # Brute-force protection
    login_max_failed_attempts: int = 5
    lockout_minutes: int = 15
    login_rate_limit_requests: int = 10
    login_rate_limit_window_seconds: int = 60

    # CORS / frontend
    cors_origins: str = "https://localhost:5173"
    frontend_url: str = "https://localhost:5173"

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: str) -> str:
        if v.lower().startswith("change-me"):
            raise ValueError("JWT_SECRET still has the placeholder value; generate a real secret")
        return v

    @field_validator("database_url")
    @classmethod
    def _resolve_sqlite_path(cls, v: str) -> str:
        # Make relative SQLite paths independent of the current working directory.
        prefix = "sqlite:///"
        if v.startswith(prefix) and not v.startswith(prefix + ":memory:"):
            path = Path(v[len(prefix):])
            if not path.is_absolute():
                return prefix + (BACKEND_DIR / path).resolve().as_posix()
        return v

    @field_validator("keys_dir", "storage_dir", "model_path")
    @classmethod
    def _resolve_relative(cls, v: Path) -> Path:
        return v if v.is_absolute() else (BACKEND_DIR / v).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
