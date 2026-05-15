from __future__ import annotations

import logging
from typing import Any

from celery import Task

logger = logging.getLogger(__name__)


class AGSTask(Task):
    """Base task class for AGS with automatic DLQ routing on failure."""

    abstract = True
    max_retries = 5
    default_retry_delay = 60

    def on_failure(self, exc: Exception, task_id: str, args: Any, kwargs: Any, einfo: Any) -> None:
        """Handle task failure by routing to DLQ if retries are exhausted."""
        # Check if we have exhausted retries
        retries = self.request.retries
        if retries >= self.max_retries:
            # Determine DLQ name based on the task's queue
            # Default to the primary queue's .dlq suffix
            queue_name = self.request.delivery_info.get("routing_key", "ags.default")
            dlq_name = f"{queue_name}.dlq"

            logger.error(
                "task_failed_retries_exhausted",
                task_name=self.name,
                task_id=task_id,
                retries=retries,
                error=str(exc),
                routing_to_dlq=dlq_name
            )

            # Manually route the failed payload to the DLQ
            # We use send_task to push a special "failed_job" event to the DLQ
            self.app.send_task(
                "ags.dlq.process_failed",
                args=[task_id, self.name, str(exc), args, kwargs],
                queue=dlq_name
            )
        
        super().on_failure(exc, task_id, args, kwargs, einfo)
