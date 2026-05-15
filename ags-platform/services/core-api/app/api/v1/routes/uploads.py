from __future__ import annotations

from typing import Any

from app.api.v1.dependencies import (
    CurrentUser,
    get_authenticated_identity,
    get_queue,
    get_redis,
    get_scoped_db,
    get_storage,
)
from app.api.v1.mappers import map_scan_to_out
from app.domain.scan.service import ScanService
from db_core.repositories.scan import ScanRepository
from fastapi import APIRouter, Depends, File, UploadFile
from shared_schemas.scan import (
    ScanOut,
    UploadCompleteRequest,
    UploadInitiateRequest,
    UploadInitiateResponse,
    UploadPartRequest,
    UploadPartResponse,
)
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client.client import StorageClient

router = APIRouter(prefix="/uploads", tags=["Uploads"])


def _make_service(
    db: AsyncSession,
    storage: StorageClient,
    queue: Any,
    user: CurrentUser,
    redis: Any = None,
) -> ScanService:
    repo = ScanRepository(db, user.org_id, dealer_id=user.dealer_id, client_id=user.client_id)
    return ScanService(repo, storage, queue, redis=redis)


@router.post("/initiate", response_model=UploadInitiateResponse)
async def initiate_upload(
    req: UploadInitiateRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
) -> UploadInitiateResponse:
    service = _make_service(db, storage, queue, user, redis=redis)
    upload_id, object_key, part1_url = await service.initiate_upload(req.filename, req.content_type)
    return UploadInitiateResponse(
        upload_id=upload_id,
        object_key=object_key,
        parts=[UploadPartResponse(url=part1_url, part_number=1)],
    )


@router.post("/part-url", response_model=UploadPartResponse)
async def get_part_url(
    req: UploadPartRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
) -> UploadPartResponse:
    service = _make_service(db, storage, queue, user, redis=redis)
    url = await service.get_part_url(req.object_key, req.upload_id, req.part_number)
    return UploadPartResponse(url=url, part_number=req.part_number)


@router.post("/complete", response_model=ScanOut)
async def complete_upload(
    req: UploadCompleteRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
) -> ScanOut:
    service = _make_service(db, storage, queue, user, redis=redis)
    parts = [{"PartNumber": p.part_number, "ETag": p.etag} for p in req.parts]
    scan = await service.complete_upload(
        req.upload_id, req.object_key, parts, req.expected_checksum
    )
    return await map_scan_to_out(scan, storage)


@router.post("/demo-upload", response_model=ScanOut)
async def demo_upload(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    queue: Any = Depends(get_queue),
    redis: Any = Depends(get_redis),
) -> ScanOut:
    """Demo Helper: Select a file and upload it directly in one step."""
    service = _make_service(db, storage, queue, user, redis=redis)
    file_bytes = await file.read()
    scan = await service.direct_upload(file.filename, file.content_type, file_bytes)
    return await map_scan_to_out(scan, storage)
