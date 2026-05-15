import json
import uuid
from typing import Any

from app.api.v1.dependencies import (
    CommonQueryParams,
    CurrentUser,
    get_authenticated_identity,
    get_queue,
    get_redis,
    get_scoped_db,
    get_settings,
    get_storage,
    require_roles,
)
from app.api.v1.mappers import map_scan_to_out
from app.core.exceptions import NotFoundException
from app.domain.scan.service import ScanService
from app.domain.webhook.service import WebhookService
from db_core.repositories.scan import ScanRepository
from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from shared_schemas.enums import UserRole
from shared_schemas.scan import (
    DetectionOut,
    GradeOut,
    HeatmapOut,
    ReviewRequest,
    ScanListItem,
    ScanOut,
)
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client.client import StorageClient, StorageZone

router = APIRouter(prefix="/scans", tags=["Scans"])

# Roles that are allowed to submit expert reviews
_REVIEW_ROLES = (
    UserRole.GRADER,
    UserRole.REVIEWER,
    UserRole.ORG_ADMIN,
    UserRole.SUPER_ADMIN,
)


def _make_service(
    db: AsyncSession,
    storage: StorageClient,
    queue: Any,
    user: CurrentUser,
    redis: Any = None,
    settings: Any = None,
) -> ScanService:
    """Build ScanService with a hierarchically-scoped repository and optional webhook support."""
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    webhook = None
    if settings and settings.NESTJS_CALLBACK_URL:
        webhook = WebhookService(
            callback_url=settings.NESTJS_CALLBACK_URL,
            secret=settings.INTERNAL_SERVICE_SECRET,
        )
    return ScanService(repo, storage, queue, redis=redis, webhook=webhook)


# ── List scans ────────────────────────────────────────────────────────────────


@router.get("/", response_model=list[ScanListItem])
async def list_scans(
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    params: CommonQueryParams = Depends(),
) -> list[ScanListItem]:
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    scans, total = await repo.list_paginated(
        limit=params.limit, offset=params.offset, sort_by=params.sort_by, order=params.order
    )
    return [
        ScanListItem(
            id=s.id,
            status=s.status,
            source=s.source,
            final_grade=s.grade.final_grade if s.grade else None,
            confidence=s.grade.confidence if s.grade else None,
            created_at=s.created_at,
        )
        for s in scans
    ]


# ── Scan detail ───────────────────────────────────────────────────────────────


@router.get("/{scan_id}", response_model=ScanOut)
async def get_scan(
    scan_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
) -> ScanOut:
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    scan = await repo.get_with_details(scan_id)
    if not scan:
        raise NotFoundException("Scan not found")
    return await map_scan_to_out(scan, storage)


# ── SSE lifecycle events ──────────────────────────────────────────────────────


@router.get("/{scan_id}/events")
async def scan_events(
    scan_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    redis: Any = Depends(get_redis),
) -> StreamingResponse:
    """
    Durable Server-Sent Events stream for a scan's lifecycle.
    1. Immediately yields the current DB status.
    2. Subscribes to Redis Pub/Sub for real-time updates.
    3. Sends keepalive pings every 15 s to prevent proxy timeouts.
    """
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    scan = await repo.get_by_id(scan_id)
    if not scan:
        raise NotFoundException("Scan not found")

    async def event_generator() -> Any:
        # 1. Current state from DB
        yield f"data: {json.dumps({'status': scan.status})}\n\n"

        if scan.status in ("completed", "failed"):
            return  # terminal — no need to subscribe

        # 2. Real-time updates via Redis Pub/Sub
        pubsub = redis.pubsub()
        channel = f"scan:{scan_id}:updates"
        await pubsub.subscribe(channel)
        try:
            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
                if msg:
                    yield f"data: {msg['data']}\n\n"
                    try:
                        data = json.loads(msg["data"])
                        if data.get("status") in ("completed", "failed"):
                            break
                    except (json.JSONDecodeError, TypeError):
                        continue
                else:
                    yield ": ping\n\n"  # keepalive
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ── Expert review ─────────────────────────────────────────────────────────────


