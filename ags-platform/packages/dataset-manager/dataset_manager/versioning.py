"""Dataset version tracking using DVC-style content hashing.

Provides deterministic version strings based on dataset content,
enabling reproducible training runs and dataset lineage.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class DatasetVersion:
    """Represents a versioned dataset snapshot.

    version_hash: SHA-256 of the content manifest (sorted sample list).
    version_tag:  Human-readable version string, e.g. 'v1.0.0'.
    created_at:   Timestamp of version creation.
    metadata:     Arbitrary version metadata (split ratios, preprocessing_ver, etc.)
    """

    version_tag: str
    version_hash: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_tag": self.version_tag,
            "version_hash": self.version_hash,
            "created_at": self.created_at.isoformat(),
            "metadata": self.metadata,
        }


def compute_dataset_hash(sample_uris: list[str]) -> str:
    """Compute a deterministic content hash for a list of sample S3 URIs.

    URIs are sorted before hashing to ensure order-independence.

    Args:
        sample_uris: List of S3 URIs for dataset samples.

    Returns:
        SHA-256 hex digest (64 characters).
    """
    sorted_uris = sorted(sample_uris)
    content = json.dumps(sorted_uris, separators=(",", ":"))
    return hashlib.sha256(content.encode()).hexdigest()


def compute_image_hash(image_bytes: bytes) -> str:
    """Compute SHA-256 hash of raw image bytes for duplicate detection.

    Args:
        image_bytes: Raw image bytes.

    Returns:
        SHA-256 hex digest (64 characters).
    """
    return hashlib.sha256(image_bytes).hexdigest()


def make_version_tag(major: int = 1, minor: int = 0, patch: int = 0) -> str:
    """Build a semantic version tag string.

    Args:
        major: Major version number.
        minor: Minor version number.
        patch: Patch version number.

    Returns:
        Version string in format 'v{major}.{minor}.{patch}'.
    """
    return f"v{major}.{minor}.{patch}"
