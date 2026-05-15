"""Image quality assurance validators for training dataset preparation.

Checks:
  - Corrupted image detection (OpenCV decode)
  - Minimum resolution guard (configurable)
  - Duplicate detection via SHA-256 hash
  - Channel count validation (must be 3-channel RGB/BGR)
  - Aspect ratio plausibility (card aspect ~1.4:1)

None of these checks trigger AI inference or alter the grading result.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

# ── Configuration constants ───────────────────────────────────────────────────

MIN_WIDTH: int = 300
MIN_HEIGHT: int = 400
EXPECTED_CHANNELS: int = 3
CARD_ASPECT_RATIO_MIN: float = 1.2  # height/width
CARD_ASPECT_RATIO_MAX: float = 1.7


@dataclass
class ImageQAResult:
    """Result of image quality assurance validation.

    Attributes:
        is_valid:       True if image passes all QA checks.
        sha256_hash:    SHA-256 hex digest of raw bytes (for dedup).
        width:          Image width in pixels (0 if corrupted).
        height:         Image height in pixels (0 if corrupted).
        channels:       Number of image channels (0 if corrupted).
        is_corrupted:   True if image cannot be decoded.
        is_too_small:   True if image is below minimum resolution.
        wrong_channels: True if image does not have expected channels.
        bad_aspect:     True if aspect ratio is implausible for a card.
        errors:         List of human-readable error descriptions.
    """

    is_valid: bool
    sha256_hash: str
    width: int = 0
    height: int = 0
    channels: int = 0
    is_corrupted: bool = False
    is_too_small: bool = False
    wrong_channels: bool = False
    bad_aspect: bool = False
    errors: list[str] = field(default_factory=list)


def compute_sha256(image_bytes: bytes) -> str:
    """Compute SHA-256 hash of image bytes for duplicate detection."""
    return hashlib.sha256(image_bytes).hexdigest()


def validate_image(
    image_bytes: bytes,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
    check_aspect: bool = True,
) -> ImageQAResult:
    """Run all image quality assurance checks.

    Args:
        image_bytes: Raw bytes of the image to validate.
        min_width:   Minimum acceptable width in pixels.
        min_height:  Minimum acceptable height in pixels.
        check_aspect: Whether to validate card aspect ratio.

    Returns:
        ImageQAResult with validation outcome and diagnostic info.
    """
    sha = compute_sha256(image_bytes)
    errors: list[str] = []

    # ── Decode check ──────────────────────────────────────────────────────────
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img: Optional[np.ndarray] = cv2.imdecode(arr, cv2.IMREAD_COLOR)  # type: ignore[type-arg]

    if img is None:
        return ImageQAResult(
            is_valid=False,
            sha256_hash=sha,
            is_corrupted=True,
            errors=["Image cannot be decoded — likely corrupted or unsupported format."],
        )

    h, w = img.shape[:2]
    channels = img.shape[2] if img.ndim == 3 else 1

    # ── Resolution check ──────────────────────────────────────────────────────
    is_too_small = w < min_width or h < min_height
    if is_too_small:
        errors.append(
            f"Image resolution {w}x{h} is below minimum {min_width}x{min_height}."
        )

    # ── Channel check ─────────────────────────────────────────────────────────
    wrong_channels = channels != EXPECTED_CHANNELS
    if wrong_channels:
        errors.append(
            f"Expected {EXPECTED_CHANNELS} channels, got {channels}."
        )

    # ── Aspect ratio check ────────────────────────────────────────────────────
    bad_aspect = False
    if check_aspect and w > 0:
        aspect = h / w
        bad_aspect = not (CARD_ASPECT_RATIO_MIN <= aspect <= CARD_ASPECT_RATIO_MAX)
        if bad_aspect:
            errors.append(
                f"Aspect ratio {aspect:.2f} outside card range "
                f"[{CARD_ASPECT_RATIO_MIN}, {CARD_ASPECT_RATIO_MAX}]."
            )

    is_valid = not errors

    return ImageQAResult(
        is_valid=is_valid,
        sha256_hash=sha,
        width=w,
        height=h,
        channels=channels,
        is_corrupted=False,
        is_too_small=is_too_small,
        wrong_channels=wrong_channels,
        bad_aspect=bad_aspect,
        errors=errors,
    )
