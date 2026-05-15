from __future__ import annotations

import json
import uuid
from typing import Any

from app.api.v1.dependencies import (
    CommonQueryParams,
    CurrentUser,
    get_authenticated_identity,
    get_redis,
    get_scoped_db,
    get_storage,
)
from app.core.exceptions import NotFoundException
from app.domain.metadata.service import MetadataImportService
from db_core.models.scan import CardIdentity, MetadataImportJob
from fastapi import APIRouter, BackgroundTasks, Depends
from shared_schemas.common import PaginatedResponse
from shared_schemas.metadata import (
    CardIdentityOut,
    FieldMappingRequest,
    ImportInitiateRequest,
    ImportInitiateResponse,
    ImportRunRequest,
    MetadataImportJobOut,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client.client import StorageClient, StorageZone

router = APIRouter(tags=["Metadata Imports"])


@router.post("/metadata-imports/initiate", response_model=ImportInitiateResponse)
async def initiate_import(
    req: ImportInitiateRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
) -> ImportInitiateResponse:
    """
    Initializes a metadata import job and returns a presigned URL to upload the CSV.
    """
    job_id = uuid.uuid4()
    object_key = f"imports/{user.org_id}/{job_id}/{req.filename}"

    upload_url = await storage.get_presigned_url(StorageZone.IMPORTS, object_key, expiry=3600)

    job = MetadataImportJob(
        id=job_id,
        org_id=user.org_id,
        dealer_id=user.dealer_id,
        client_id=user.client_id,
        source=req.source,
        filename=req.filename,
        s3_uri=f"s3://{StorageZone.IMPORTS.value}/{object_key}",
        status="uploaded",
        created_by=user.id,
    )
    db.add(job)
    await db.flush()

    return ImportInitiateResponse(job_id=job_id, upload_url=upload_url)


@router.post("/metadata-imports/{id}/map-fields")
async def map_fields(
    id: uuid.UUID,
    req: FieldMappingRequest,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Sets the field mapping for a generic CSV import.
    """
    job = await db.get(MetadataImportJob, id)
    if not job:
        raise NotFoundException("Import job not found")

    job.mapping_json = req.mapping
    job.status = "validating"
    await db.flush()
    return {"status": "ok"}


@router.post("/metadata-imports/{id}/run")
async def run_import_endpoint(
    id: uuid.UUID,
    req: ImportRunRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
    redis: Any = Depends(get_redis),
):
    """
    Starts the import process in the background.
    """
    job = await db.get(MetadataImportJob, id)
    if not job:
        raise NotFoundException("Import job not found")

    service = MetadataImportService(db, storage, redis=redis)
    await service.run_import(id, overwrite=req.overwrite)

    return {"status": "started"}


@router.get("/metadata-imports/{id}", response_model=MetadataImportJobOut)
async def get_import_job(
    id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Returns the current status of an import job.
    """
    job = await db.get(MetadataImportJob, id)
    if not job:
        raise NotFoundException("Import job not found")
    return job


@router.get("/metadata-imports/{id}/errors")
async def get_import_errors(
    id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
    storage: StorageClient = Depends(get_storage),
):
    """
    Downloads the error report for an import job if available.
    """
    job = await db.get(MetadataImportJob, id)
    if not job:
        raise NotFoundException("Import job not found")

    if not job.error_report_s3_uri:
        return []

    bucket, key = storage.parse_s3_uri(job.error_report_s3_uri)
    content = await storage.download_file_raw(bucket, key)
    return json.loads(content)


@router.get("/card-identities", response_model=PaginatedResponse[CardIdentityOut])
async def list_card_identities(
    params: CommonQueryParams = Depends(),
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Lists cataloged card identities with pagination.
    """
    stmt = (
        select(CardIdentity)
        .order_by(CardIdentity.created_at.desc())
        .limit(params.limit)
        .offset(params.offset)
    )
    count_stmt = select(func.count()).select_from(CardIdentity)

    result = await db.execute(stmt)
    count_result = await db.execute(count_stmt)

    items = result.scalars().all()
    total = count_result.scalar() or 0

    return PaginatedResponse.build(
        list(items), total, params.offset // params.limit + 1, params.limit
    )


@router.get("/card-identities/{id}", response_model=CardIdentityOut)
async def get_card_identity(
    id: uuid.UUID,
    user: CurrentUser = Depends(get_authenticated_identity),
    db: AsyncSession = Depends(get_scoped_db),
):
    """
    Returns details of a specific card identity.
    """
    card = await db.get(CardIdentity, id)
    if not card:
        raise NotFoundException("Card identity not found")
    return card
