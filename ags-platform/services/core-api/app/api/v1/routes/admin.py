from __future__ import annotations

from typing import Any

from app.api.v1.dependencies import CurrentUser, get_db, require_roles
from db_core.repositories.scan import GlobalScanRepository, ScanRepository
from fastapi import APIRouter, Depends, HTTPException, status
from shared_schemas.enums import UserRole
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/stats")
async def get_stats(
    # FIX #10: Explicit RBAC
    user: CurrentUser = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Get scan statistics.
    SUPER_ADMIN: Global stats across all organizations.
    ORG_ADMIN: Own organization stats only.
    """
    if user.role == UserRole.SUPER_ADMIN:
        global_repo = GlobalScanRepository(db)
        stats = await global_repo.get_global_stats()
    elif user.role == UserRole.ORG_ADMIN:
        # ORG_ADMIN must have an org_id
        if not user.org_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Organization ID missing for ORG_ADMIN",
            )
        org_repo = ScanRepository(db, user.org_id)
        stats = await org_repo.get_org_stats()
    else:
        # Should be caught by require_roles, but added for safety
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
        )

    return {"stats": stats}
