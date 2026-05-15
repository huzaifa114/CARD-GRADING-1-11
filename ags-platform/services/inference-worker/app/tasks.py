from __future__ import annotations

import asyncio
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

import cv2
import numpy as np
import redis as sync_redis
from celery import Task
from celery.utils.log import get_task_logger
from db_core.models import (
    AiDetection,
    AuditLog,
    GradingResult,
    HeatmapMetadata,
    InferenceJob,
    ModelRegistry,
    Scan,
)
from db_core.session import create_sync_engine, create_sync_session_factory, sync_tenant_session
from grading_engine.engine import run_hybrid_grading
from sqlalchemy import delete, select, update
from storage_client.client import StorageClient

from app.celery_app import celery
from app.core.config import get_settings
from app.inference.loader import YOLOLoader
from app.inference.predictor import YOLOPredictor

logger = get_task_logger(__name__)
settings = get_settings()

# ── AI Inference Pipeline Components ──────────────────────────
_loader = YOLOLoader()
_predictor = YOLOPredictor(_loader)

# ── Shared DB engine ──────────────────────────────────────────
_engine = create_sync_engine(settings.DATABASE_URL)
_session_factory = create_sync_session_factory(_engine)

# ── Redis (for progress updates) ─────────────────────────────
_redis: Any = sync_redis.from_url(settings.REDIS_URL, decode_responses=True)

from shared_schemas import JobStatus, ScanStatus, StateMachine, SystemEvent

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


def _update_scan_status(session, scan_id: uuid.UUID, next_status: ScanStatus) -> None:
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


def _update_job(session, job_id: uuid.UUID, next_status: JobStatus, **kwargs: Any) -> None:
    job = session.get(InferenceJob, job_id)
    if not job:
        return
    current_status = JobStatus(job.status)
    if StateMachine.validate_job_transition(current_status, next_status):
        job.status = next_status
        for k, v in kwargs.items():
            setattr(job, k, v)
        job.updated_at = datetime.now(timezone.utc)
    else:
        logger.warning("invalid_job_transition", extra={
            "job_id": str(job_id),
            "from": current_status,
            "to": next_status
        })


# ── Storage Helper ───────────────────────────────────────────

def get_storage_client():
    return StorageClient(
        endpoint_url=settings.S3_ENDPOINT_URL,
        access_key=settings.S3_ACCESS_KEY,
        secret_key=settings.S3_SECRET_KEY,
        use_ssl=settings.S3_USE_SSL,
        region=settings.S3_REGION,
    )

def download_from_s3(bucket: str, key: str) -> bytes:
    storage = get_storage_client()
    return asyncio.run(storage.download_file_raw(bucket, key))

def upload_to_s3(image_bytes: bytes, bucket: str, key: str, content_type: str = "image/jpeg") -> str:
    storage = get_storage_client()
    async def _upload():
        async with storage._client() as s3:
            await s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=image_bytes,
                ContentType=content_type,
            )
        return f"s3://{bucket}/{key}"
    return asyncio.run(_upload())


# ── Task Implementation ───────────────────────────────────────

