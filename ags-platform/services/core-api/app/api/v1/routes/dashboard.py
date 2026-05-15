from __future__ import annotations

from app.api.v1.dependencies import (
    CurrentUser,
    get_authenticated_identity,
    get_scoped_db,
)
from db_core.repositories.scan import ScanRepository
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/grading-summary")
async def get_grading_summary(
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Returns high-level statistics for the current organization/dealer.
    """
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    stats = await repo.get_org_stats()
    return stats
