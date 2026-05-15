from __future__ import annotations

import json
import uuid
from typing import Any, Optional

from app.api.v1.dependencies import (
    CurrentUser,
    get_authenticated_identity,
    get_queue,
    get_redis,
    get_scoped_db,
    get_settings,
)
from app.core.exceptions import NotFoundException
from app.domain.grading.service import GradingService
from app.domain.webhook.service import WebhookService
from db_core.models.scan import ProcessingJob
from db_core.repositories.base import TenantRepository
from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/grading", tags=["Grading"])


class GradingJobRequest(BaseModel):
    scan_id: uuid.UUID
    priority: str = "normal"
    ai_inference: bool = True
    options: Optional[dict] = None


class GradingJobResponse(BaseModel):
    job_id: uuid.UUID
    status: str


def _make_service(
    db: AsyncSession,
    queue: Any,
    redis: Any = None,
    settings: Any = None,
) -> GradingService:
    webhook = None
    if settings and settings.NESTJS_CALLBACK_URL:
        webhook = WebhookService(
            callback_url=settings.NESTJS_CALLBACK_URL,
            secret=settings.INTERNAL_SERVICE_SECRET,
        )
    return GradingService(db, queue, redis=redis, webhook=webhook)


@router.post("/jobs", response_model=GradingJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_grading_job(
    request: GradingJobRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
) -> GradingJobResponse:
    """
    Dispatches a new grading job for a scan.
    Enforces idempotency and tenant isolation.
    """
    service = _make_service(db, queue, redis=redis, settings=settings)
    job = await service.create_job(
        scan_id=request.scan_id,
        org_id=user.org_id,
        dealer_id=user.dealer_id,
        client_id=user.client_id,
        priority=request.priority,
        ai_inference=request.ai_inference,
    )

    return GradingJobResponse(job_id=job.id, status=job.status)


@router.get("/jobs/{job_id}", response_model=GradingJobResponse)
async def get_job_status(
    job_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
) -> GradingJobResponse:
    """
    Returns the current status of a grading job.
    """
    repo = TenantRepository[ProcessingJob](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = ProcessingJob
    job = await repo.get_by_id(job_id)
    if not job:
        raise NotFoundException("Job not found")
    return GradingJobResponse(job_id=job.id, status=job.status)


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(
    job_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
):
    """
    Cancels an active grading job.
    """
    service = _make_service(db, queue, redis=redis, settings=settings)
    await service.cancel_job(job_id, user.org_id)
    return {"status": "cancelled"}


@router.get("/jobs/{job_id}/events")
async def stream_job_events(
    job_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    redis: Any = Depends(get_redis),
) -> StreamingResponse:
    """
    SSE stream for job and scan events.
    """
    repo = TenantRepository[ProcessingJob](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = ProcessingJob
    job = await repo.get_by_id(job_id)
    if not job:
        raise NotFoundException("Job not found")

    async def event_generator():
        # Yield current status
        yield f"data: {json.dumps({'status': job.status, 'job_id': str(job_id), 'scan_id': str(job.scan_id)})}\n\n"

        if job.status in ("completed", "failed", "cancelled"):
            return

        pubsub = redis.pubsub()
        # Subscribe to both scan-specific and org-wide channels
        scan_channel = f"scan:{job.scan_id}:updates"
        org_channel = f"ags:events:org:{user.org_id}"

        await pubsub.subscribe(scan_channel, org_channel)

        try:
            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
                if msg:
                    yield f"data: {msg['data']}\n\n"
                    # Optionally break on terminal status for this scan
                    try:
                        data = json.loads(msg["data"])
                        if data.get("event") in [
                            "grading_completed",
                            "grading_failed",
                            "grading_job_cancelled",
                        ]:
                            break
                    except Exception:
                        continue
                else:
                    yield ": ping\n\n"
        finally:
            await pubsub.unsubscribe(scan_channel, org_channel)
            await pubsub.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")
