from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class SurfaceResult:
    score: float  # 0–10
    defect_density: float  # 0–1; higher = more defects
    metrics: dict[str, Any] = field(default_factory=dict)


# ── Surface analysis ───────────────────────────────────────────

def _inner_region(image: np.ndarray, margin_ratio: float = 0.10) -> np.ndarray:  # type: ignore[type-arg]
    """Crop inner region (exclude borders) for surface analysis."""
    h, w = image.shape[:2]
    my, mx = int(h * margin_ratio), int(w * margin_ratio)
    return image[my: h - my, mx: w - mx]


def _defect_density(gray: np.ndarray) -> float:  # type: ignore[type-arg]
    """
    Estimate surface defect density using adaptive thresholding.
    Scratches and print defects appear as localised high-contrast anomalies.
    Returns fraction of pixels detected as potential defects (0.0–1.0).
    """
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    # Adaptive threshold highlights localised anomalies
    adaptive = cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 11, 5
    )
    defect_px = int(np.count_nonzero(adaptive))
    total_px = adaptive.size
    return float(defect_px / total_px) if total_px > 0 else 0.0


def _uniformity_score(gray: np.ndarray) -> float:  # type: ignore[type-arg]
    """
    Measure how uniform the card surface is.
    Low std-dev relative to mean → uniform (good) surface.
    Returns 0–10.
    """
    std = float(gray.std())
    mean = float(gray.mean()) + 1e-6
    cv_ratio = std / mean  # coefficient of variation
    # CV < 0.05 → very uniform (10); CV > 0.30 → non-uniform (0)
    score = max(0.0, min(10.0, (0.30 - cv_ratio) / 0.25 * 10.0))
    return round(score, 2)


# ── Main entry point ───────────────────────────────────────────

def run(aligned_image: np.ndarray) -> SurfaceResult:  # type: ignore[type-arg]
    """
    Surface / defect placeholder scoring stage:
    - Analyse inner card surface (excluding borders).
    - Measure defect density via adaptive thresholding.
    - Measure surface uniformity.
    - Combine into 0–10 score.

    NOTE: This is a rule-based placeholder.
    Future Phase 5 will replace with AI defect detection model.
    """
    inner = _inner_region(aligned_image)
    gray = cv2.cvtColor(inner, cv2.COLOR_BGR2GRAY) if inner.ndim == 3 else inner

    density = _defect_density(gray)
    uniformity = _uniformity_score(gray)

    # Defect density penalty — 10 points maximum
    density_penalty = min(10.0, density * 50.0)
    surface_score = round(max(0.0, uniformity - density_penalty), 2)

    metrics: dict[str, Any] = {
        "defect_density": round(density, 6),
        "uniformity_score": uniformity,
        "density_penalty": round(density_penalty, 4),
        "inner_region_shape": {"h": int(inner.shape[0]), "w": int(int(inner.shape[1]))},
        "method": "rule_based_adaptive_threshold_placeholder",
    }

    logger.info("surface_complete", extra={"score": surface_score, "density": density})

    return SurfaceResult(
        score=surface_score,
        defect_density=density,
        metrics=metrics,
    )