@router.post("/{scan_id}/review")
async def review_scan(
    scan_id: uuid.UUID,
    req: ReviewRequest,
    # Only GRADER / REVIEWER / ORG_ADMIN / SUPER_ADMIN may submit reviews
    user: CurrentUser = Depends(require_roles(*_REVIEW_ROLES)),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
) -> dict[str, str]:
    service = _make_service(db, storage, queue, user, redis=redis, settings=settings)
    await service.submit_review(
        scan_id=scan_id,
        reviewer_id=user.id,
        override_grade=float(req.override_grade),
        notes=req.notes,
    )
    return {"status": "reviewed"}


# ── AI Inference Endpoints ────────────────────────────────────


@router.post("/{scan_id}/infer", status_code=status.HTTP_202_ACCEPTED)
async def trigger_inference(
    scan_id: uuid.UUID,
    model_version_id: str = None,
    user: CurrentUser = Depends(
        require_roles(UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN, UserRole.GRADER)
    ),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
) -> dict[str, str]:
    """Manually dispatch AI inference for a scan."""
    service = _make_service(db, storage, queue, user, redis=redis, settings=settings)
    return await service.trigger_inference(scan_id, model_version_id)


@router.get("/{scan_id}/detections", response_model=list[DetectionOut])
async def get_detections(
    scan_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
) -> list[DetectionOut]:
    """Fetch AI detections for a scan."""
    service = _make_service(db, storage, queue, user, redis=redis, settings=settings)
    detections = await service.get_ai_detections(scan_id)
    return [
        DetectionOut(
            id=d.id,
            class_name=d.class_name,
            defect_type=d.defect_type or "unknown",
            confidence=d.confidence,
            bbox_x=d.bbox_x,
            bbox_y=d.bbox_y,
            bbox_w=d.bbox_w,
            bbox_h=d.bbox_h,
            segmentation_mask_url=await storage.get_presigned_url(
                StorageZone.DATASETS, StorageClient.parse_s3_uri(d.segmentation_mask_s3_uri)[1]
            )
            if d.segmentation_mask_s3_uri
            else None,
            model_version=d.model_version,
        )
        for d in detections
    ]


@router.get("/{scan_id}/overlays", response_model=list[HeatmapOut])
async def get_overlays(
    scan_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
    settings: Any = Depends(get_settings),
) -> list[HeatmapOut]:
    """Fetch AI overlays and heatmaps."""
    service = _make_service(db, storage, queue, user, redis=redis, settings=settings)
    heatmaps = await service.get_heatmaps(scan_id)

    results = []
    for h in heatmaps:
        url = None
        if h.s3_uri:
            bucket, key = StorageClient.parse_s3_uri(h.s3_uri)
            # Use raw helper for flexibility
            url = await storage.get_presigned_url_raw(bucket, key)

        results.append(
            HeatmapOut(
                id=h.id,
                heatmap_type=h.heatmap_type,
                url=url,
                defect_count=h.defect_count,
                model_version=h.model_version,
            )
        )
    return results


@router.get("/{scan_id}/grading", response_model=GradeOut)
async def get_grading_breakdown(
    scan_id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
) -> GradeOut:
    """Return detailed grading breakdown (Rule + AI)."""
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    scan = await repo.get_with_details(scan_id)
    if not scan or not scan.grade:
        raise NotFoundException("Grading result not found")

    return GradeOut(
        final_grade=scan.grade.final_grade,
        centering_score=scan.grade.centering_score,
        edge_score=scan.grade.edge_score,
        corner_score=scan.grade.corner_score,
        surface_score=scan.grade.surface_score,
        confidence=scan.grade.confidence,
        is_ai_graded=scan.grade.is_ai_graded,
        grading_profile=scan.grade.grading_profile,
        weights_json=scan.grade.weights_json,
        metrics_json=scan.grade.metrics_json,
    )
