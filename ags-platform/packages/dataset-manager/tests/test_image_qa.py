"""Tests for dataset_manager.validators.image_qa module."""
from __future__ import annotations

import cv2
import numpy as np
from dataset_manager.validators.image_qa import (
    ImageQAResult,
    compute_sha256,
    validate_image,
)


def _make_valid_card_bytes(width: int = 500, height: int = 700) -> bytes:
    """Create a valid BGR card-shaped JPEG image."""
    img = np.full((height, width, 3), 180, dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    return bytes(buf)


def _make_corrupt_bytes() -> bytes:
    """Create bytes that cannot be decoded as an image."""
    return b"\xff\xd8\xff" + b"\x00" * 50  # JPEG magic + garbage


class TestComputeSha256:
    def test_deterministic(self) -> None:
        data = b"test image bytes"
        assert compute_sha256(data) == compute_sha256(data)

    def test_different_inputs_different_hashes(self) -> None:
        assert compute_sha256(b"abc") != compute_sha256(b"def")

    def test_returns_64_char_hex(self) -> None:
        result = compute_sha256(b"test")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)


class TestValidateImage:
    def test_valid_card_image_passes(self) -> None:
        img_bytes = _make_valid_card_bytes()
        result = validate_image(img_bytes)

        assert result.is_valid is True
        assert result.is_corrupted is False
        assert result.is_too_small is False
        assert result.wrong_channels is False
        assert len(result.errors) == 0

    def test_corrupt_image_fails(self) -> None:
        result = validate_image(_make_corrupt_bytes())

        assert result.is_valid is False
        assert result.is_corrupted is True
        assert result.width == 0
        assert result.height == 0

    def test_too_small_image_fails(self) -> None:
        # Create very small image below minimums
        img = np.full((100, 100, 3), 200, dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", img)
        result = validate_image(bytes(buf), min_width=300, min_height=400)

        assert result.is_valid is False
        assert result.is_too_small is True

    def test_sha256_hash_present(self) -> None:
        img_bytes = _make_valid_card_bytes()
        result = validate_image(img_bytes)
        assert len(result.sha256_hash) == 64

    def test_correct_dimensions_reported(self) -> None:
        img_bytes = _make_valid_card_bytes(width=500, height=700)
        result = validate_image(img_bytes)
        assert result.width == 500
        assert result.height == 700
        assert result.channels == 3

    def test_bad_aspect_ratio_flagged(self) -> None:
        # Square image — bad aspect for a card
        img = np.full((500, 500, 3), 128, dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", img)
        result = validate_image(bytes(buf), check_aspect=True)

        assert result.bad_aspect is True
        assert result.is_valid is False

    def test_aspect_check_disabled(self) -> None:
        # Square image passes when aspect check is off
        img = np.full((500, 500, 3), 128, dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", img)
        result = validate_image(bytes(buf), check_aspect=False)

        # Should only fail if other checks fail (size should be fine here)
        assert result.bad_aspect is False


class TestImageQAResult:
    def test_is_valid_false_when_corrupted(self) -> None:
        result = ImageQAResult(
            is_valid=False,
            sha256_hash="abc" * 21 + "a",
            is_corrupted=True,
            errors=["corrupted"],
        )
        assert result.is_valid is False
        assert result.is_corrupted is True
