from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery = Celery(
    "report_worker",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks"],
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_default_queue=settings.REPORT_QUEUE,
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
