from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from app.api.v1.dependencies import (
    CommonQueryParams,
    CurrentUser,
    get_authenticated_identity,
    get_scoped_db,
)
from db_core.models.scan import Submission
from db_core.repositories.base import TenantRepository
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/submissions", tags=["Submissions"])


class SubmissionOut(BaseModel):
    id: uuid.UUID
    status: str
    source: Optional[str]
    created_at: datetime


@router.get("/", response_model=list[SubmissionOut])
async def list_submissions(
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    params: CommonQueryParams = Depends(),
) -> list[SubmissionOut]:
    repo = TenantRepository[Submission](
        db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id
    )
    repo.model = Submission
    subs, total = await repo.list_paginated(
        limit=params.limit, offset=params.offset, sort_by=params.sort_by, order=params.order
    )
    return [
        SubmissionOut(
            id=s.id,
            status=s.status if hasattr(s, "status") else "received",
            source=s.source if hasattr(s, "source") else None,
            created_at=s.created_at,
        )
        for s in subs
    ]


@router.get("/{id}/grading-progress")
async def get_submission_progress(
    id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Returns an aggregation of scan statuses for a submission.
    """
    from db_core.repositories.submission import SubmissionRepository

    repo = SubmissionRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    progress = await repo.get_grading_progress(id)
    return progress
