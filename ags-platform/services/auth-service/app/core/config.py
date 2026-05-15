from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Service identity
    SERVICE_NAME: str = "ags-auth-service"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    HOST: str = "0.0.0.0"
    PORT: int = 8001
    VERSION: str = "1.0.0"

    # Database (Neon PostgreSQL — asyncpg driver required)
    DATABASE_URL: Optional[str] = None
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20

    # JWT RS256 asymmetric key paths (managed by Vault in production)
    JWT_PRIVATE_KEY_PATH: str = "/secrets/jwt/private.pem"
    JWT_PUBLIC_KEY_PATH: str = "/secrets/jwt/public.pem"
    JWT_ALGORITHM: str = "RS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Internal service-to-service HMAC secret (Vault-managed in production)
    INTERNAL_SERVICE_SECRET: Optional[str] = None

    # CORS — comma-separated list of approved frontend origins only
    CORS_ORIGINS: str = "http://localhost:3000"

    # Rate limiting
    RATE_LIMIT_PER_MINUTE: int = 60
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # Observability
    OTEL_EXPORTER_OTLP_ENDPOINT: Optional[str] = None
    SENTRY_DSN: Optional[str] = None
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1

    @field_validator("CORS_ORIGINS")
    @classmethod
    def validate_cors_origins(cls, v: str) -> str:
        origins = [o.strip() for o in v.split(",") if o.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one allowed origin")
        return v

    def get_cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> AuthSettings:
    return AuthSettings()
