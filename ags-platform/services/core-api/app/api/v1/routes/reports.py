from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from app.api.v1.dependencies import (
    CommonQueryParams,
    CurrentUser,
    get_current_user,
    get_queue,
    get_scoped_db,
    get_storage,
)
from app.core.exceptions import NotFoundException
from db_core.models.scan import GradingResult, Report, Scan
from db_core.repositories.base import TenantRepository
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client import StorageClient

router = APIRouter(prefix="/reports", tags=["Reports"])


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scan_id: uuid.UUID
    submission_id: Optional[uuid.UUID]
    card_id: Optional[uuid.UUID]
    report_type: str
    report_status: str
    report_version: int
    verification_code: Optional[str]
    report_hash: Optional[str]
    pdf_s3_uri: Optional[str]
    overlay_s3_uri: Optional[str]
    slab_label_pdf_s3_uri: Optional[str]
    generated_at: Optional[datetime]
    created_at: datetime


class ReportGenerateIn(BaseModel):
    scan_id: uuid.UUID
    report_type: str = "grading_certificate"
    force: bool = False


@router.get("/", response_model=list[ReportOut])
async def list_reports(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
    params: CommonQueryParams = Depends(),
) -> list[ReportOut]:
    repo = TenantRepository[Report](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Report
    reports, total = await repo.list_paginated(
        limit=params.limit, offset=params.offset, sort_by=params.sort_by, order=params.order
    )
    return [ReportOut.model_validate(r) for r in reports]


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED)
async def trigger_report_generation(
    data: ReportGenerateIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
    queue: Any = Depends(get_queue),
) -> dict[str, str]:
    """Trigger the report worker for a specific scan."""
    # Verify scan exists and belongs to tenant
    scan_repo = TenantRepository[Scan](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    scan_repo.model = Scan
    scan = await scan_repo.get_by_id(data.scan_id)
    if not scan:
        raise NotFoundException("Scan not found")

    # Dispatch task
    await queue.enqueue(
        "report_worker.tasks.generate_report",
        args=[str(data.scan_id), str(user.org_id)],
        kwargs={"report_type": data.report_type, "force": data.force},
        queue="ags.report",
    )

    return {"status": "queued", "scan_id": str(data.scan_id)}


@router.get("/{report_id}", response_model=ReportOut)
async def get_report_detail(
    report_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
) -> ReportOut:
    repo = TenantRepository[Report](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Report
    report = await repo.get_by_id(report_id)
    if not report:
        raise NotFoundException("Report not found")
    return ReportOut.model_validate(report)


@router.get("/{report_id}/download-url")
async def get_report_download_url(
    report_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
) -> dict[str, str]:
    """Generate a presigned S3 URL for downloading the report PDF."""
    repo = TenantRepository[Report](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Report
    report = await repo.get_by_id(report_id)
    if not report or not report.pdf_s3_uri:
        raise NotFoundException("Report PDF not available")

    bucket, key = storage.parse_s3_uri(report.pdf_s3_uri)
    url = await storage.get_presigned_url_raw(bucket, key, expiry=3600)
    return {"url": url}


@router.get("/{report_id}/verification-payload")
async def get_verification_payload(
    report_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_scoped_db),
) -> dict[str, Any]:
    """Get the payload that would be returned by the public verification API."""
    repo = TenantRepository[Report](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Report
    report = await repo.get_by_id(report_id)
    if not report:
        raise NotFoundException("Report not found")

    # Fetch real grade for verification payload consistency
    grade_stmt = select(GradingResult).where(GradingResult.id == report.grading_result_id)
    grade = (await db.execute(grade_stmt)).scalar_one_or_none()

    return {
        "report_id": str(report.id),
        "verification_code": report.verification_code,
        "final_grade": float(grade.final_grade) if grade else 0.0,
        "issued_at": report.generated_at.isoformat() if report.generated_at else None,
        "report_hash": report.report_hash,
        "verification_status": "verified" if report.report_status == "completed" else "unverified",
    }
