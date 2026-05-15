from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Corner ROI side length as percentage of image dimension (e.g., 7%)
CORNER_SIZE_PCT = 0.07


@dataclass
class CornerResult:
    score: float  # 0–10
    per_corner: dict[str, float]
    metrics: dict[str, Any] = field(default_factory=dict)


# ── Corner ROI extraction ──────────────────────────────────────

def _corner_rois(image: np.ndarray) -> dict[str, np.ndarray]:  # type: ignore[type-arg]
    h, w = image.shape[:2]
    # Dynamic ROI size based on image size (e.g. 7% of min dimension)
    sz = int(min(h, w) * CORNER_SIZE_PCT)
    
    return {
        "top_left": image[:sz, :sz],
        "top_right": image[:sz, w - sz:],
        "bottom_left": image[h - sz:, :sz],
        "bottom_right": image[h - sz:, w - sz:],
    }


def _to_gray(roi: np.ndarray) -> np.ndarray:  # type: ignore[type-arg]
    return cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi


# ── Per-corner scoring ─────────────────────────────────────────

def _corner_score(roi: np.ndarray) -> float:  # type: ignore[type-arg]
    """
    Score a single corner ROI 0–10:
    - High Laplacian variance → sharp, well-defined corner → higher score.
    - Very uniform (low std-dev) ROI indicates worn/rounded corner → penalty.
    """
    gray = _to_gray(roi)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness = min(10.0, (lap_var / 300.0) * 10.0)

    std_dev = float(gray.std())
    # Worn corners tend to be uniform patches — penalise low std-dev
    wear_penalty = max(0.0, (20.0 - std_dev) / 20.0) * 3.0

    return round(max(0.0, min(10.0, sharpness - wear_penalty)), 2)


# ── Main entry point ───────────────────────────────────────────

def run(aligned_image: np.ndarray) -> CornerResult:  # type: ignore[type-arg]
    """
    Corner evaluation stage:
    - Extract 50×50 px ROI from each corner.
    - Score each corner independently.
    - Return mean score across all four corners.
    """
    h, w = aligned_image.shape[:2]
    sz = int(min(h, w) * CORNER_SIZE_PCT)
    rois = _corner_rois(aligned_image)
    per_corner = {name: _corner_score(roi) for name, roi in rois.items()}
    avg_score = round(float(np.mean(list(per_corner.values()))), 2)

    metrics: dict[str, Any] = {
        "corner_size_px": sz,
        "per_corner_scores": per_corner,
        "avg_corner_score": avg_score,
    }

    logger.info("corners_complete", extra={"score": avg_score, "per_corner": per_corner})

    return CornerResult(
        score=avg_score,
        per_corner=per_corner,
        metrics=metrics,
    )
