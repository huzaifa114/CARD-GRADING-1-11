from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class CenteringResult:
    score: float  # 0–10
    left_border: int
    right_border: int
    top_border: int
    bottom_border: int
    lr_ratio: float   # left/right — ideal = 1.0
    tb_ratio: float   # top/bottom — ideal = 1.0
    metrics: dict[str, Any] = field(default_factory=dict)


# ── Border measurement ─────────────────────────────────────────

def _find_borders(image: np.ndarray) -> tuple[int, int, int, int]:  # type: ignore[type-arg]
    """
    Scan from each edge inward until significant image content is found.
    Returns (top, bottom, left, right) border widths in pixels.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    h, w = gray.shape

    # Binarise: content pixels are below the border threshold
    _, thresh_raw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    thresh = np.array(thresh_raw)  # force ndarray for .sum() calls

    row_proj = thresh.sum(axis=1)   # per-row content signal
    col_proj = thresh.sum(axis=0)   # per-column content signal

    # Signal threshold: minimum cumulative intensity to consider a row/column
    # as "containing card content". Relative to resolution (approx 1.6% of max possible signal)
    min_row_signal = w * 255 * 0.03
    min_col_signal = h * 255 * 0.03

    def _first(arr: np.ndarray, threshold: int) -> int:  # type: ignore[type-arg]
        for i, v in enumerate(arr):
            if v > threshold:
                return i
        return 0

    top = _first(row_proj, min_row_signal)
    bottom = _first(row_proj[::-1], min_row_signal)
    left = _first(col_proj, min_col_signal)
    right = _first(col_proj[::-1], min_col_signal)

    return int(top), int(bottom), int(left), int(right)


def _ratio_to_score(ratio: float) -> float:
    """
    Map a border ratio to a 0–10 score.
    Perfect centering (ratio == 1.0) → 10. Each 0.05 deviation → −1 point.
    """
    deviation = abs(1.0 - ratio)
    score = max(0.0, 10.0 - (deviation * 20.0))
    return round(score, 2)


# ── Main entry point ───────────────────────────────────────────

def run(aligned_image: np.ndarray) -> CenteringResult:  # type: ignore[type-arg]
    """
    Centering measurement stage:
    - Detect card border widths via row/column projection.
    - Compute left/right (LR) and top/bottom (TB) ratios.
    - Score based on deviation from a perfect 1.0 ratio.
    """
    top, bottom, left, right = _find_borders(aligned_image)

    lr_ratio = round(left / right, 4) if right > 0 else 0.0
    tb_ratio = round(top / bottom, 4) if bottom > 0 else 0.0

    lr_score = _ratio_to_score(lr_ratio)
    tb_score = _ratio_to_score(tb_ratio)
    combined = round((lr_score + tb_score) / 2.0, 2)

    metrics: dict[str, Any] = {
        "top_border_px": top,
        "bottom_border_px": bottom,
        "left_border_px": left,
        "right_border_px": right,
        "lr_ratio": lr_ratio,
        "tb_ratio": tb_ratio,
        "lr_score": lr_score,
        "tb_score": tb_score,
    }

    logger.info(
        "centering_complete",
        extra={"score": combined, "lr_ratio": lr_ratio, "tb_ratio": tb_ratio},
    )

    return CenteringResult(
        score=combined,
        left_border=left,
        right_border=right,
        top_border=top,
        bottom_border=bottom,
        lr_ratio=lr_ratio,
        tb_ratio=tb_ratio,
        metrics=metrics,
    )
