from __future__ import annotations

import json
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import redis as sync_redis
from celery import Task
from celery.utils.log import get_task_logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from db_core.models.mlops import AuditLog, DatasetSample
from db_core.models.scan import Scan, ProcessingJob
from db_core.session import sync_tenant_session, create_sync_session_factory, create_sync_engine
from shared_schemas import JobStatus, ScanStatus, StateMachine, SystemEvent

from app.celery_app import celery
from app.core.config import get_settings
from app.pipeline import preprocess, alignment, centering, edges, corners, surface, grading
from app.pipeline.grading import run_rule_based_grading

settings = get_settings()
logger = get_task_logger(__name__)

# Initialize sync engine and session factory for worker
_engine = create_sync_engine(settings.DATABASE_URL)
_session_factory = create_sync_session_factory(_engine)

# Redis for SSE events (sync)
_redis = sync_redis.from_url(settings.REDIS_URL, decode_responses=True)

# S3 buckets from settings
ALIGNED_BUCKET = settings.ALIGNED_BUCKET
PREVIEW_BUCKET = settings.PREVIEW_BUCKET
THUMBNAIL_BUCKET = settings.THUMBNAIL_BUCKET


def _publish_event(scan_id: str, org_id: uuid.UUID, event_name: str, payload: dict[str, Any]) -> None:
    """Publish a standardized SystemEvent to Redis."""
    event = SystemEvent.create(
        event=event_name,
        entity_type="scan",
        entity_id=scan_id,
        org_id=org_id,
        payload=payload,
    )
    channel = f"scan:{scan_id}:updates"
    _redis.publish(channel, event.model_dump_json())
    logger.info("sse_published", extra={"channel": channel, "event": event_name})


# ── DB helpers (run inside sync_tenant_session) ───────────────

def _update_scan_status(session: Session, scan_id: uuid.UUID, next_status: ScanStatus) -> None:
    scan = session.get(Scan, scan_id)
    if not scan:
        return
    
    current_status = ScanStatus(scan.status)
    if StateMachine.validate_scan_transition(current_status, next_status):
        scan.status = next_status
        scan.updated_at = datetime.now(timezone.utc)
    else:
        logger.warning("invalid_scan_transition", extra={
            "scan_id": str(scan_id),
            "from": current_status,
            "to": next_status
        })


def _update_job(
    session: Session,
    job_id: uuid.UUID,
    **kwargs: Any,
) -> None:
    job = session.get(ProcessingJob, job_id)
    if not job:
        return
    
    if "status" in kwargs:
        next_status = JobStatus(kwargs["status"])
        current_status = JobStatus(job.status)
        if not StateMachine.validate_job_transition(current_status, next_status):
            logger.warning("invalid_job_transition", extra={
                "job_id": str(job_id),
                "from": current_status,
                "to": next_status
            })
            # We still apply it for now but log warning
    
    for key, value in kwargs.items():
        setattr(job, key, value)
    job.updated_at = datetime.now(timezone.utc)


def _write_audit(
    session: Session,
    org_id: uuid.UUID,
    action: str,
    entity_id: uuid.UUID,
    after_json: dict[str, Any],
) -> None:
    log = AuditLog(
        id=uuid.uuid4(),
        org_id=org_id,
        action=action,
        entity_type="scan",
        entity_id=entity_id,
        after_json=after_json,
    )
    session.add(log)


def _write_dataset_sample(
    session: Session,
    scan_id: uuid.UUID,
    org_id: uuid.UUID,
    raw_s3_uri: str,
    aligned_s3_uri: str,
    grading_ver: str,
    preprocessing_ver: str,
    final_grade: float,
    duplicate_hash: str,
) -> None:
    """Phase 5: Passively capture scan lineage for future ML training datasets."""
    sample = DatasetSample(
        id=uuid.uuid4(),
        scan_id=scan_id,
        org_id=org_id,
        raw_s3_uri=raw_s3_uri,
        aligned_s3_uri=aligned_s3_uri,
        grading_ver=grading_ver,
        preprocessing_ver=preprocessing_ver,
        qa_status="pending",
        duplicate_hash=duplicate_hash,
        metadata_json={
            "final_grade": final_grade,
            "source": "rule_based_pipeline",
            "is_ai_graded": False,
        },
    )
    session.add(sample)


