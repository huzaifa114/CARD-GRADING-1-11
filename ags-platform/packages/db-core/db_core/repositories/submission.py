from __future__ import annotations

import uuid

from db_core.models.scan import Scan, Submission
from db_core.repositories.base import TenantRepository
from sqlalchemy import func, select


class SubmissionRepository(TenantRepository[Submission]):
    model = Submission

    async def get_grading_progress(self, submission_id: uuid.UUID) -> dict[str, Any]:
        """
        Aggregate scan statuses for a submission to show overall grading progress.
        Returns detailed stats including counts, percentage, and overall status.
        """
        stmt = (
            select(Scan.status, func.count(Scan.id), func.max(Scan.updated_at))
            .where(Scan.submission_id == submission_id)
            .group_by(Scan.status)
        )
        stmt = self._apply_scopes(stmt)
        result = await self.db.execute(stmt)
        rows = result.all()

        stats = {row[0]: row[1] for row in rows}
        latest_activity = max([row[2] for row in rows if row[2]]) if rows else None

        total = sum(stats.values())
        if total == 0:
            return {
                "submission_id": str(submission_id),
                "total_cards": 0,
                "progress_percent": 0,
                "overall_status": "empty",
                "latest_activity": None,
            }

        completed = stats.get("completed", 0)
        failed = stats.get("failed", 0)
        processing = sum(
            [
                v
                for k, v in stats.items()
                if k not in ["completed", "failed", "uploaded", "validated", "queued"]
            ]
        )
        queued = stats.get("queued", 0) + stats.get("uploaded", 0) + stats.get("validated", 0)

        progress_percent = int((completed / total) * 100) if total > 0 else 0

        # Determine overall status
        if failed > 0 and (completed + failed) == total:
            overall_status = "completed_with_errors"
        elif completed == total:
            overall_status = "completed"
        elif failed == total:
            overall_status = "failed"
        elif processing > 0:
            overall_status = "processing"
        else:
            overall_status = "queued"

        return {
            "submission_id": str(submission_id),
            "total_cards": total,
            "queued": queued,
            "processing": processing,
            "completed": completed,
            "failed": failed,
            "progress_percent": progress_percent,
            "overall_status": overall_status,
            "latest_activity": latest_activity.isoformat() if latest_activity else None,
            "status_breakdown": stats,
        }
