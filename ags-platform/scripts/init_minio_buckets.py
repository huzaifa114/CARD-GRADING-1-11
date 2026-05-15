#!/usr/bin/env python3
"""AGS MinIO Bucket Initializer — Phase 5.

Creates all required S3 buckets in MinIO for the AGS platform.
Run this script once on fresh environments or during CI setup.

Usage:
    python scripts/init_minio_buckets.py

Environment variables (with defaults):
    S3_ENDPOINT_URL  — http://localhost:9000
    S3_ACCESS_KEY    — ags_minio_user
    S3_SECRET_KEY    — ags_minio_pass
"""
from __future__ import annotations

import os
import sys

import boto3
from botocore.exceptions import ClientError

# ── Bucket definitions ────────────────────────────────────────────────────────

BUCKETS: list[dict[str, str]] = [
    {
        "name": "ags-raw-scans",
        "description": "Original uploaded card scan images",
    },
    {
        "name": "ags-aligned-scans",
        "description": "Aligned scan outputs from scan-worker pipeline",
    },
    {
        "name": "ags-datasets",
        "description": "Training dataset artifacts — raw, aligned, crops, annotations, heatmaps",
    },
    {
        "name": "ags-models",
        "description": "Model weight archives — future YOLO/PyTorch models (Phase 6+)",
    },
    {
        "name": "ags-mlflow-artifacts",
        "description": "MLflow experiment artifacts — metrics, params, model artifacts",
    },
    {
        "name": "ags-preview-scans",
        "description": "Lower-res preview images for web gallery",
    },
    {
        "name": "ags-thumbnail-scans",
        "description": "Small thumbnail images for list views",
    },
    {
        "name": "ags-heatmaps",
        "description": "Defect heatmap overlays — edge, corner, surface (future viz)",
    },
    {
        "name": "ags-inference-outputs",
        "description": "Raw inference result blobs — detection overlays and masks",
    },
]


def get_s3_client() -> boto3.client:  # type: ignore[type-arg]
    """Create S3 client from environment variables."""
    endpoint = os.getenv("S3_ENDPOINT_URL", "http://localhost:9000")
    access_key = os.getenv("S3_ACCESS_KEY", "ags_minio_user")
    secret_key = os.getenv("S3_SECRET_KEY", "ags_minio_pass")
    use_ssl = os.getenv("S3_USE_SSL", "false").lower() == "true"

    return boto3.client(  # type: ignore[call-overload]
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        use_ssl=use_ssl,
        region_name="us-east-1",
    )


def create_bucket(client: boto3.client, bucket_name: str) -> bool:  # type: ignore[type-arg]
    """Create a bucket if it does not already exist.

    Args:
        client:      Boto3 S3 client.
        bucket_name: Name of the bucket to create.

    Returns:
        True if created, False if already existed.
    """
    try:
        client.create_bucket(Bucket=bucket_name)
        return True
    except ClientError as e:
        code = e.response["Error"]["Code"]
        if code in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
            return False
        raise


def main() -> int:
    """Initialize all AGS MinIO buckets. Returns exit code."""

    try:
        client = get_s3_client()
        # Verify connection
        client.list_buckets()
    except Exception:
        return 1

    created = 0
    existed = 0
    failed = 0

    for bucket in BUCKETS:
        name = bucket["name"]
        bucket["description"]
        try:
            was_created = create_bucket(client, name)
            if was_created:
                created += 1
            else:
                existed += 1
        except Exception:
            failed += 1


    if failed > 0:
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
