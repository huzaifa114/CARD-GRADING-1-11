"""Metadata consistency validators for dataset samples.

Checks:
  - Required fields present (scan_id, org_id, raw_s3_uri, aligned_s3_uri)
  - S3 URI format plausibility (starts with s3:// or bucket/key)
  - Version string format (non-empty string)
  - Grading version consistency within a dataset batch
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class MetadataQAResult:
    """Result of metadata consistency validation.

    Attributes:
        is_valid:          True if all required fields are present and valid.
        missing_fields:    List of required fields that are absent or empty.
        invalid_uris:      List of URI fields with invalid format.
        warnings:          Non-fatal issues (e.g., missing optional fields).
        errors:            Fatal validation errors.
    """

    is_valid: bool
    missing_fields: list[str] = field(default_factory=list)
    invalid_uris: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


_REQUIRED_FIELDS = ["scan_id", "org_id", "raw_s3_uri", "aligned_s3_uri",
                    "grading_ver", "preprocessing_ver", "duplicate_hash"]

_URI_FIELDS = ["raw_s3_uri", "aligned_s3_uri", "annotation_s3_uri"]


def _is_valid_s3_uri(uri: Optional[str]) -> bool:
    """Check if a string looks like a valid S3 URI or bucket/key path."""
    if not uri:
        return False
    return uri.startswith("s3://") or (
        "/" in uri and not uri.startswith("http")
    )


def validate_sample_metadata(sample: dict[str, Any]) -> MetadataQAResult:
    """Validate metadata dict for a dataset sample.

    Args:
        sample: Dictionary representation of a DatasetSample / LineageRecord.

    Returns:
        MetadataQAResult with validation outcome.
    """
    missing: list[str] = []
    invalid_uris: list[str] = []
    warnings: list[str] = []
    errors: list[str] = []

    # ── Required field check ──────────────────────────────────────────────────
    for field_name in _REQUIRED_FIELDS:
        val = sample.get(field_name)
        if not val:
            missing.append(field_name)
            errors.append(f"Required field '{field_name}' is missing or empty.")

    # ── URI format check ──────────────────────────────────────────────────────
    for uri_field in _URI_FIELDS:
        val = sample.get(uri_field)
        if val is not None and not _is_valid_s3_uri(str(val)):
            invalid_uris.append(uri_field)
            errors.append(f"Field '{uri_field}' has invalid URI format: '{val}'")

    # ── Version string check ──────────────────────────────────────────────────
    for ver_field in ["grading_ver", "preprocessing_ver"]:
        val = sample.get(ver_field)
        if val and not isinstance(val, str):
            warnings.append(f"Field '{ver_field}' should be a string, got {type(val).__name__}.")

    # ── Optional field warnings ───────────────────────────────────────────────
    if not sample.get("annotation_s3_uri"):
        warnings.append("annotation_s3_uri is not set — sample not yet annotated.")

    if not sample.get("split"):
        warnings.append("split is not set — sample not yet assigned to train/val/test.")

    is_valid = len(errors) == 0
    return MetadataQAResult(
        is_valid=is_valid,
        missing_fields=missing,
        invalid_uris=invalid_uris,
        warnings=warnings,
        errors=errors,
    )


def validate_batch_consistency(samples: list[dict[str, Any]]) -> list[str]:
    """Check consistency across a batch of dataset samples.

    Detects:
      - Duplicate hashes (exact duplicate images)
      - Mixed grading versions within a batch

    Args:
        samples: List of sample metadata dicts.

    Returns:
        List of issue descriptions (empty if no issues).
    """
    issues: list[str] = []

    # Duplicate hash check
    hashes = [s.get("duplicate_hash") for s in samples if s.get("duplicate_hash")]
    seen: set[str] = set()
    for h in hashes:
        if h in seen:
            issues.append(f"Duplicate image hash detected: {h}")
        seen.add(str(h))

    # Grading version consistency
    versions = {s.get("grading_ver") for s in samples if s.get("grading_ver")}
    if len(versions) > 1:
        issues.append(
            f"Batch contains mixed grading versions: {versions}. "
            "This may introduce label noise in training data."
        )

    return issues
