import hashlib
import uuid
from typing import TYPE_CHECKING, Any, Optional

from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    NotFoundException,
    ValidationException,
)
from db_core.models.scan import Scan
from db_core.repositories.scan import ScanRepository
from shared_schemas import ScanSource, ScanStatus, StateMachine
from shared_schemas.events import SystemEvent
from storage_client.client import StorageClient, StorageZone

if TYPE_CHECKING:
    from app.domain.webhook.service import WebhookService


from observability.logging import get_logger

logger = get_logger(__name__)


class ScanService:
    def __init__(
        self,
        repo: ScanRepository,
        storage: StorageClient,
        queue: Any,
        redis: Any = None,
        webhook: Optional["WebhookService"] = None,
    ) -> None:
        self.repo = repo
        self.storage = storage
        self.queue = queue
        self.redis = redis
        self.webhook = webhook

    async def _publish_event(
        self, event_name: str, payload: dict[str, Any], entity_type: str = "scan"
    ) -> None:
        """Publishes a standardized SystemEvent to Redis and triggers webhooks."""
        if not self.redis:
            return

        event = SystemEvent.create(
            event=event_name,
            entity_type=entity_type,
            entity_id=payload.get("scan_id") or payload.get("job_id") or "unknown",
            org_id=payload.get("org_id") or str(self.repo.org_id),
            payload=payload,
            dealer_id=payload.get("dealer_id") or str(self.repo.dealer_id)
            if self.repo.dealer_id
            else None,
            client_id=payload.get("client_id") or str(self.repo.client_id)
            if self.repo.client_id
            else None,
        )

        event_json = event.model_dump_json()

        # 1. Org-wide channel
        await self.redis.publish(f"ags:events:org:{event.org_id}", event_json)

        # 2. Scan-specific channel (SSE)
        if event.entity_type == "scan":
            await self.redis.publish(f"scan:{event.entity_id}:updates", event_json)

        # 3. Webhooks for terminal events
        if self.webhook and event_name in [
            "grading_completed",
            "grading_failed",
            "report_generated",
        ]:
            import asyncio

            asyncio.create_task(self.webhook.trigger(event_name, payload))

        # 4. Auto-trigger report on grading completion
        if event_name == "grading_completed":
            import asyncio

            asyncio.create_task(self.dispatch_report(uuid.UUID(payload["scan_id"])))

    def _validate_ownership(self, entity: Any) -> None:
        """Helper to ensure entity belongs to current repo scope."""
        self.repo.validate_ownership(entity)

    # ── Upload flow ──────────────────────────────────────────────

    # Configuration for hardening
    ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/tiff", "image/webp"}
    MAX_UPLOAD_SIZE_BYTES = 100 * 1024 * 1024  # 100MB
    MIN_DIMENSION = 512
    MAX_DIMENSION = 12000

    async def initiate_upload(self, filename: str, content_type: str) -> tuple[str, str, str]:
        """Begin a multipart upload session with MIME validation."""
        if content_type not in self.ALLOWED_MIME_TYPES:
            raise BadRequestException(f"Unsupported image type: {content_type}")

        object_key = f"raw/{uuid.uuid4()}/{filename}"
        upload_id = await self.storage.initiate_multipart_upload(
            StorageZone.RAW, object_key, content_type
        )
        # Fetch first part URL for convenience
        part1_url = await self.storage.get_upload_part_url(
            StorageZone.RAW, object_key, upload_id, 1
        )
        return upload_id, object_key, part1_url

    async def get_part_url(self, object_key: str, upload_id: str, part_number: int) -> str:
        url: str = await self.storage.get_upload_part_url(
            StorageZone.RAW, object_key, upload_id, part_number
        )
        return url

    async def complete_upload(
        self,
        upload_id: str,
        object_key: str,
        parts: list[dict[str, Any]],
        expected_checksum: str,
    ) -> Scan:
        """
        Finalize S3 upload, validate SHA-256, verify dimensions, persist Scan record.
        """
        if not parts:
            raise BadRequestException("No upload parts provided")

        # 1. Seal the multipart upload in S3
        await self.storage.complete_multipart_upload(StorageZone.RAW, object_key, upload_id, parts)

        # 2. Size and Dimension Validation
        # Fetch file metadata/content for validation
        file_bytes = await self.storage.download_file(StorageZone.RAW, object_key)

        if len(file_bytes) > self.MAX_UPLOAD_SIZE_BYTES:
            await self.storage.delete_file(StorageZone.RAW, object_key)
            raise BadRequestException(
                f"File size exceeds limit of {self.MAX_UPLOAD_SIZE_BYTES} bytes"
            )

        # Dimension validation via Pillow
        from io import BytesIO

        from PIL import Image

        try:
            with Image.open(BytesIO(file_bytes)) as img:
                width, height = img.size
                if width < self.MIN_DIMENSION or height < self.MIN_DIMENSION:
                    raise ValidationException(
                        f"Image too small: {width}x{height} (min {self.MIN_DIMENSION})"
                    )
                if width > self.MAX_DIMENSION or height > self.MAX_DIMENSION:
                    raise ValidationException(
                        f"Image too large: {width}x{height} (max {self.MAX_DIMENSION})"
                    )
        except Exception as e:
            if isinstance(e, ValidationException):
                await self.storage.delete_file(StorageZone.RAW, object_key)
                raise
            # Not a valid image
            await self.storage.delete_file(StorageZone.RAW, object_key)
            raise BadRequestException(f"Invalid or corrupted image file: {str(e)}")

        # 3. Streaming SHA-256 validation
        actual_checksum = await self.storage.calculate_sha256(StorageZone.RAW, object_key)

        if actual_checksum != expected_checksum:
            # Move to quarantine so the bad object is isolated
            await self.storage.move_to_quarantine(StorageZone.RAW, object_key)

            # Persist a failed scan record so the failure is traceable in DB
            failed_scan = Scan(
                id=uuid.uuid4(),
                org_id=self.repo.org_id,
                checksum=expected_checksum,  # store what the client claimed
                status=ScanStatus.FAILED,
                raw_s3_uri=f"s3://{StorageZone.RAW.value}/{object_key}",
            )
            self.repo.db.add(failed_scan)
            await self.repo.db.flush()

            # Audit the failure for traceability
            await self.repo.audit_log(
                action="upload_checksum_mismatch",
                entity_type="scan",
                entity_id=failed_scan.id,
                after_json={
                    "object_key": object_key,
                    "expected_checksum": expected_checksum,
                    "actual_checksum": actual_checksum,
                    "quarantined": True,
                },
            )

            raise BadRequestException(
                f"Checksum mismatch: expected {expected_checksum}, "
                f"got {actual_checksum}. Object quarantined."
            )

        # 3. Org-scoped duplicate detection
        existing = await self.repo.get_by_checksum(actual_checksum)
        if existing:
            await self.repo.audit_log(
                action="upload_duplicate_rejected",
                entity_type="scan",
                entity_id=existing.id,
                after_json={
                    "object_key": object_key,
                    "duplicate_of": str(existing.id),
                    "checksum": actual_checksum,
                },
            )
            raise ConflictException(
                f"Scan with checksum {actual_checksum} already exists in your organisation."
            )

        # 4. Persist validated Scan record as QUEUED to avoid status races
        scan = Scan(
            id=uuid.uuid4(),
            org_id=self.repo.org_id,
            checksum=actual_checksum,
            status=ScanStatus.QUEUED,
            source=ScanSource.API,
            raw_s3_uri=f"s3://{StorageZone.RAW.value}/{object_key}",
        )
        self.repo.db.add(scan)

        # 5. Commit before dispatching so the worker can see the record
        await self.repo.db.commit()
        await self.repo.db.refresh(scan)

        # 6. Dispatch to processing queue (Phase 4 integration point)
        await self.queue.dispatch_scan_validated(scan.id, self.repo.org_id)

        # 7. Emit event
        await self._publish_event(
            "scan_uploaded",
            {"scan_id": str(scan.id), "org_id": str(scan.org_id), "status": scan.status},
        )
        return scan

    async def direct_upload(self, filename: str, content_type: str, file_bytes: bytes) -> Scan:
        """Helper for demo/swagger: Handles initiate + actual upload + complete in one go."""
        # 1. Calculate checksum
        checksum = hashlib.sha256(file_bytes).hexdigest()

        # 2. Check for duplicate
        existing = await self.repo.get_by_checksum(checksum)
        if existing:
            return existing

        # 3. Upload to S3
        object_key = f"raw/{uuid.uuid4()}/{filename}"
        s3_uri = await self.storage.upload_file(
            StorageZone.RAW, object_key, file_bytes, content_type
        )

        # 4. Create Scan record
        scan = Scan(
            id=uuid.uuid4(),
            org_id=self.repo.org_id,
            checksum=checksum,
            status=ScanStatus.QUEUED,
            source=ScanSource.API,
            raw_s3_uri=s3_uri,
        )
        self.repo.db.add(scan)
        await self.repo.db.commit()
        await self.repo.db.refresh(scan)

        # 5. Dispatch
        await self.queue.dispatch_scan_validated(scan.id, self.repo.org_id)
        return scan

    # ── Review flow ──────────────────────────────────────────────

    async def submit_review(
        self,
        scan_id: uuid.UUID,
        reviewer_id: uuid.UUID,
        override_grade: float,
        notes: Optional[str] = None,
    ) -> bool:
        """
        Submit an expert review.
        Persists ReviewSession + GradingResult override + AuditLog with before/after.
        """
        scan = await self.repo.get_with_details(scan_id)
        if not scan:
            raise NotFoundException("Scan not found")

        self._validate_ownership(scan)

        # Capture before-state for audit trail
        before = None
        if scan.grade:
            before = {
                "final_grade": str(scan.grade.final_grade),
                "is_ai_graded": scan.grade.is_ai_graded,
            }

        # Atomic persistence: ReviewSession + GradingResult update + status change
        await self.repo.create_review(
            scan_id=scan_id,
            reviewer_id=reviewer_id,
            override_grade=override_grade,
            notes=notes,
        )

        # Full before/after audit log
        await self.repo.audit_log(
            action="scan_expert_review",
            actor_id=reviewer_id,
            entity_type="scan",
            entity_id=scan_id,
            before_json=before,
            after_json={
                "override_grade": override_grade,
                "notes": notes,
                "status": ScanStatus.REVIEWED,
            },
        )

        return True

    # ── AI Inference ─────────────────────────────────────────────

    async def trigger_inference(
        self, scan_id: uuid.UUID, model_version_id: str = None
    ) -> dict[str, Any]:
        """
        Trigger AI inference for a scan.
        """
        scan = await self.repo.get_by_id(scan_id)
        if not scan:
            raise NotFoundException("Scan not found")

        self._validate_ownership(scan)

        # 1. State machine validation
        current_status = ScanStatus(scan.status)
        if not StateMachine.validate_scan_transition(current_status, ScanStatus.INFERENCING):
            raise ConflictException(
                f"Cannot transition scan from {current_status} to {ScanStatus.INFERENCING}"
            )

        # 2. Update status
        await self.repo.update_status(scan_id, ScanStatus.INFERENCING)

        # 3. Commit status update BEFORE dispatching
        await self.repo.db.commit()

        # 4. Dispatch inference with optional model override
        await self.queue.dispatch_inference(scan_id, self.repo.org_id, model_version_id)

        await self._publish_event(
            "ai_inference_started",
            {
                "scan_id": str(scan_id),
                "org_id": str(self.repo.org_id),
                "model_version": model_version_id,
                "status": ScanStatus.INFERENCING,
            },
        )

        return {"status": "inferencing_dispatched", "scan_id": str(scan_id)}

    async def get_ai_detections(self, scan_id: uuid.UUID) -> list[Any]:
        """Fetch AI detections for a scan."""
        scan = await self.repo.get_by_id(scan_id)
        if scan:
            self._validate_ownership(scan)
        return await self.repo.get_ai_detections(scan_id)

    async def get_heatmaps(self, scan_id: uuid.UUID) -> list[Any]:
        """Fetch heatmap/overlay metadata for a scan."""
        scan = await self.repo.get_by_id(scan_id)
        if scan:
            self._validate_ownership(scan)
        return await self.repo.get_heatmaps(scan_id)

    async def dispatch_report(
        self, scan_id: uuid.UUID, report_type: str = "grading_certificate", force: bool = False
    ) -> None:
        """Enqueue report generation task."""
        scan = await self.repo.get_by_id(scan_id)
        if not scan:
            raise NotFoundException("Scan not found")

        self.queue.enqueue(
            "report_worker.tasks.generate_report",
            args=[str(scan_id), str(self.repo.org_id)],
            kwargs={"report_type": report_type, "force": force},
            queue="ags.report",
        )
        logger.info(
            "report_generation_dispatched", scan_id=str(scan_id), org_id=str(self.repo.org_id)
        )
