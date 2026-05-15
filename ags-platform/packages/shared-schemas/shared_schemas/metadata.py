from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import Field
from shared_schemas.common import AGSBaseModel


class CardIdentityOut(AGSBaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    dealer_id: Optional[uuid.UUID] = None
    client_id: Optional[uuid.UUID] = None
    source: str
    external_id: Optional[str] = None
    player_name: Optional[str] = None
    year: Optional[int] = None
    set_name: Optional[str] = None
    card_number: Optional[str] = None
    variation: Optional[str] = None
    sport: Optional[str] = None
    manufacturer: Optional[str] = None
    language: Optional[str] = None
    raw_metadata_json: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime


class MetadataImportJobOut(AGSBaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    source: str
    filename: Optional[str] = None
    s3_uri: str
    status: str
    total_rows: int
    imported_rows: int
    failed_rows: int
    mapping_json: Optional[dict[str, str]] = None
    error_report_s3_uri: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class ImportInitiateRequest(AGSBaseModel):
    source: str = Field(..., description="kronozio_csv, cdp_csv, or generic_csv")
    filename: str
    content_type: str = "text/csv"


class ImportInitiateResponse(AGSBaseModel):
    job_id: uuid.UUID
    upload_url: str


class FieldMappingRequest(AGSBaseModel):
    mapping: dict[str, str]


class ImportRunRequest(AGSBaseModel):
    overwrite: bool = False
