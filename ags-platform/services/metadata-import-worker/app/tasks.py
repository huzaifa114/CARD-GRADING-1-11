from __future__ import annotations

import asyncio
import uuid
from typing import Any

from app.celery_app import celery
from app.core.config import get_settings
from db_core.session import create_engine, create_session_factory
from storage_client.client import StorageClient

# We will implement the service logic here or import it
# For now, let's implement it robustly in the worker.

async def run_metadata_import_async(job_id: uuid.UUID, overwrite: bool) -> None:
    settings = get_settings()
    
    # 1. Fresh DB Session
    engine = create_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)
    
    # 2. Storage Client
    storage = StorageClient(
        endpoint_url=settings.S3_ENDPOINT_URL,
        access_key=settings.S3_ACCESS_KEY,
        secret_key=settings.S3_SECRET_KEY,
        use_ssl=settings.S3_USE_SSL,
    )
    
    # 3. Import Service (Worker local version or shared)
    from app.service import MetadataImportWorkerService
    
    async with session_factory() as db:
        service = MetadataImportWorkerService(db, storage)
        await service.run_import(job_id, overwrite)
    
    await engine.dispose()

@celery.task(
    name="metadata_import_worker.tasks.process_import",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
)
def process_import(self, job_id: str, overwrite: bool = False) -> None:
    """
    Celery task to handle metadata import.
    Uses asyncio.run to bridge to the async service logic.
    """
    try:
        asyncio.run(run_metadata_import_async(uuid.UUID(job_id), overwrite))
    except Exception as exc:
        # Retry for transient errors (S3 timeouts, DB deadlocks)
        raise self.retry(exc=exc)
