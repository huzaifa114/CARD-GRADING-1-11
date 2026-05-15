"""Pydantic schemas for AI inference results.

Defines the data contracts for:
  - Bounding boxes (pixel + normalized)
  - Defect class detections
  - Complete prediction results

These schemas are used for:
  1. Type-safe return values from future Predictors
  2. Serialization to result_json in inference_jobs table
  3. API response schemas when AI endpoints are enabled

Phase 5: Schema definition only. No inference produces these yet.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DefectType(str, Enum):
    """AGS defect type categories for AI detection classification."""

    EDGE = "edge"
    CORNER = "corner"
    SURFACE = "surface"
    CENTER = "center"
    UNKNOWN = "unknown"


class BoundingBox(BaseModel):
    """Bounding box in absolute pixel coordinates.

    Attributes:
        x:      Left edge pixel coordinate.
        y:      Top edge pixel coordinate.
        width:  Bounding box width in pixels.
        height: Bounding box height in pixels.
    """

    x: int = Field(..., ge=0, description="Left edge pixel coordinate")
    y: int = Field(..., ge=0, description="Top edge pixel coordinate")
    width: int = Field(..., gt=0, description="Bounding box width in pixels")
    height: int = Field(..., gt=0, description="Bounding box height in pixels")

    @property
    def area(self) -> int:
        """Pixel area of the bounding box."""
        return self.width * self.height

    @property
    def x_center(self) -> float:
        """Horizontal center pixel coordinate."""
        return self.x + self.width / 2

    @property
    def y_center(self) -> float:
        """Vertical center pixel coordinate."""
        return self.y + self.height / 2


class DetectionClass(BaseModel):
    """Single object detection result.

    Attributes:
        class_name:   Detected defect class name.
        defect_type:  Defect type category for heatmap routing.
        confidence:   Detection confidence score [0.0, 1.0].
        bbox:         Bounding box in absolute pixel coordinates.
        segmentation_mask_s3_uri: Optional S3 URI for segmentation mask.
    """

    class_name: str
    defect_type: DefectType = DefectType.UNKNOWN
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: BoundingBox
    segmentation_mask_s3_uri: Optional[str] = None


class PredictionResult(BaseModel):
    """Complete AI inference result for a single image.

    Attributes:
        scan_id:      UUID string of the source scan.
        model_version: Model version that produced this result.
        detections:   List of all detected objects.
        inference_time_ms: Inference latency in milliseconds.
        is_ai_graded: ALWAYS False — AI grading not enabled in Phase 5.
    """

    scan_id: str
    model_version: str
    detections: list[DetectionClass] = Field(default_factory=list)
    inference_time_ms: Optional[float] = None
    # Hard constraint: NEVER set to True in Phase 5
    is_ai_graded: bool = Field(
        default=False,
        description="MUST remain False until AI grading is explicitly activated",
    )

    @property
    def detection_count(self) -> int:
        """Total number of detections."""
        return len(self.detections)

    @property
    def high_confidence_detections(self) -> list[DetectionClass]:
        """Filter to detections above 0.5 confidence threshold."""
        return [d for d in self.detections if d.confidence >= 0.5]
