from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class WorkerSettings(BaseSettings):
    """
    Scan Worker Service Settings.
    Loaded from environment variables or .env file.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    SERVICE_NAME: str = "ags-scan-worker"
    LOG_LEVEL: str = "INFO"
    APP_ENV: str = "development"

    # Database — MUST use psycopg2 (sync) for Celery worker
    # Format: postgresql+psycopg2://user:pass@host:5432/db
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"  # noqa: S105 — dev default
    S3_USE_SSL: bool = False
    S3_REGION: str = "us-east-1"

    # Pipeline versioning — stored in DB for training data lineage
    PREPROCESSING_VER: str = "rule-based-v1"
    GRADING_VER: str = "rule-based-v1"

    # Grading weights — must sum to 1.0
    WEIGHT_CENTERING: float = 0.25
    WEIGHT_CORNERS: float = 0.30
    WEIGHT_EDGES: float = 0.30
    WEIGHT_SURFACE: float = 0.15

    # Phase 5: MLOps / Dataset infrastructure settings
    # MLflow tracking URI — used for passive experiment logging
    MLFLOW_TRACKING_URI: str = "http://localhost:5000"
    # S3 buckets for processed assets
    ALIGNED_BUCKET: str = "ags-aligned-scans"
    PREVIEW_BUCKET: str = "ags-preview-scans"
    THUMBNAIL_BUCKET: str = "ags-thumbnail-scans"

    # Inference queue name
    INFERENCE_QUEUE: str = "ags.infer"
    AUTO_RUN_AI_INFERENCE: bool = False


def get_settings() -> WorkerSettings:
    return WorkerSettings()  # type: ignore[call-arg]
