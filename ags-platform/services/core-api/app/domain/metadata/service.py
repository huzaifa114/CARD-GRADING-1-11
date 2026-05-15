from __future__ import annotations

import json
import uuid
from typing import Any

from app.core.exceptions import ConflictException, NotFoundException
from db_core.models.scan import MetadataImportJob
from observability.logging import get_logger
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client.client import StorageClient

logger = get_logger(__name__)


class MetadataImportService:
    def __init__(self, db: AsyncSession, storage: StorageClient, redis: Any = None):
        self.db = db
        self.storage = storage
        self.redis = redis

    async def _publish_event(self, event_name: str, payload: dict[str, Any]) -> None:
        if not self.redis:
            return
        org_id = payload.get("org_id")
        if org_id:
            channel = f"ags:events:org:{org_id}"
            await self.redis.publish(channel, json.dumps({"event": event_name, "payload": payload}))

    async def run_import(self, job_id: uuid.UUID, overwrite: bool = False) -> None:
        """
        Dispatches the metadata import job to the background worker.
        """
        from shared_schemas.enums import MetadataImportStatus

        # 1. Fetch job
        job = await self.db.get(MetadataImportJob, job_id)
        if not job:
            raise NotFoundException("Import job not found")

        # 2. Basic validation before dispatch
        if job.status in [MetadataImportStatus.IMPORTING, MetadataImportStatus.COMPLETED]:
            raise ConflictException(f"Job is already {job.status}")

        # 3. Dispatch to Celery
        # We use a naming convention that matches our queue-client config
        from app.core.celery_app import celery

        celery.send_task(
            "metadata_import_worker.tasks.process_import",
            args=[str(job_id), overwrite],
            queue="ags.import",
        )

        logger.info("metadata_import_dispatched", job_id=str(job_id))
