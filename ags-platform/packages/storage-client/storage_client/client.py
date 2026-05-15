from __future__ import annotations

import hashlib
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from enum import Enum
from typing import TYPE_CHECKING, Optional

import aioboto3
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from types_aiobotocore_s3 import S3Client


class StorageZone(str, Enum):
    RAW = "ags-raw-scans"
    VALIDATED = "ags-validated-scans"
    ALIGNED = "ags-aligned-scans"
    PREVIEW = "ags-preview-scans"
    THUMBNAILS = "ags-thumbnail-scans"
    DEFECTS = "ags-defect-crops"
    HEATMAPS = "ags-heatmaps"
    REPORTS = "ags-reports"
    OVERLAYS = "ags-report-overlays"
    LABELS = "ags-slab-labels"
    EXPORTS = "ags-exports"
    DATASETS = "ags-ml-datasets"
    MODELS = "ags-ml-models"
    QUARANTINE = "ags-quarantine"
    INFERENCE_OUTPUTS = "ags-inference-outputs"
    IMPORTS = "ags-imports"


class StorageClient:
    """Async MinIO/S3 client with zone-based access control."""

    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        region: str = "us-east-1",
        use_ssl: bool = False,
    ) -> None:
        self._session = aioboto3.Session(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
        )
        self._endpoint_url = endpoint_url
        self._use_ssl = use_ssl
        self._enable_sse = os.getenv("S3_ENABLE_SSE", "true").lower() == "true"

    def _get_sse_kwargs(self) -> dict[str, str]:
        """Return SSE kwargs if enabled in environment."""
        if self._enable_sse:
            return {"ServerSideEncryption": "AES256"}
        return {}

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[S3Client]:
        async with self._session.client(
            "s3",
            endpoint_url=self._endpoint_url,
            use_ssl=self._use_ssl,
        ) as client:
            yield client

    async def upload_file(
        self,
        zone: StorageZone,
        object_key: str,
        file_bytes: bytes,
        content_type: str = "application/octet-stream",
        metadata: Optional[dict[str, str]] = None,
    ) -> str:
        """Upload bytes to specified zone. Returns full S3 URI."""
        async with self._client() as s3:
            await s3.put_object(
                Bucket=zone.value,
                Key=object_key,
                Body=file_bytes,
                ContentType=content_type,
                Metadata=metadata or {},
                **self._get_sse_kwargs(),
            )
        return f"s3://{zone.value}/{object_key}"

    async def get_presigned_url(
        self,
        zone: StorageZone,
        object_key: str,
        expiry: int = 900,  # 15 minutes default
    ) -> str:
        """Generate a presigned GET URL. Never expose direct bucket URLs."""
        async with self._client() as s3:
            return await s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": zone.value, "Key": object_key},
                ExpiresIn=expiry,
            )

    async def get_presigned_url_raw(
        self,
        bucket: str,
        object_key: str,
        expiry: int = 900,
    ) -> str:
        """Generate a presigned GET URL from a raw bucket name."""
        async with self._client() as s3:
            return await s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": object_key},
                ExpiresIn=expiry,
            )

    async def download_file(self, zone: StorageZone, object_key: str) -> bytes:
        """Download object bytes from specified zone."""
        async with self._client() as s3:
            resp = await s3.get_object(Bucket=zone.value, Key=object_key)
            async with resp["Body"] as stream:
                return await stream.read()

    async def download_file_raw(self, bucket: str, object_key: str) -> bytes:
        """Download object bytes from raw bucket name."""
        async with self._client() as s3:
            resp = await s3.get_object(Bucket=bucket, Key=object_key)
            async with resp["Body"] as stream:
                return await stream.read()

    async def delete_file(self, zone: StorageZone, object_key: str) -> None:
        """Delete object from specified zone."""
        async with self._client() as s3:
            await s3.delete_object(Bucket=zone.value, Key=object_key)

    async def delete_file_raw(self, bucket: str, object_key: str) -> None:
        """Delete object from raw bucket."""
        async with self._client() as s3:
            await s3.delete_object(Bucket=bucket, Key=object_key)

    async def initiate_multipart_upload(
        self, zone: StorageZone, object_key: str, content_type: str
    ) -> str:
        """Returns upload_id for multipart upload session."""
        async with self._client() as s3:
            response = await s3.create_multipart_upload(
                Bucket=zone.value,
                Key=object_key,
                ContentType=content_type,
                **self._get_sse_kwargs(),
            )
        return response["UploadId"]

    async def get_upload_part_url(
        self, zone: StorageZone, object_key: str, upload_id: str, part_number: int
    ) -> str:
        async with self._client() as s3:
            return await s3.generate_presigned_url(
                "upload_part",
                Params={
                    "Bucket": zone.value,
                    "Key": object_key,
                    "UploadId": upload_id,
                    "PartNumber": part_number,
                },
                ExpiresIn=3600,
            )

    async def complete_multipart_upload(
        self,
        zone: StorageZone,
        object_key: str,
        upload_id: str,
        parts: list[dict[str, str | int]],
    ) -> None:
        async with self._client() as s3:
            await s3.complete_multipart_upload(
                Bucket=zone.value,
                Key=object_key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
            )

    async def get_object_checksum(self, zone: StorageZone, object_key: str) -> str:
        """Returns ETag (MD5 for single-part, composite for multipart)."""
        async with self._client() as s3:
            head = await s3.head_object(Bucket=zone.value, Key=object_key)
        return head["ETag"].strip('"')

    async def calculate_sha256(self, zone: StorageZone, object_key: str) -> str:
        """Stream object from S3 and calculate SHA-256 safely."""
        sha256 = hashlib.sha256()
        async with self._client() as s3:
            response = await s3.get_object(Bucket=zone.value, Key=object_key)
            async with response["Body"] as stream:
                # Use a simple read() for compatibility with aiobotocore's StreamingBody
                # which returns the entire content when called without arguments.
                data = await stream.read()
                sha256.update(data)
        return sha256.hexdigest()

    @staticmethod
    def parse_s3_uri(uri: str) -> tuple[str, str]:
        """Robustly parse s3://bucket/key preserved full object key."""
        if not uri.startswith("s3://"):
            raise ValueError(f"Invalid S3 URI: {uri}")
        parts = uri[5:].split("/", 1)
        if len(parts) < 2:
            raise ValueError(f"Invalid S3 URI (missing key): {uri}")
        return parts[0], parts[1]

    async def move_to_quarantine(self, source_zone: StorageZone, object_key: str) -> str:
        """Move a file to the quarantine zone."""
        async with self._client() as s3:
            await s3.copy_object(
                Bucket=StorageZone.QUARANTINE.value,
                CopySource={"Bucket": source_zone.value, "Key": object_key},
                Key=object_key,
                **self._get_sse_kwargs(),
            )
            await s3.delete_object(Bucket=source_zone.value, Key=object_key)
        return f"s3://{StorageZone.QUARANTINE.value}/{object_key}"

    async def object_exists(self, zone: StorageZone, object_key: str) -> bool:
        async with self._client() as s3:
            try:
                await s3.head_object(Bucket=zone.value, Key=object_key)
                return True
            except ClientError as e:
                if e.response["Error"]["Code"] == "404":
                    return False
                raise

    async def ensure_buckets(self) -> None:
        """Create all required buckets if they do not exist (dev only)."""
        if os.getenv("APP_ENV", "development") != "development":
            return

        async with self._client() as s3:
            for zone in StorageZone:
                try:
                    await s3.head_bucket(Bucket=zone.value)
                except ClientError:
                    await s3.create_bucket(Bucket=zone.value)
