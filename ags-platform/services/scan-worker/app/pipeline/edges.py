from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Edge strip width as percentage of image dimension (e.g., 3%)
EDGE_STRIP_PCT = 0.03


@dataclass
class EdgeResult:
    score: float  # 0–10
    avg_sharpness: float
    avg_damage_ratio: float
    metrics: dict[str, Any] = field(default_factory=dict)


# ── Strip extraction ───────────────────────────────────────────

def _strips(image: np.ndarray) -> dict[str, np.ndarray]:  # type: ignore[type-arg]
    h, w = image.shape[:2]
    # Dynamic strip width based on image size (e.g. 3% of height/width)
    px_h = int(h * EDGE_STRIP_PCT)
    px_w = int(w * EDGE_STRIP_PCT)
    
    return {
        "top": image[:px_h, :],
        "bottom": image[h - px_h:, :],
        "left": image[:, :px_w],
        "right": image[:, w - px_w:],
    }


# ── Per-strip metrics ──────────────────────────────────────────

def _to_gray(strip: np.ndarray) -> np.ndarray:  # type: ignore[type-arg]
    return cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY) if strip.ndim == 3 else strip


def _sharpness(strip: np.ndarray) -> float:  # type: ignore[type-arg]
    """Laplacian variance — higher = sharper edge."""
    lap = cv2.Laplacian(_to_gray(strip), cv2.CV_64F)
    return float(lap.var())


def _damage_ratio(strip: np.ndarray) -> float:  # type: ignore[type-arg]
    """
    High std-dev relative to mean in an edge strip → chipping/wear.
    Returns a value in [0, 1]; higher = more damage.
    """
    gray = _to_gray(strip)
    mean = float(gray.mean()) + 1e-6
    std = float(gray.std())
    return float(min(1.0, std / mean))


# ── Main entry point ───────────────────────────────────────────

def run(aligned_image: np.ndarray) -> EdgeResult:  # type: ignore[type-arg]
    """
    Edge evaluation stage:
    - Extract thin strips (top/bottom/left/right).
    - Measure Laplacian sharpness per strip.
    - Estimate damage via std/mean ratio.
    - Combine into an edge score 0–10.
    """
    strip_map = _strips(aligned_image)

    per_edge: dict[str, dict[str, float]] = {}
    sharpness_vals: list[float] = []
    damage_vals: list[float] = []

    for name, strip in strip_map.items():
        s = _sharpness(strip)
        d = _damage_ratio(strip)
        per_edge[name] = {"sharpness": round(s, 4), "damage_ratio": round(d, 4)}
        sharpness_vals.append(s)
        damage_vals.append(d)

    avg_sharpness = float(np.mean(sharpness_vals))
    avg_damage = float(np.mean(damage_vals))

    # Normalise sharpness to 0–10 (cap at reference of 500)
    sharpness_score = min(10.0, (avg_sharpness / 500.0) * 10.0)
    # Damage penalty — up to 4 points
    damage_penalty = avg_damage * 4.0
    edge_score = round(max(0.0, sharpness_score - damage_penalty), 2)

    metrics: dict[str, Any] = {
        "avg_sharpness_laplacian": round(avg_sharpness, 4),
        "avg_damage_ratio": round(avg_damage, 4),
        "sharpness_score_raw": round(sharpness_score, 4),
        "damage_penalty": round(damage_penalty, 4),
        "per_edge": per_edge,
    }

    logger.info(
        "edges_complete",
        extra={"score": edge_score, "sharpness": avg_sharpness},
    )

    return EdgeResult(
        score=edge_score,
        avg_sharpness=avg_sharpness,
        avg_damage_ratio=avg_damage,
        metrics=metrics,
    )
