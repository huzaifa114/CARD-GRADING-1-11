from __future__ import annotations

from queue_client.app import make_celery

from app.core.config import get_settings

settings = get_settings()

celery = make_celery(
    broker_url=settings.CELERY_BROKER_URL,
    result_backend=settings.CELERY_RESULT_BACKEND,
)

from celery.signals import worker_ready
from observability.health_server import start_health_server

# Auto-discover tasks from app.tasks module
celery.autodiscover_tasks(["app"])

@worker_ready.connect
def setup_health_server(sender, **kwargs):
    def ready_check():
        checks = {"worker": "ok"}
        # Basic check: can we connect to redis via the sender's broker?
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