@celery.task(
    bind=True,
    name="inference_worker.tasks.run_inference",
    queue="ags.infer",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def run_inference(
    self: Task,
    scan_id: str,
    org_id: str,
    model_version_id: Optional[str] = None,
) -> dict[str, Any]:
    """Execute AI inference pipeline for card defect detection.
    
    1. Downloads aligned image from S3.
    2. Loads production YOLO model from registry.
    3. Runs inference and generates defect overlays.
    4. Updates hybrid grading results and persists detections.
    5. Dispatches report generation task.
    """
    
    if not settings.AI_INFERENCE_ENABLED:
        logger.warning("inference_disabled_skipping", extra={"scan_id": scan_id})
        return {"status": "skipped", "reason": "AI_INFERENCE_ENABLED=false"}

    scan_uuid = uuid.UUID(scan_id)
    org_uuid = uuid.UUID(org_id)
    job_id = uuid.uuid4()
    
    # 1. Initialize InferenceJob
    with sync_tenant_session(_session_factory, org_id) as session:
        job = InferenceJob(
            id=job_id,
            scan_id=scan_uuid,
            org_id=org_uuid,
            status=JobStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
            celery_task_id=self.request.id,
        )
        session.add(job)
        
        prod_model = session.execute(
            select(ModelRegistry).where(ModelRegistry.is_production)
        ).scalars().first()
        if prod_model:
            job.model_version_id = prod_model.id

    _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": "start"})

    try:
        # 2. Identify model to load
        weights_path = None
        model_source = "none"
        model_ver = "unknown"
        
        with sync_tenant_session(_session_factory, org_id) as session:
            model = None
            if model_version_id:
                model = session.get(ModelRegistry, uuid.UUID(model_version_id))
            else:
                model = session.execute(
                    select(ModelRegistry).where(ModelRegistry.is_production)
                ).scalars().first()
                
            if model and model.weights_s3_uri:
                model_ver = f"{model.name}:{model.version}"
                if model.weights_s3_uri.startswith("s3://"):
                    local_cache_dir = "/tmp/ags_models"
                    os.makedirs(local_cache_dir, exist_ok=True)
                    local_path = os.path.join(local_cache_dir, f"{model.id}.pt")
                    
                    if not os.path.exists(local_path):
                        _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": f"downloading_model_{model.version}"})
                        path = model.weights_s3_uri[5:]
                        bucket, key = path.split("/", 1)
                        weights_bytes = download_from_s3(bucket, key)
                        with open(local_path, "wb") as f:
                            f.write(weights_bytes)
                    weights_path = local_path
                    model_source = "registry_s3"
                else:
                    weights_path = model.weights_s3_uri
                    model_source = "registry_local"

        if not weights_path:
            weights_path = settings.MODEL_WEIGHTS_PATH
            model_source = "local_mount"
            model_ver = "custom_local"

        if not weights_path or not os.path.exists(weights_path):
            raise FileNotFoundError(f"Custom AGS best.pt model not found at {weights_path}")

        # 3. Load model
        if not _loader.is_loaded or getattr(_loader, "_weights_path", None) != weights_path:
            _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": "loading_model"})
            _loader.load(weights_path)

        # 4. Fetch scan details
        with sync_tenant_session(_session_factory, org_id) as session:
            scan = session.execute(
                select(Scan).where(Scan.id == scan_uuid)
            ).scalar_one_or_none()
            if not scan or not scan.aligned_s3_uri:
                raise ValueError(f"Scan {scan_id} not found or has no aligned image")
            aligned_uri = scan.aligned_s3_uri

        # 4. Download image
        _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": "downloading_image"})
        path = aligned_uri[5:]
        bucket, key = path.split("/", 1)
        image_bytes = download_from_s3(bucket, key)

        # 5. Run inference
        _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": "running_yolo"})
        result = _predictor.predict(image_bytes, scan_id)

        # 6. Generate overlays
        _publish_event(scan_id, org_uuid, "ai_inference_stage", {"status": ScanStatus.INFERENCING, "stage": "generating_overlays"})
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        overlay_img = img.copy()
        for det in result.detections:
            x, y, w, h = det.bbox.x, det.bbox.y, det.bbox.width, det.bbox.height
            cv2.rectangle(overlay_img, (x, y), (x + w, y + h), (0, 255, 0), 2)
        
        _, buf = cv2.imencode(".jpg", overlay_img)
        overlay_key = f"overlays/{scan_id}/detection_overlay.jpg"
        overlay_uri = upload_to_s3(bytes(buf), settings.INFERENCE_OUTPUT_BUCKET, overlay_key)

        # 7. Persist and Update
        with sync_tenant_session(_session_factory, org_id) as session:
            stmt = select(GradingResult).where(GradingResult.scan_id == scan_uuid)
            existing_grade = session.execute(stmt).scalars().first()
            if existing_grade:
                hybrid_output = run_hybrid_grading(
                    centering_score=float(existing_grade.centering_score),
                    edge_score=float(existing_grade.edge_score),
                    corner_score=float(existing_grade.corner_score),
                    surface_score=float(existing_grade.surface_score),
                    ai_detections=result.detections,
                    profile_name=existing_grade.grading_profile or "balanced"
                )
                existing_grade.final_grade = Decimal(str(hybrid_output.final_grade))
                existing_grade.is_ai_graded = True
                existing_grade.updated_at = datetime.now(timezone.utc)
            
            session.execute(delete(AiDetection).where(AiDetection.scan_id == scan_uuid))
            for det in result.detections:
                session.add(AiDetection(
                    id=uuid.uuid4(), scan_id=scan_uuid, org_id=org_uuid,
                    inference_job_id=job_id, class_name=det.class_name,
                    confidence=det.confidence, bbox_x=det.bbox.x, bbox_y=det.bbox.y,
                    bbox_w=det.bbox.width, bbox_h=det.bbox.height, model_version=model_ver
                ))

            _update_job(session, job_id, JobStatus.COMPLETED, result_json=result.model_dump(), completed_at=datetime.now(timezone.utc))
            _update_scan_status(session, scan_uuid, ScanStatus.AI_COMPLETED)
            
            # Audit Log
            session.add(AuditLog(
                id=uuid.uuid4(), org_id=org_uuid, action="ai_inference_completed",
                entity_type="scan", entity_id=scan_uuid,
                after_json={"detection_count": len(result.detections), "model_version": model_ver}
            ))

        _publish_event(scan_id, org_uuid, "ai_inference_completed", {"status": ScanStatus.AI_COMPLETED, "detections": len(result.detections)})
        
        self.app.send_task("report_worker.tasks.generate_report", args=[scan_id, org_id], queue="ags.report")

        return {"status": JobStatus.COMPLETED, "scan_id": scan_id, "detections": len(result.detections)}

    except Exception as exc:
        logger.error("inference_failed", extra={"scan_id": scan_id, "error": str(exc)})
        with sync_tenant_session(_session_factory, org_id) as session:
            _update_job(session, job_id, JobStatus.FAILED, error_message=str(exc), completed_at=datetime.now(timezone.utc))
            _update_scan_status(session, scan_uuid, ScanStatus.AI_FAILED)
        
        _publish_event(scan_id, org_uuid, "ai_inference_failed", {"status": ScanStatus.AI_FAILED, "error": str(exc)})
        
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc)
        return {"status": JobStatus.FAILED, "error": str(exc)}
