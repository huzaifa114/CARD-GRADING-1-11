from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.exceptions import ConflictException, NotFoundException
from app.domain.webhook.service import WebhookService
from db_core.models.scan import ProcessingJob, Scan
from observability.logging import get_logger
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)


class GradingService:
    def __init__(
        self,
        db: AsyncSession,
        queue: Any,
        redis: Any = None,
        webhook: Optional[WebhookService] = None,
    ):
        self.db = db
        self.queue = queue
        self.redis = redis
        self.webhook = webhook

    async def _publish_event(self, event_name: str, payload: dict[str, Any]) -> None:
        if not self.redis:
            return

        org_id = payload.get("org_id")
        scan_id = payload.get("scan_id")
        timestamp = datetime.now(timezone.utc).isoformat()

        event_data = json.dumps({"event": event_name, "payload": payload, "timestamp": timestamp})

        if org_id:
            await self.redis.publish(f"ags:events:org:{org_id}", event_data)
        if scan_id:
            await self.redis.publish(f"scan:{scan_id}:updates", event_data)

        # Trigger webhook for important events
        if self.webhook and event_name in [
            "grading_completed",
            "grading_failed",
            "grading_job_cancelled",
        ]:
            import asyncio

            asyncio.create_task(self.webhook.trigger(event_name, payload))

    async def create_job(
        self,
        scan_id: uuid.UUID,
        org_id: uuid.UUID,
        dealer_id: Optional[uuid.UUID] = None,
        client_id: Optional[uuid.UUID] = None,
        priority: str = "normal",
        ai_inference: bool = True,
    ) -> ProcessingJob:
        """
        Creates and dispatches a grading job. Enforces idempotency by scan_id OR card_id.
        """
        ACTIVE_STATUSES = [
            "dispatched",
            "running",
            "preprocessing",
            "aligned",
            "grading",
            "inferencing",
        ]

        # 1. Fetch scan to get card_id
        scan = await self.db.get(Scan, scan_id)
        if not scan:
            raise NotFoundException("Scan not found")

        # 2. Check for active job for THIS scan
        stmt = select(ProcessingJob).where(
            and_(
                ProcessingJob.scan_id == scan_id,
                ProcessingJob.status.in_(ACTIVE_STATUSES),
            )
        )
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing:
            return existing

        # 3. Check for active job for OTHER scans of the same card (if card_id exists)
        if scan.card_id:
            stmt = (
                select(ProcessingJob)
                .join(Scan)
                .where(
                    and_(Scan.card_id == scan.card_id, ProcessingJob.status.in_(ACTIVE_STATUSES))
                )
            )
            result = await self.db.execute(stmt)
            existing_card_job = result.scalar_one_or_none()
            if existing_card_job:
                logger.info(
                    "active_job_exists_for_card",
                    card_id=str(scan.card_id),
                    job_id=str(existing_card_job.id),
                )
                return existing_card_job

        # 4. Check scan status
        from shared_schemas.enums import ScanStatus

        if scan.status == ScanStatus.COMPLETED and not ai_inference:
            raise ConflictException("Scan already completed grading")

        # 5. Create job
        job_id = uuid.uuid4()
        job = ProcessingJob(
            id=job_id,
            scan_id=scan_id,
            org_id=org_id,
            dealer_id=dealer_id,
            client_id=client_id,
            correlation_id=job_id,
            queue_name="ags.scan",
            status="dispatched",
            attempt_count=1,
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(job)

        # 4. Update scan status
        scan.status = ScanStatus.GRADING
        await self.db.flush()

        # 5. Dispatch
        await self.queue.dispatch_scan(scan_id, org_id)

        await self._publish_event(
            "grading_job_created",
            {
                "job_id": str(job_id),
                "scan_id": str(scan_id),
                "org_id": str(org_id),
                "status": "dispatched",
            },
        )

        return job

    async def cancel_job(self, job_id: uuid.UUID, org_id: uuid.UUID) -> bool:
        """
        Cancels an active grading job and reverts scan status.
        """
        from app.core.state_machine import StateMachine
        from shared_schemas.enums import JobStatus, ScanStatus

        job = await self.db.get(ProcessingJob, job_id)
        if not job or job.org_id != org_id:
            raise NotFoundException("Job not found")

        # 1. Validate Job Transition
        if not StateMachine.validate_job_transition(job.status, JobStatus.CANCELLED):
            raise ConflictException(f"Cannot cancel job in status: {job.status}")

        # 2. Fetch Scan
        scan = await self.db.get(Scan, job.scan_id)
        if scan:
            # Validate Scan Transition
            if StateMachine.validate_scan_transition(scan.status, ScanStatus.CANCELLED):
                scan.status = ScanStatus.CANCELLED
            else:
                logger.warning(
                    "scan_cancellation_state_mismatch", scan_id=str(scan.id), status=scan.status
                )

        # 3. Update Job
        before_status = job.status
        job.status = JobStatus.CANCELLED
        job.completed_at = datetime.now(timezone.utc)

        # 4. Audit Log
        audit_meta = {
            "action": "job_cancelled",
            "before_status": before_status,
            "after_status": JobStatus.CANCELLED,
            "scan_id": str(job.scan_id),
        }

        await self.db.flush()

        await self._publish_event(
            "grading_job_cancelled",
            {
                "job_id": str(job_id),
                "scan_id": str(job.scan_id),
                "org_id": str(org_id),
                "status": JobStatus.CANCELLED,
            },
        )

        logger.info("grading_job_cancelled", job_id=str(job_id), org_id=str(org_id))
        return True
