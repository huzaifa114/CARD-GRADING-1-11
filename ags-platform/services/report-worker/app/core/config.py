from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class ReportSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "AGS Report Worker"
    SERVICE_NAME: str = "report-worker"
    APP_ENV: str = "development"

    # Redis (Celery Broker)
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    REDIS_URL: str = "redis://localhost:6379/0"
    REPORT_QUEUE: str = "ags.report"

    # Database
    DATABASE_URL: str = "postgresql://ags:ags_dev_pass@localhost:5432/ags_db"

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_REGION: str = "us-east-1"
    S3_USE_SSL: bool = False
    REPORTS_BUCKET: str = "ags-reports"

    # Internal service secret & Webhooks
    INTERNAL_SERVICE_SECRET: str = "dev_secret_only"
    NESTJS_CALLBACK_URL: str = "http://localhost:3000/api/v1/callbacks/ags"

    from pydantic import model_validator

    @model_validator(mode="after")
    def validate_prod_secrets(self) -> ReportSettings:
        if self.APP_ENV == "production":
            if self.S3_SECRET_KEY == "minioadmin":
                raise ValueError("S3_SECRET_KEY must be changed in production")
            if self.INTERNAL_SERVICE_SECRET == "dev_secret_only":
                raise ValueError(
                    "INTERNAL_SERVICE_SECRET must be set and not use dev default in production"
                )
            if len(self.INTERNAL_SERVICE_SECRET) < 32:
                raise ValueError("INTERNAL_SERVICE_SECRET is too weak (min 32 chars)")
        return self


def get_settings() -> ReportSettings:
    return ReportSettings()
