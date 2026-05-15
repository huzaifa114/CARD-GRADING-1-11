from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Optional

from db_core.models.mlops import HeatmapMetadata
from db_core.models.scan import AiDetection, GradingResult, ReviewSession, Scan
from db_core.repositories.base import TenantRepository
from shared_schemas import ScanStatus
from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import selectinload


class ScanRepository(TenantRepository[Scan]):
    """
    Org-scoped repository for Scan management.
    Enforces org_id filtering on all queries via TenantRepository base.
    """

    model = Scan

    async def get_by_checksum(self, checksum: str) -> Optional[Scan]:
        """
        Check for duplicate checksum within the current scope (Org/Dealer/Client).
        Prevents cross-tenant checksum collisions.
        """
        stmt = select(self.model).where(self.model.checksum == checksum)
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_with_details(self, scan_id: uuid.UUID) -> Optional[Scan]:
        """
        Fetch a scan with its grading results and review history.
        """
        stmt = (
            select(self.model)
            .where(self.model.id == scan_id)
            .options(
                selectinload(self.model.grade),
                selectinload(self.model.reviews),
            )
        )
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def update_status(self, scan_id: uuid.UUID, status: ScanStatus) -> bool:
        """
        Atomic status update for a scan within the current scope.
        """
        stmt = (
            update(self.model)
            .where(self.model.id == scan_id)
            .values(status=status.value, updated_at=func.now())
        )
        # Apply scopes
        stmt = stmt.where(self.model.org_id == self.org_id)
        if self.dealer_id and hasattr(self.model, "dealer_id"):
            stmt = stmt.where(self.model.dealer_id == self.dealer_id)
        if self.client_id and hasattr(self.model, "client_id"):
            stmt = stmt.where(self.model.client_id == self.client_id)
        if hasattr(self.model, "deleted_at"):
            stmt = stmt.where(self.model.deleted_at.is_(None))

        result: CursorResult[Any] = await self.db.execute(stmt)  # type: ignore[assignment]
        return bool(result.rowcount > 0)

    async def create_review(
        self,
        scan_id: uuid.UUID,
        reviewer_id: uuid.UUID,
        override_grade: float,
        notes: Optional[str] = None,
    ) -> ReviewSession:
        """
        Atomic expert review submission.
        """
        # 1. Create ReviewSession
        session = ReviewSession(
            id=uuid.uuid4(),
            scan_id=scan_id,
            org_id=self.org_id,
            dealer_id=self.dealer_id,
            client_id=self.client_id,
            reviewer_id=reviewer_id,
            override_grade=Decimal(str(override_grade)),
            notes=notes,
        )
        self.db.add(session)

        # 2. Handle GradingResult (Versioning)
        stmt = (
            select(GradingResult)
            .where(GradingResult.scan_id == scan_id)
            .order_by(GradingResult.version.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        latest_grade = result.scalar_one_or_none()

        if latest_grade:
            new_grade = GradingResult(
                id=uuid.uuid4(),
                scan_id=scan_id,
                org_id=self.org_id,
                dealer_id=self.dealer_id,
                client_id=self.client_id,
                version=latest_grade.version + 1,
                original_result_id=latest_grade.id,
                final_grade=Decimal(str(override_grade)),
                is_ai_graded=False,
                is_locked=True,
                manual_override=True,
                centering_score=latest_grade.centering_score,
                edge_score=latest_grade.edge_score,
                corner_score=latest_grade.corner_score,
                surface_score=latest_grade.surface_score,
                grading_profile=latest_grade.grading_profile,
            )
            self.db.add(new_grade)
        else:
            new_grade = GradingResult(
                id=uuid.uuid4(),
                scan_id=scan_id,
                org_id=self.org_id,
                dealer_id=self.dealer_id,
                client_id=self.client_id,
                version=1,
                final_grade=Decimal(str(override_grade)),
                is_ai_graded=False,
                is_locked=True,
                manual_override=True,
            )
            self.db.add(new_grade)

        # 3. Update Scan Status
        await self.update_status(scan_id, ScanStatus.REVIEWED)

        # 4. Audit Log
        await self.audit_log(
            action="expert_review_submitted",
            actor_id=reviewer_id,
            entity_type="scan",
            entity_id=scan_id,
            after_json={"override_grade": override_grade},
            metadata_json={"review_session_id": str(session.id)},
        )

        return session

    async def get_org_stats(self) -> dict[str, int]:
        """
        Aggregate scan counts by status for the current scope.
        """
        stmt = select(self.model.status, func.count(self.model.id))
        stmt = self._apply_scopes(stmt)
        stmt = stmt.group_by(self.model.status)
        result = await self.db.execute(stmt)
        return {row[0]: row[1] for row in result.all()}

    async def get_ai_detections(self, scan_id: uuid.UUID) -> list[AiDetection]:
        """Fetch all AI detections for a scan."""
        stmt = select(AiDetection).where(
            AiDetection.org_id == self.org_id, AiDetection.scan_id == scan_id
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_heatmaps(self, scan_id: uuid.UUID) -> list[HeatmapMetadata]:
        """Fetch all heatmap/overlay metadata for a scan."""
        stmt = select(HeatmapMetadata).where(
            HeatmapMetadata.org_id == self.org_id, HeatmapMetadata.scan_id == scan_id
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())


class GlobalScanRepository:
    """
    Unscoped repository for System Admin usage.
    Used exclusively for global platform-wide statistics.
    """

    def __init__(self, db: Any):
        self.db = db

    async def get_global_stats(self) -> dict[str, int]:
        """
        Aggregate scan counts by status across the entire platform.
        """
        stmt = (
            select(Scan.status, func.count(Scan.id))
            .where(Scan.deleted_at.is_(None))
            .group_by(Scan.status)
        )
        result = await self.db.execute(stmt)
        return {row[0]: row[1] for row in result.all()}
