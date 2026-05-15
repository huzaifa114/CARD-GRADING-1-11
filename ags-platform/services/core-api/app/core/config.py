from __future__ import annotations

from typing import Optional  # noqa: F401  (kept for other Optional fields)

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class CoreSettings(BaseSettings):
    """
    Core API Service Settings.
    Loaded from environment variables or .env file.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "AGS Core API"
    SERVICE_NAME: str = "ags-core-api"
    VERSION: str = "1.0.0"
    LOG_LEVEL: str = "INFO"
    APP_ENV: str = "development"

    # Observability
    OTEL_EXPORTER_OTLP_ENDPOINT: Optional[str] = None

    # Database — required; startup fails fast if unset
    DATABASE_URL: str
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # Redis (For SSE and Caching)
    REDIS_URL: str = "redis://localhost:6379/0"

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"  # noqa: S105 — dev default, override in prod via env
    S3_REGION: str = "us-east-1"
    S3_USE_SSL: bool = False

    # JWT (Must match Auth Service for token validation)
    JWT_PUBLIC_KEY_PATH: str = "/app/certs/jwt_public.pem"
    JWT_ALGORITHM: str = "RS256"

    # Internal service secret
    INTERNAL_SERVICE_SECRET: Optional[str] = None
    NESTJS_CALLBACK_URL: Optional[str] = None

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000"

    # Celery — Phase 4 queue dispatch
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def validate_database_url(cls, v: Optional[str]) -> str:
        if not v:
            raise ValueError("DATABASE_URL must be set")
        return v

    @model_validator(mode="after")
    def validate_prod_secrets(self) -> CoreSettings:
        if self.APP_ENV == "production":
            if self.S3_SECRET_KEY == "minioadmin":
                raise ValueError("S3_SECRET_KEY must be changed in production")
            if (
                not self.INTERNAL_SERVICE_SECRET
                or self.INTERNAL_SERVICE_SECRET == "dev_secret_only"
            ):
                raise ValueError(
                    "INTERNAL_SERVICE_SECRET must be set and not use dev default in production"
                )
            if len(self.INTERNAL_SERVICE_SECRET) < 32:
                raise ValueError("INTERNAL_SERVICE_SECRET is too weak (min 32 chars)")
        return self


def get_settings() -> CoreSettings:
    return CoreSettings()  # type: ignore[call-arg]  # DATABASE_URL read from env
