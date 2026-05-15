from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np
from storage_client.client import StorageClient

logger = logging.getLogger(__name__)

SUPPORTED_FORMATS = frozenset({"JPEG", "PNG", "TIFF"})

# Magic-byte signatures for format detection
_MAGIC: list[tuple[bytes, str]] = [
    (b"\xff\xd8", "JPEG"),
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"II*\x00", "TIFF"),
    (b"MM\x00*", "TIFF"),
]


@dataclass
class PreprocessResult:
    image: np.ndarray  # type: ignore[type-arg]
    original_shape: tuple[int, ...]
    normalized: bool
    fmt: str
    raw_hash: str
    metrics: dict[str, Any] = field(default_factory=dict)


# ── S3 download ────────────────────────────────────────────────

def download_from_s3(
    s3_uri: str,
    endpoint_url: str,
    access_key: str,
    secret_key: str,
    use_ssl: bool = False,
    region: str = "us-east-1",
) -> bytes:
    """Download raw bytes from S3/MinIO using standardized StorageClient."""
    storage = StorageClient(
        endpoint_url=endpoint_url,
        access_key=access_key,
        secret_key=secret_key,
        use_ssl=use_ssl,
        region=region
    )
    bucket, key = storage.parse_s3_uri(s3_uri)
    return asyncio.run(storage.download_file_raw(bucket, key))


def upload_to_s3(
    image_bytes: bytes,
    bucket: str,
    key: str,
    endpoint_url: str,
    access_key: str,
    secret_key: str,
    content_type: str = "image/jpeg",
    use_ssl: bool = False,
    region: str = "us-east-1",
) -> str:
    """Upload bytes to S3/MinIO using standardized StorageClient."""
    storage = StorageClient(
        endpoint_url=endpoint_url,
        access_key=access_key,
        secret_key=secret_key,
        use_ssl=use_ssl,
        region=region
    )
    # We use upload_file_raw style or just a direct put via StorageClient
    # For now, let's just use the client context
    async def _upload():
        async with storage._client() as s3:
            await s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=image_bytes,
                ContentType=content_type,
            )
        return f"s3://{bucket}/{key}"
    
    return asyncio.run(_upload())


# ── Validation ─────────────────────────────────────────────────

def validate_image_bytes(image_bytes: bytes) -> str:
    """
    Validate image format by inspecting magic bytes.
    Returns detected format name (JPEG/PNG/TIFF).
    Raises ValueError for unsupported or unrecognised formats.
    """
    for magic, fmt in _MAGIC:
        if image_bytes[: len(magic)] == magic:
            return fmt
    raise ValueError(
        f"Unsupported or unrecognised image format. "
        f"Supported: {sorted(SUPPORTED_FORMATS)}"
    )


# ── Lighting normalisation ─────────────────────────────────────

def normalize_lighting(image: np.ndarray) -> np.ndarray:  # type: ignore[type-arg]
    """
    Apply CLAHE on the L-channel of LAB colourspace.
    Handles both colour (BGR) and grayscale images.
    """
    if image.ndim == 2:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        return clahe.apply(image)

    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    lab_eq = cv2.merge([l_eq, a_ch, b_ch])
    return cv2.cvtColor(lab_eq, cv2.COLOR_LAB2BGR)


# ── Main entry point ───────────────────────────────────────────

def run(
    s3_uri: str,
    endpoint_url: str,
    access_key: str,
    secret_key: str,
    use_ssl: bool = False,
    region: str = "us-east-1",
) -> PreprocessResult:
    """
    Full preprocessing stage:
    1. Download image bytes from S3/MinIO.
    2. Validate format (JPEG/PNG/TIFF) via magic bytes.
    3. Decode with OpenCV — raises on corrupted data.
    4. Apply CLAHE lighting normalisation.
    """
    # 1. Download
    image_bytes = download_from_s3(s3_uri, endpoint_url, access_key, secret_key, use_ssl, region)

    # 2. Format validation & Hashing
    import hashlib
    raw_hash = hashlib.sha256(image_bytes).hexdigest()
    fmt = validate_image_bytes(image_bytes)

    # 3. Decode — cv2.imdecode returns None on corrupt data
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Image is corrupted or unreadable (detected format={fmt})")

    original_shape = image.shape  # (H, W, C)

    # 4. Normalise lighting
    normalised = normalize_lighting(image)

    metrics: dict[str, Any] = {
        "original_height": int(original_shape[0]),
        "original_width": int(original_shape[1]),
        "channels": int(original_shape[2]) if len(original_shape) == 3 else 1,
        "format": fmt,
        "lighting_normalized": True,
    }

    logger.info("preprocess_complete", extra={"shape": original_shape, "format": fmt})

    return PreprocessResult(
        image=normalised,
        original_shape=original_shape,
        normalized=True,
        fmt=fmt,
        raw_hash=raw_hash,
        metrics=metrics,
    )
