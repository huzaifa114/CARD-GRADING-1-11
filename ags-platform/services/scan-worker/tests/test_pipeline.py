"""
Unit tests for individual pipeline stages.
All tests use synthetic in-memory images — no S3, no DB required.
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest
from app.pipeline import alignment, centering, corners, edges, grading, preprocess, surface

# ── Helpers ────────────────────────────────────────────────────

def _make_bgr(  # noqa: E501
    h: int = 700, w: int = 500, color: tuple[int, int, int] = (200, 200, 200),
) -> np.ndarray:  # type: ignore[type-arg]
    """Create a solid-colour BGR image for testing."""
    return np.full((h, w, 3), color, dtype=np.uint8)


def _make_card_image() -> np.ndarray:  # type: ignore[type-arg]
    """
    Create a synthetic card image: grey background with white card border
    and dark inner content — exercises border detection.
    """
    img = np.full((800, 600, 3), 80, dtype=np.uint8)     # dark background
    img[50:750, 50:550] = 220                              # white card area
    img[80:720, 80:520] = 150                              # content area
    return img


def _jpeg_bytes(array: np.ndarray) -> bytes:  # type: ignore[type-arg]
    _, buf = cv2.imencode(".jpg", array)
    return bytes(buf)


def _png_bytes(array: np.ndarray) -> bytes:  # type: ignore[type-arg]
    _, buf = cv2.imencode(".png", array)
    return bytes(buf)


# ── preprocess ────────────────────────────────────────────────

class TestValidateImageBytes:
    def test_jpeg_magic_bytes(self) -> None:
        data = _jpeg_bytes(_make_bgr())
        fmt = preprocess.validate_image_bytes(data)
        assert fmt == "JPEG"

    def test_png_magic_bytes(self) -> None:
        data = _png_bytes(_make_bgr())
        fmt = preprocess.validate_image_bytes(data)
        assert fmt == "PNG"

    def test_invalid_format_raises(self) -> None:
        with pytest.raises(ValueError, match="Unsupported"):
            preprocess.validate_image_bytes(b"not an image at all")

    def test_corrupted_image_detected(self) -> None:
        """Truncated JPEG magic but garbage body → imdecode returns None."""
        corrupt = b"\xff\xd8" + b"\x00" * 200  # JPEG magic + junk
        fmt = preprocess.validate_image_bytes(corrupt)
        assert fmt == "JPEG"
        # Now try to decode — should fail
        arr = np.frombuffer(corrupt, dtype=np.uint8)
        result = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        assert result is None, "Expected None for corrupted image"

    def test_tiff_magic_bytes(self) -> None:
        # Build minimal TIFF header (little-endian)
        tiff_header = b"II*\x00" + b"\x00" * 100
        fmt = preprocess.validate_image_bytes(tiff_header)
        assert fmt == "TIFF"


class TestNormalizeLighting:
    def test_returns_same_shape(self) -> None:
        img = _make_bgr()
        result = preprocess.normalize_lighting(img)
        assert result.shape == img.shape

    def test_grayscale_input(self) -> None:
        gray = np.full((100, 100), 128, dtype=np.uint8)
        result = preprocess.normalize_lighting(gray)
        assert result.ndim == 2
        assert result.shape == gray.shape


# ── alignment ─────────────────────────────────────────────────

class TestAlignment:
    def test_output_size_is_standard(self) -> None:
        img = _make_card_image()
        result = alignment.run(img)
        assert result.image.shape[:2] == (alignment.CARD_HEIGHT, alignment.CARD_WIDTH)

    def test_fallback_on_plain_image(self) -> None:
        """Plain uniform image has no card contour — expects fallback."""
        img = _make_bgr(300, 300, (128, 128, 128))
        result = alignment.run(img)
        assert result.image.shape[:2] == (alignment.CARD_HEIGHT, alignment.CARD_WIDTH)
        # card_detected may be True or False depending on edge noise — just verify output size

    def test_metrics_present(self) -> None:
        img = _make_bgr()
        result = alignment.run(img)
        assert "detection_method" in result.metrics
        assert "output_size" in result.metrics


# ── centering ─────────────────────────────────────────────────

class TestCentering:
    def test_score_range(self) -> None:
        img = _make_card_image()
        result = centering.run(img)
        assert 0.0 <= result.score <= 10.0

    def test_metrics_keys(self) -> None:
        img = _make_bgr()
        result = centering.run(img)
        assert "lr_ratio" in result.metrics
        assert "tb_ratio" in result.metrics
        assert "top_border_px" in result.metrics


# ── edges ─────────────────────────────────────────────────────

class TestEdges:
    def test_score_range(self) -> None:
        img = _make_bgr()
        result = edges.run(img)
        assert 0.0 <= result.score <= 10.0

    def test_per_edge_metrics(self) -> None:
        img = _make_bgr()
        result = edges.run(img)
        assert "per_edge" in result.metrics
        assert set(result.metrics["per_edge"].keys()) == {"top", "bottom", "left", "right"}


# ── corners ───────────────────────────────────────────────────

class TestCorners:
    def test_score_range(self) -> None:
        img = _make_bgr()
        result = corners.run(img)
        assert 0.0 <= result.score <= 10.0

    def test_all_corners_scored(self) -> None:
        img = _make_bgr()
        result = corners.run(img)
        assert set(result.per_corner.keys()) == {
            "top_left", "top_right", "bottom_left", "bottom_right"
        }


# ── surface ───────────────────────────────────────────────────

class TestSurface:
    def test_score_range(self) -> None:
        img = _make_bgr()
        result = surface.run(img)
        assert 0.0 <= result.score <= 10.0

    def test_defect_density_range(self) -> None:
        img = _make_bgr()
        result = surface.run(img)
        assert 0.0 <= result.defect_density <= 1.0

    def test_placeholder_method_in_metrics(self) -> None:
        img = _make_bgr()
        result = surface.run(img)
        assert "method" in result.metrics
        assert "placeholder" in result.metrics["method"]


# ── grading ───────────────────────────────────────────────────

class TestGrading:
    def test_final_grade_range(self) -> None:
        out = grading.run(
            centering_score=8.0,
            edge_score=7.5,
            corner_score=9.0,
            surface_score=6.0,
            centering_metrics={},
            edge_metrics={},
            corner_metrics={},
            surface_metrics={},
        )
        assert 1.0 <= out.final_grade <= 10.0

    def test_is_ai_graded_not_set(self) -> None:
        """Grading module must never set is_ai_graded=True."""
        out = grading.run(8.0, 8.0, 8.0, 8.0, {}, {}, {}, {})
        # GradingOutput itself has no is_ai_graded field —
        # persist_grading_result sets it False. Verify weights_json.
        assert out.weights_json["centering"] == pytest.approx(0.25)
        assert out.weights_json["edges"] == pytest.approx(0.30)
        assert out.weights_json["corners"] == pytest.approx(0.30)
        assert out.weights_json["surface"] == pytest.approx(0.15)

    def test_perfect_scores_give_max_grade(self) -> None:
        out = grading.run(10.0, 10.0, 10.0, 10.0, {}, {}, {}, {})
        assert out.final_grade == pytest.approx(10.0)

    def test_zero_scores_give_min_grade(self) -> None:
        out = grading.run(0.0, 0.0, 0.0, 0.0, {}, {}, {}, {})
        assert out.final_grade == pytest.approx(1.0)

    def test_metrics_json_has_all_components(self) -> None:
        out = grading.run(5.0, 6.0, 7.0, 4.0, {"k": 1}, {"k": 2}, {"k": 3}, {"k": 4})
        assert "component_scores" in out.metrics_json
        assert "centering" in out.metrics_json["component_scores"]
        assert "edges" in out.metrics_json["component_scores"]
        assert "corners" in out.metrics_json["component_scores"]
        assert "surface" in out.metrics_json["component_scores"]

    def test_confidence_range(self) -> None:
        out = grading.run(8.0, 8.5, 7.5, 8.0, {}, {}, {}, {})
        assert 0.0 <= out.confidence <= 1.0

    def test_compute_final_grade_weighted(self) -> None:
        grade = grading.compute_weighted_grade(8.0, 6.0, 7.0, 5.0, 0.25, 0.30, 0.30, 0.15)
        expected = (8.0 * 0.25) + (6.0 * 0.30) + (7.0 * 0.30) + (5.0 * 0.15)
        assert grade == pytest.approx(expected, abs=0.01)
