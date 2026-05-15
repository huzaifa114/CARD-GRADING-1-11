from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import Field

from shared_schemas.common import AGSBaseModel
from shared_schemas.enums import ScanSource, ScanStatus


class ScanAssets(AGSBaseModel):
    raw_url: Optional[str] = None
    aligned_url: Optional[str] = None
    preview_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    heatmap_url: Optional[str] = None


class GradeOut(AGSBaseModel):
    final_grade: Decimal
    centering_score: Decimal
    edge_score: Decimal
    corner_score: Decimal
    surface_score: Decimal
    confidence: Decimal
    is_ai_graded: bool
    grading_profile: Optional[str] = None
    weights_json: Optional[dict[str, float]] = None
    metrics_json: Optional[dict[str, Any]] = None




class ScanOut(AGSBaseModel):
    id: UUID
    org_id: UUID
    status: ScanStatus
    source: Optional[ScanSource] = None
    checksum: str
    grade: Optional[GradeOut] = None
    assets: Optional[ScanAssets] = None
    preprocessing_ver: Optional[str] = None
    ai_model_ver: Optional[str] = None
    created_at: datetime
    processed_at: Optional[datetime] = None


class ScanListItem(AGSBaseModel):
    id: UUID
    status: ScanStatus
    source: Optional[ScanSource] = None
    final_grade: Optional[Decimal] = None
    confidence: Optional[Decimal] = None
    created_at: datetime


class UploadInitiateRequest(AGSBaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str
    file_size: int = Field(gt=0, le=200 * 1024 * 1024)  # 200 MB max


class UploadPartResponse(AGSBaseModel):
    url: str
    part_number: int


class UploadInitiateResponse(AGSBaseModel):
    upload_id: str
    object_key: str
    # Parts provided for convenience if the client wants to start uploading immediately
    parts: list[UploadPartResponse] = Field(default_factory=list)


class UploadPartRequest(AGSBaseModel):
    upload_id: str
    object_key: str
    part_number: int = Field(ge=1, le=10000)


class UploadPart(AGSBaseModel):
    part_number: int
    etag: str


class UploadCompleteRequest(AGSBaseModel):
    upload_id: str
    object_key: str
    parts: list[UploadPart]
    expected_checksum: str = Field(min_length=32, max_length=64)


class ReviewRequest(AGSBaseModel):
    override_grade: Decimal = Field(ge=1, le=10)
    notes: Optional[str] = Field(default=None, max_length=2000)
    flag_retrain: bool = False


class DetectionOut(AGSBaseModel):
    id: UUID
    class_name: str
    defect_type: str
    confidence: Decimal
    bbox_x: Optional[int] = None
    bbox_y: Optional[int] = None
    bbox_w: Optional[int] = None
    bbox_h: Optional[int] = None
    segmentation_mask_url: Optional[str] = None
    model_version: Optional[str] = None


class HeatmapOut(AGSBaseModel):
    id: UUID
    heatmap_type: str
    url: Optional[str] = None
    defect_count: Optional[int] = None
    model_version: Optional[str] = None


