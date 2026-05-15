"""Dataset lineage tracking: raw → aligned → grading → annotation chain.

Every successful rule-based scan creates a LineageRecord that captures
the complete provenance chain. This data is written passively to the
dataset_samples table and enables future ML training dataset construction
without manual curation.

No AI grading is triggered. Lineage is purely observational.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


@dataclass
class LineageRecord:
    """Complete provenance chain for a single scan.

    Attributes:
        scan_id:           Source scan UUID.
        org_id:            Organization UUID (tenant isolation).
        raw_s3_uri:        S3 URI of the original uploaded scan.
        aligned_s3_uri:    S3 URI of the aligned image (post-pipeline).
        grading_ver:       Rule-based grading version string.
        preprocessing_ver: Preprocessing pipeline version string.
        duplicate_hash:    SHA-256 of raw image bytes (for dedup).
        annotation_s3_uri: S3 URI of annotation file (set when annotated).
        split:             Dataset split assignment (train/val/test).
        qa_status:         Quality assurance status.
        metadata:          Additional context (final_grade, scores, etc.)
        created_at:        Record creation timestamp.
    """

    scan_id: uuid.UUID
    org_id: uuid.UUID
    raw_s3_uri: str
    aligned_s3_uri: str
    grading_ver: str
    preprocessing_ver: str
    duplicate_hash: str
    annotation_s3_uri: Optional[str] = None
    split: Optional[str] = None
    qa_status: str = "pending"
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize to dict for JSONB metadata_json storage."""
        return {
            "scan_id": str(self.scan_id),
            "org_id": str(self.org_id),
            "raw_s3_uri": self.raw_s3_uri,
            "aligned_s3_uri": self.aligned_s3_uri,
            "grading_ver": self.grading_ver,
            "preprocessing_ver": self.preprocessing_ver,
            "duplicate_hash": self.duplicate_hash,
            "annotation_s3_uri": self.annotation_s3_uri,
            "split": self.split,
            "qa_status": self.qa_status,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
        }


def build_lineage_record(
    scan_id: uuid.UUID,
    org_id: uuid.UUID,
    raw_s3_uri: str,
    aligned_s3_uri: str,
    grading_ver: str,
    preprocessing_ver: str,
    image_bytes: bytes,
    extra_metadata: Optional[dict[str, Any]] = None,
) -> LineageRecord:
    """Build a LineageRecord from scan pipeline outputs.

    Args:
        scan_id:          UUID of the processed scan.
        org_id:           UUID of the owning organization.
        raw_s3_uri:       S3 URI of the raw scan image.
        aligned_s3_uri:   S3 URI of the aligned scan image.
        grading_ver:      Grading pipeline version.
        preprocessing_ver: Preprocessing pipeline version.
        image_bytes:      Raw bytes of the original image (for hashing).
        extra_metadata:   Additional metadata to store (scores, grade, etc.)

    Returns:
        LineageRecord ready to be written to dataset_samples.
    """
    from dataset_manager.versioning import compute_image_hash

    dup_hash = compute_image_hash(image_bytes)

    return LineageRecord(
        scan_id=scan_id,
        org_id=org_id,
        raw_s3_uri=raw_s3_uri,
        aligned_s3_uri=aligned_s3_uri,
        grading_ver=grading_ver,
        preprocessing_ver=preprocessing_ver,
        duplicate_hash=dup_hash,
        metadata=extra_metadata or {},
    )
