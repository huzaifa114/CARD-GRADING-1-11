from .app import make_celery
from .task import AGSTask


class QueueClient:
    def __init__(self, broker_url: str, result_backend: str) -> None:
        self._celery = make_celery(broker_url, result_backend)

    def enqueue(
        self, task_name: str, args: list = None, kwargs: dict = None, queue: str = "default"
    ):
        from observability.logging import get_context
        ctx = get_context()
        headers = {
            "x-correlation-id": ctx.get("correlation_id") or ctx.get("request_id"),
            "x-request-id": ctx.get("request_id"),
            "x-org-id": ctx.get("org_id"),
        }
        self._celery.send_task(
            task_name,
            args=args or [],
            kwargs=kwargs or {},
            queue=queue,
            headers=headers
        )
