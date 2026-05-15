from __future__ import annotations

from celery import Celery
from kombu import Exchange, Queue


def make_celery(
    broker_url: str,
    result_backend: str,
    broker_type: str = "redis",
) -> Celery:
    """Factory to create a fully configured Celery application."""
    app = Celery(
        "ags",
        broker=broker_url,
        backend=result_backend,
    )

    dlx = Exchange("ags.dlx", type="direct", durable=True)

    queue_kwargs: dict = {}
    if broker_type == "rabbitmq":
        queue_kwargs = {
            "x-queue-type": "quorum",
            "x-delivery-limit": 3,
            "x-dead-letter-exchange": "ags.dlx",
        }

    app.conf.update(
        broker_url=broker_url,
        result_backend=result_backend,
        # Serialization
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        # Reliability
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        task_track_started=True,
        worker_prefetch_multiplier=1,
        # Retry Policies (Enterprise Defaults)
        task_annotations={
            "*": {
                "max_retries": 5,
                "default_retry_delay": 60,  # 1 minute
                "retry_backoff": True,
                "retry_backoff_max": 3600, # 1 hour
                "retry_jitter": True,
            }
        },
        # Result TTL
        result_expires=86400,  # 24h
        # Retry on startup
        broker_connection_retry_on_startup=True,
        broker_connection_retry=True,
        broker_connection_max_retries=10,
        # Queue definitions with dedicated DLQs
        task_queues=[
            Queue("ags.scan", Exchange("ags.direct", type="direct"), routing_key="scan", durable=True),
            Queue("ags.scan.dlq", Exchange("ags.dlx", type="direct"), routing_key="scan.dlq", durable=True),
            
            Queue("ags.infer", Exchange("ags.direct", type="direct"), routing_key="infer", durable=True),
            Queue("ags.infer.dlq", Exchange("ags.dlx", type="direct"), routing_key="infer.dlq", durable=True),
            
            Queue("ags.report", Exchange("ags.direct", type="direct"), routing_key="report", durable=True),
            Queue("ags.report.dlq", Exchange("ags.dlx", type="direct"), routing_key="report.dlq", durable=True),
            
            Queue("ags.import", Exchange("ags.direct", type="direct"), routing_key="import", durable=True),
            Queue("ags.import.dlq", Exchange("ags.dlx", type="direct"), routing_key="import.dlq", durable=True),
            
            Queue("ags.notify", Exchange("ags.direct", type="direct"), routing_key="notify", durable=True),
        ],
        task_routes={
            "app.tasks.scan.*": {"queue": "ags.scan"},
            "app.tasks.inference.*": {"queue": "ags.infer"},
            "app.tasks.report.*": {"queue": "ags.report"},
            "app.tasks.import.*": {"queue": "ags.import"},
            "app.tasks.notify.*": {"queue": "ags.notify"},
        },
        task_default_queue="ags.scan",
    )
    app.conf.beat_schedule = {
        "cleanup-stale-exports-daily": {
            "task": "ags.cleanup.stale_exports",
            "schedule": 86400.0, # 24 hours
        },
        "cleanup-multipart-uploads-hourly": {
            "task": "ags.cleanup.multipart_uploads",
            "schedule": 3600.0, # 1 hour
        },
    }
    return app

from celery.signals import task_prerun, task_postrun
from observability.logging import bind_context, clear_context

@task_prerun.connect
def on_task_prerun(task_id, task, args, kwargs, **info):
    """Bind headers to log context before task execution."""
    request = task.request
    headers = request.get("headers") or {}
    
    bind_context(
        task_id=task_id,
        task_name=task.name,
        correlation_id=headers.get("x-correlation-id"),
        request_id=headers.get("x-request-id"),
        org_id=headers.get("x-org-id"),
    )

@task_postrun.connect
def on_task_postrun(task_id, task, args, kwargs, retval, state, **info):
    """Clear log context after task execution."""
    clear_context()