# ── Celery task ───────────────────────────────────────────────


@celery.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="scan_worker.tasks.process_scan",
    queue="ags.scan",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
    reject_on_worker_lost=True,
)
def process_scan(self: Task, scan_id: str, org_id: str) -> dict[str, Any]:
    """
    Full rule-based scan processing pipeline.
    """
    import time
    start_time = time.time()
    scan_uuid = uuid.UUID(scan_id)
    org_uuid = uuid.UUID(org_id)
    job_id = uuid.uuid4()
    attempt = (self.request.retries or 0) + 1

    logger.info("process_scan_started", extra={"scan_id": scan_id, "attempt": attempt})

    # ── Create ProcessingJob record ────────────────────────────
    with sync_tenant_session(_session_factory, org_id) as session:
        job = ProcessingJob(
            id=job_id,
            scan_id=scan_uuid,
            org_id=org_uuid,
            correlation_id=uuid.UUID(self.request.id or str(uuid.uuid4())),
            queue_name="ags.scan",
            worker_name=self.request.hostname or "unknown",
            celery_task_id=self.request.id,
            status=JobStatus.RUNNING,
            attempt_count=attempt,
            started_at=datetime.now(timezone.utc),
        )
        session.add(job)

    # ── Stage 0: fetch scan raw_s3_uri ─────────────────────────
    with sync_tenant_session(_session_factory, org_id) as session:
        row = session.execute(
            select(Scan.raw_s3_uri, Scan.status).where(Scan.id == scan_uuid)
        ).one_or_none()

    if row is None:
        return _handle_failure(
            session_factory=_session_factory,
            scan_uuid=scan_uuid,
            org_uuid=org_uuid,
            job_id=job_id,
            scan_id=scan_id,
            exc=ValueError(f"Scan {scan_id} not found or inaccessible for org {org_id}"),
            retryable=False,
        )

    raw_s3_uri: str = row[0]

    # ── Stage 1: preprocessing ─────────────────────────────────
    try:
        with sync_tenant_session(_session_factory, org_id) as session:
            _update_scan_status(session, scan_uuid, ScanStatus.PREPROCESSING)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.PREPROCESSING, "stage": "preprocess"})

        pre_result = preprocess.run(
            s3_uri=raw_s3_uri,
            endpoint_url=settings.S3_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY,
            secret_key=settings.S3_SECRET_KEY,
            use_ssl=settings.S3_USE_SSL,
            region=settings.S3_REGION,
        )

    except (FileNotFoundError, ValueError) as exc:
        return _handle_failure(session_factory=_session_factory, scan_uuid=scan_uuid,
                               org_uuid=org_uuid, job_id=job_id, scan_id=scan_id,
                               exc=exc, retryable=False)
    except Exception as exc:
        return _handle_failure(_session_factory, scan_uuid, org_uuid, job_id, scan_id,
                               exc, retryable=True, task=self)

    # ── Stage 2: alignment ─────────────────────────────────────
    try:
        align_result = alignment.run(pre_result.image)

        with sync_tenant_session(_session_factory, org_id) as session:
            _update_scan_status(session, scan_uuid, ScanStatus.ALIGNED)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {
            "status": ScanStatus.ALIGNED,
            "stage": "alignment",
            "card_detected": align_result.card_detected,
        })

    except Exception as exc:
        return _handle_failure(_session_factory, scan_uuid, org_uuid, job_id, scan_id,
                               exc, retryable=True, task=self)

    # ── Stage 3: component scoring (grading sub-stages) ────────
    try:
        with sync_tenant_session(_session_factory, org_id) as session:
            _update_scan_status(session, scan_uuid, ScanStatus.GRADING)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.GRADING, "stage": "centering"})

        centering_result = centering.run(align_result.image)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.GRADING, "stage": "edges"})

        edge_result = edges.run(align_result.image)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.GRADING, "stage": "corners"})

        corner_result = corners.run(align_result.image)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.GRADING, "stage": "surface"})

        surface_result = surface.run(align_result.image)
        _publish_event(scan_id, org_uuid, "scan_processing_stage", {"status": ScanStatus.GRADING, "stage": "final_grade"})

        grade_output = run_rule_based_grading(
            centering_score=centering_result.score,
            edge_score=edge_result.score,
            corner_score=corner_result.score,
            surface_score=surface_result.score,
            profile_name="balanced",
            centering_metrics=centering_result.metrics,
            edge_metrics=edge_result.metrics,
            corner_metrics=corner_result.metrics,
            surface_metrics=surface_result.metrics,
        )

    except Exception as exc:
        return _handle_failure(_session_factory, scan_uuid, org_uuid, job_id, scan_id,
                               exc, retryable=True, task=self)

    # ── Stage 4: upload aligned images, persist results ─────────
    try:
        import time  # noqa: PLC0415
        import cv2  # noqa: PLC0415
        
        # Aligned image uploads omitted for brevity in snippet but kept in real code...
        # [ALIGNED UPLOAD LOGIC HERE]
        # (Assuming it's the same as before, I'll just keep the status updates)
        
        # 1. High-Res Aligned (2000x2800)
        encoded, buf = cv2.imencode(".jpg", align_result.image, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not encoded:
            raise RuntimeError("Failed to encode high-res aligned image")
        
        aligned_key = f"aligned/{scan_id}/aligned_highres.jpg"
        aligned_uri = preprocess.upload_to_s3(
            image_bytes=bytes(buf),
            bucket=ALIGNED_BUCKET,
            key=aligned_key,
            endpoint_url=settings.S3_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY,
            secret_key=settings.S3_SECRET_KEY,
            content_type="image/jpeg",
            use_ssl=settings.S3_USE_SSL,
            region=settings.S3_REGION,
        )

        # 2. Preview (500x700)
        preview_img = cv2.resize(align_result.image, (500, 700), interpolation=cv2.INTER_AREA)
        encoded_p, buf_p = cv2.imencode(".jpg", preview_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not encoded_p:
            raise RuntimeError("Failed to encode preview image")
        
        preview_key = f"previews/{scan_id}/preview.jpg"
        preview_uri = preprocess.upload_to_s3(
            image_bytes=bytes(buf_p),
            bucket=PREVIEW_BUCKET,
            key=preview_key,
            endpoint_url=settings.S3_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY,
            secret_key=settings.S3_SECRET_KEY,
            content_type="image/jpeg",
            use_ssl=settings.S3_USE_SSL,
            region=settings.S3_REGION,
        )

        # 3. Thumbnail (150x210)
        thumb_img = cv2.resize(align_result.image, (150, 210), interpolation=cv2.INTER_AREA)
        encoded_t, buf_t = cv2.imencode(".jpg", thumb_img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not encoded_t:
            raise RuntimeError("Failed to encode thumbnail image")
            
        thumb_key = f"thumbnails/{scan_id}/thumb.jpg"
        thumb_uri = preprocess.upload_to_s3(
            image_bytes=bytes(buf_t),
            bucket=THUMBNAIL_BUCKET,
            key=thumb_key,
            endpoint_url=settings.S3_ENDPOINT_URL,
            access_key=settings.S3_ACCESS_KEY,
            secret_key=settings.S3_SECRET_KEY,
            content_type="image/jpeg",
            use_ssl=settings.S3_USE_SSL,
            region=settings.S3_REGION,
        )

        processing_duration = time.time() - start_time
        now = datetime.now(timezone.utc)
        with sync_tenant_session(_session_factory, org_id) as session:
            # Update Scan fields
            _update_scan_status(session, scan_uuid, ScanStatus.COMPLETED)
            scan = session.get(Scan, scan_uuid)
            if scan:
                scan.aligned_s3_uri = aligned_uri
                scan.preview_s3_uri = preview_uri
                scan.thumbnail_s3_uri = thumb_uri
                scan.preprocessing_ver = settings.PREPROCESSING_VER
                scan.grading_ver = settings.GRADING_VER
                scan.processed_at = now

            # Persist GradingResult
            grading.persist_grading_result(
                session=session,
                scan_id=scan_uuid,
                org_id=org_uuid,
                output=grade_output,
                grading_ver=settings.GRADING_VER,
            )
            # Phase 5: Passive lineage capture
            _write_dataset_sample(
                session=session,
                scan_id=scan_uuid,
                org_id=org_uuid,
                raw_s3_uri=raw_s3_uri,
                aligned_s3_uri=aligned_uri,
                grading_ver=settings.GRADING_VER,
                preprocessing_ver=settings.PREPROCESSING_VER,
                final_grade=grade_output.final_grade,
                duplicate_hash=pre_result.raw_hash,
            )
            # Mark job complete
            _update_job(session, job_id,
                        status=JobStatus.COMPLETED,
                        completed_at=now)
            # Audit log
            _write_audit(session, org_uuid, "scan_processing_completed", scan_uuid, {
                "final_grade": grade_output.final_grade,
                "is_ai_graded": False,
                "grading_ver": settings.GRADING_VER,
                "aligned_s3_uri": aligned_uri,
                "processing_duration_sec": round(processing_duration, 2),
            })

        _publish_event(scan_id, org_uuid, "grading_completed", {
            "scan_id": scan_id,
            "status": ScanStatus.COMPLETED,
            "stage": "done",
            "final_grade": grade_output.final_grade,
            "confidence": grade_output.confidence,
        })

        logger.info(
            "process_scan_completed",
            extra={"scan_id": scan_id, "final_grade": grade_output.final_grade},
        )

        # ── Stage 5: Trigger Report Generation ────────────────────
        logger.info("report_generation_dispatched", extra={"scan_id": scan_id})
        self.app.send_task(
            "report_worker.tasks.generate_report",
            args=[scan_id, org_id],
            queue="ags.report",
        )

        # ── Optional Stage 6: Trigger AI Inference ────────────────
        if settings.AUTO_RUN_AI_INFERENCE:
            logger.info("auto_inference_dispatched", extra={"scan_id": scan_id})
            self.app.send_task(
                "inference_worker.tasks.run_inference",
                args=[scan_id, org_id],
                queue=settings.INFERENCE_QUEUE,
            )
            with sync_tenant_session(_session_factory, org_id) as session:
                _update_scan_status(session, scan_uuid, ScanStatus.INFERENCING)

        return {
            "scan_id": scan_id,
            "status": ScanStatus.COMPLETED,
            "final_grade": grade_output.final_grade,
            "confidence": grade_output.confidence,
        }

    except Exception as exc:
        return _handle_failure(_session_factory, scan_uuid, org_uuid, job_id, scan_id,
                               exc, retryable=True, task=self)


# ── Failure handler ───────────────────────────────────────────

def _handle_failure(
    session_factory: Any,
    scan_uuid: uuid.UUID,
    org_uuid: uuid.UUID,
    job_id: uuid.UUID,
    scan_id: str,
    exc: Exception,
    retryable: bool,
    task: Any = None,
) -> dict[str, Any]:
    """
    Centralised failure path.
    """
    error_msg = str(exc)
    tb = traceback.format_exc()
    org_id = str(org_uuid)
    now = datetime.now(timezone.utc)

    print(f"\n--- TASK FAILED ---\nError: {error_msg}\n{tb}\n-------------------\n")
    logger.error(
        f"process_scan_failed: {error_msg}",
        extra={
            "scan_id": scan_id,
            "error": error_msg,
            "retryable": retryable,
            "attempt": (task.request.retries or 0) + 1 if task else 1,
        }
    )

    try:
        with sync_tenant_session(session_factory, org_id) as session:
            _update_scan_status(session, scan_uuid, ScanStatus.FAILED)
            _update_job(session, job_id,
                        status=JobStatus.FAILED,
                        error_message=error_msg,
                        error_traceback=tb[:4000],
                        completed_at=now)
            _write_audit(session, org_uuid, "scan_processing_failed", scan_uuid, {
                "error": error_msg,
                "retryable": retryable,
            })
    except Exception as db_exc:
        logger.error(f"failure_handler_db_error: {type(db_exc).__name__}: {db_exc}", extra={"db_error": str(db_exc)})

    _publish_event(scan_id, org_uuid, "grading_failed", {"status": ScanStatus.FAILED, "stage": "error", "error": error_msg})

    if retryable and task is not None:
        raise task.retry(exc=exc)

    return {"scan_id": scan_id, "status": ScanStatus.FAILED, "error": error_msg}
