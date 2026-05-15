from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# Standard trading card output dimensions (pixels) — High-Resolution for Grading
CARD_WIDTH = 2000
CARD_HEIGHT = 2800


@dataclass
class AlignmentResult:
    image: np.ndarray  # type: ignore[type-arg]
    card_detected: bool
    bbox: Optional[tuple[int, int, int, int]]  # (x, y, w, h)
    metrics: dict[str, Any] = field(default_factory=dict)


# ── Contour detection ──────────────────────────────────────────

def _find_card_contour(image: np.ndarray) -> Optional[np.ndarray]:  # type: ignore[type-arg]
    """
    Find the largest rectangular (4-point) contour representing the card boundary.
    Returns a (4, 2) float32 array or None if no suitable contour is found.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 30, 100)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    dilated = cv2.dilate(edges, kernel, iterations=2)

    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    image_area = float(image.shape[0] * image.shape[1])
    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    for cnt in contours[:5]:
        if cv2.contourArea(cnt) < image_area * 0.10:
            continue
        epsilon = 0.02 * cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, epsilon, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype("float32")  # type: ignore[no-any-return]

    return None


def _order_points(pts: np.ndarray) -> np.ndarray:  # type: ignore[type-arg]
    """Return points ordered: top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _perspective_warp(
    image: np.ndarray,  # type: ignore[type-arg]
    corners: np.ndarray,  # type: ignore[type-arg]
    out_w: int = CARD_WIDTH,
    out_h: int = CARD_HEIGHT,
) -> np.ndarray:  # type: ignore[type-arg]
    """Apply four-point perspective transform to produce a top-down card crop."""
    ordered = _order_points(corners)
    dst = np.array(
        [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]],
        dtype="float32",
    )
    transform_m = cv2.getPerspectiveTransform(ordered, dst)
    return cv2.warpPerspective(image, transform_m, (out_w, out_h))


# ── Main entry point ───────────────────────────────────────────

def run(preprocessed_image: np.ndarray) -> AlignmentResult:  # type: ignore[type-arg]
    """
    Card detection and alignment stage:
    1. Attempt contour-based card boundary detection.
    2. Apply perspective warp to standard card size (2000×2800 px).
    3. Fall back to margin-crop + resize if contour detection fails.
    """
    contour = _find_card_contour(preprocessed_image)

    if contour is not None:
        aligned = _perspective_warp(preprocessed_image, contour)
        pts_int = contour.astype(np.int32).reshape(-1, 1, 2)
        x, y, w, h = cv2.boundingRect(pts_int)
        card_detected = True
        metrics: dict[str, Any] = {
            "detection_method": "contour_perspective_warp",
            "card_bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
            "output_size": {"width": CARD_WIDTH, "height": CARD_HEIGHT},
        }
        logger.info("alignment_contour_detected", extra={"bbox": (x, y, w, h)})
    else:
        # Fallback: trim 5% margin on all sides and resize to standard dimensions
        ih, iw = preprocessed_image.shape[:2]
        mx, my = int(iw * 0.05), int(ih * 0.05)
        cropped = preprocessed_image[my : ih - my, mx : iw - mx]
        aligned = cv2.resize(cropped, (CARD_WIDTH, CARD_HEIGHT))
        x = y = w = h = 0
        card_detected = False
        metrics = {
            "detection_method": "fallback_margin_crop",
            "card_bbox": None,
            "output_size": {"width": CARD_WIDTH, "height": CARD_HEIGHT},
        }
        logger.warning("alignment_contour_not_found_using_fallback")

    return AlignmentResult(
        image=aligned,
        card_detected=card_detected,
        bbox=(int(x), int(y), int(w), int(h)) if card_detected else None,
        metrics=metrics,
    )
