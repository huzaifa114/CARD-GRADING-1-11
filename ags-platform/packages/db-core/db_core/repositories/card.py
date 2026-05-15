from __future__ import annotations

import uuid
from typing import Optional

from db_core.models.scan import Card, GradingResult, Scan
from db_core.repositories.base import TenantRepository
from sqlalchemy import select


class CardRepository(TenantRepository[Card]):
    model = Card

    async def get_latest_grade(self, card_id: uuid.UUID) -> Optional[GradingResult]:
        """
        Fetch the most recent grading result for a physical card.
        Checks all scans associated with this card and picks the latest completed one.
        """
        stmt = (
            select(GradingResult)
            .join(Scan, Scan.id == GradingResult.scan_id)
            .where(Scan.card_id == card_id)
            .order_by(GradingResult.created_at.desc())
            .limit(1)
        )
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_grading_history(self, card_id: uuid.UUID) -> list[GradingResult]:
        """
        Fetch all historical grading results for a physical card.
        """
        stmt = (
            select(GradingResult)
            .join(Scan, Scan.id == GradingResult.scan_id)
            .where(Scan.card_id == card_id)
            .order_by(GradingResult.created_at.desc())
        )
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
