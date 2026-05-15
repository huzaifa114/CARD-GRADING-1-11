from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class InferenceWorkerSettings(BaseSettings):
    """Inference Worker Service Settings.

    Phase 5: Service is registered but AI_INFERENCE_ENABLED remains False.
    No model loading occurs until explicitly enabled by operator.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    SERVICE_NAME: str = "ags-inference-worker"
    LOG_LEVEL: str = "INFO"
    APP_ENV: str = "development"

    # Database — sync driver for Celery worker
    DATABASE_URL: str = "postgresql+psycopg2://ags:ags_dev_pass@localhost:5432/ags_db"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # MLflow
    MLFLOW_TRACKING_URI: str = "http://localhost:5000"
    MLFLOW_MODEL_NAME: str = "ags-card-grader"

    # S3 / MinIO
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"  # noqa: S105
    S3_USE_SSL: bool = False
    S3_REGION: str = "us-east-1"
    MODEL_BUCKET: str = "ags-models"
    INFERENCE_OUTPUT_BUCKET: str = "ags-inference-outputs"

    # AI Inference Gate — MUST remain False until client approves AI rollout
    # Setting this to True requires explicit client approval and Phase 6 implementation
    AI_INFERENCE_ENABLED: bool = False

    # Model configuration (for future use — not loaded in Phase 5)
    MODEL_WEIGHTS_PATH: str = "/app/models/best.pt"
    MODEL_CONFIDENCE_THRESHOLD: float = 0.5
    MODEL_IOU_THRESHOLD: float = 0.45
    DEVICE: str = "auto"


def get_settings() -> InferenceWorkerSettings:
    return InferenceWorkerSettings()
