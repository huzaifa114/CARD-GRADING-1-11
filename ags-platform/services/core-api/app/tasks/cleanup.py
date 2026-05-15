import logging
from datetime import datetime, timedelta, timezone

from celery import shared_task
from sqlalchemy import delete, select

from db_core.models import ExportJob, GradingResult, Scan
from db_core.session import create_sync_engine, create_sync_session_factory

from app.core.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

engine = create_sync_engine(settings.DATABASE_URL)
session_factory = create_sync_session_factory(engine)

@shared_task(name="ags.cleanup.stale_exports")
def cleanup_stale_exports():
    """Delete export jobs and files older than 7 days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    logger.info(f"Running stale export cleanup (cutoff: {cutoff})")
    
    with session_factory() as session:
        # 1. Identify jobs to delete
        stmt = select(ExportJob).where(ExportJob.created_at < cutoff)
        jobs = session.execute(stmt).scalars().all()
        
        for job in jobs:
            # Logic to delete S3 file would go here
            logger.info(f"Deleting stale export: {job.id}")
            session.delete(job)
        
        session.commit()

@shared_task(name="ags.cleanup.orphan_reports")
def cleanup_orphan_reports():
    """Cleanup reports that don't have a corresponding scan (integrity check)."""
    # Logic for orphan report cleanup
    pass

@shared_task(name="ags.cleanup.multipart_uploads")
def cleanup_multipart_uploads():
    """Cleanup abandoned S3 multipart uploads."""
    from scripts.storage_cleanup import main as run_s3_cleanup
    import asyncio
    asyncio.run(run_s3_cleanup())
