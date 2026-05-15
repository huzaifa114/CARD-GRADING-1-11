from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from app.api.v1.dependencies import (
    CurrentUser,
    get_current_user,
    get_queue,
    get_scoped_db,
    get_storage,
)
from app.core.exceptions import NotFoundException
from db_core.models.scan import ExportJob
from db_core.repositories.base import TenantRepository
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client import StorageClient

router = APIRouter(prefix="/exports", tags=["Exports"])


class ExportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    export_type: str
    export_status: str
    row_count: int
    result_s3_uri: Optional[str]
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime


class ExportCreateIn(BaseModel):
    export_type: str
    filters: Optional[dict[str, Any]] = None


@router.post("/csv", response_model=ExportJobOut, status_code=status.HTTP_201_CREATED)
async def create_export_job(
    data: ExportCreateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
    queue: Any = Depends(get_queue),
) -> ExportJobOut:
    """Create a new background CSV export job."""
    repo = TenantRepository[ExportJob](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = ExportJob

    job = ExportJob(
        id=uuid.uuid4(),
        org_id=user.org_id,
        dealer_id=user.dealer_id,
        client_id=user.client_id,
        export_type=data.export_type,
        export_status="pending",
        filters_json=data.filters,
        created_by=user.id,
        row_count=0,
    )
    session_added = await repo.save(job)

    # Enqueue task
    queue.enqueue(
        "report_worker.tasks.generate_export",
        args=[str(job.id), str(user.org_id)],
        queue="ags.report",
    )

    return ExportJobOut.model_validate(session_added)


@router.get("/{job_id}", response_model=ExportJobOut)
async def get_export_status(
    job_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
) -> ExportJobOut:
    repo = TenantRepository[ExportJob](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = ExportJob
    job = await repo.get_by_id(job_id)
    if not job:
        raise NotFoundException("Export job not found")
    return ExportJobOut.model_validate(job)


@router.get("/{job_id}/download-url")
async def get_export_download_url(
    job_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
) -> dict[str, str]:
    repo = TenantRepository[ExportJob](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = ExportJob
    job = await repo.get_by_id(job_id)
    if not job or not job.result_s3_uri:
        raise NotFoundException("Export file not ready")

    bucket, key = storage.parse_s3_uri(job.result_s3_uri)
    url = await storage.get_presigned_url_raw(bucket, key, expiry=3600)
    return {"url": url}
