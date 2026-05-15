"""Celery application for AGS Inference Worker.

Queue: ags.infer
Status: Production Ready — handles AI inference tasks for card grading.
"""
from __future__ import annotations

from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery = Celery(
    "ags_inference_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks"],
)

celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    result_expires=3600,
    timezone="UTC",
    enable_utc=True,
    # Route all inference tasks to ags.infer queue
    task_routes={
        "inference_worker.tasks.*": {"queue": "ags.infer"},
    },
)

from celery.signals import worker_ready
from observability.health_server import start_health_server

@worker_ready.connect
def setup_health_server(sender, **kwargs):
    def ready_check():
        checks = {"worker": "ok"}
        try:
            sender.app.broker_connection().ensure_connection(max_retries=1)
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "fail"
        return checks

    start_health_server(
        service_name=settings.SERVICE_NAME,
        port=8080,
        ready_check=ready_check
    )
