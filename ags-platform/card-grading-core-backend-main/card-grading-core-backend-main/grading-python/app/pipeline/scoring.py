"""Deterministic CV-derived subgrades (replaceable with ONNX / custom models later)."""

from __future__ import annotations

import cv2
import numpy as np


def scores_from_bgr(img_bgr: np.ndarray) -> dict[str, float]:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    edge = float(np.clip(6.0 + min(lap_var / 800.0, 3.5), 6.0, 9.8))

    edges = cv2.Canny(gray, 60, 180)
    density = float(np.mean(edges > 0))
    corner = float(np.clip(6.2 + density * 12.0, 6.0, 9.9))

    blur = cv2.GaussianBlur(gray, (0, 0), 2.0)
    detail = cv2.absdiff(gray, blur)
    surf = float(np.clip(6.0 + min(float(np.mean(detail)) / 18.0, 3.8), 6.0, 9.9))

    _h, w = gray.shape[:2]
    left = gray[:, : w // 2]
    right = cv2.flip(gray[:, w // 2 :], 1)
    min_w = min(left.shape[1], right.shape[1])
    left = left[:, :min_w]
    right = right[:, :min_w]
    sym = 1.0 - float(np.mean(cv2.absdiff(left, right))) / 255.0
    centering = float(np.clip(6.0 + sym * 4.0, 6.0, 9.9))

    final = round((edge + corner + surf + centering) / 4.0, 2)
    return {
        "edgeScore": round(edge, 2),
        "cornerScore": round(corner, 2),
        "surfaceScore": round(surf, 2),
        "centeringScore": round(centering, 2),
        "finalGrade": final,
        "confidence": round(float(np.clip(0.55 + lap_var / 5000.0, 0.55, 0.97)), 2),
    }
