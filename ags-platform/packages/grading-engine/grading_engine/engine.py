from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any

from grading_engine.profiles import get_profile

GRADE_MIN = 1.0
GRADE_MAX = 10.0

@dataclass
class GradingOutput:
    final_grade: float
    centering_score: float
    edge_score: float
    corner_score: float
    surface_score: float
    confidence: float
    weights_json: dict[str, float]
    metrics_json: dict[str, Any]


def compute_weighted_grade(
    centering: float,
    edges: float,
    corners: float,
    surface: float,
    w_centering: float,
    w_edges: float,
    w_corners: float,
    w_surface: float,
) -> float:
    raw = (
        centering * w_centering
        + edges * w_edges
        + corners * w_corners
        + surface * w_surface
    )
    return round(max(GRADE_MIN, min(GRADE_MAX, raw)), 2)


def calculate_confidence(scores: list[float]) -> float:
    if len(scores) < 2:
        return 0.5
    stdev = statistics.stdev(scores)
    conf = max(0.0, min(1.0, 1.0 - (stdev / 5.0)))
    return round(conf, 4)


def run_rule_based_grading(
    centering_score: float,
    edge_score: float,
    corner_score: float,
    surface_score: float,
    profile_name: str = "balanced",
    **metrics: Any,
) -> GradingOutput:
    profile = get_profile(profile_name)
    
    final_grade = compute_weighted_grade(
        centering_score, edge_score, corner_score, surface_score,
        profile.w_centering, profile.w_edges, profile.w_corners, profile.w_surface
    )
    
    conf = calculate_confidence([centering_score, edge_score, corner_score, surface_score])
    
    return GradingOutput(
        final_grade=final_grade,
        centering_score=centering_score,
        edge_score=edge_score,
        corner_score=corner_score,
        surface_score=surface_score,
        confidence=conf,
        weights_json={
            "centering": profile.w_centering,
            "edges": profile.w_edges,
            "corners": profile.w_corners,
            "surface": profile.w_surface,
        },
        metrics_json={
            "component_scores": {
                "centering": centering_score,
                "edges": edge_score,
                "corners": corner_score,
                "surface": surface_score,
            },
            **metrics
        }
    )


def run_hybrid_grading(
    centering_score: float,
    edge_score: float,
    corner_score: float,
    surface_score: float,
    ai_detections: list[Any],
    profile_name: str = "balanced",
    **metrics: Any,
) -> GradingOutput:
    profile = get_profile(profile_name)
    
    # 1. AI penalties
    ai_penalties = {"edge": 0.0, "corner": 0.0, "surface": 0.0}
    for det in ai_detections:
        dt = getattr(det, "defect_type", "unknown")
        defect_type = dt.value if hasattr(dt, "value") else str(dt)
        confidence = getattr(det, "confidence", 0.0)
        if defect_type in ai_penalties:
            penalty = 0.5 * float(confidence) * profile.ai_penalty_scale
            ai_penalties[defect_type] += penalty

    # 2. Adjusted scores
    h_edge_score = max(0.0, edge_score - ai_penalties["edge"])
    h_corner_score = max(0.0, corner_score - ai_penalties["corner"])
    h_surface_score = max(0.0, surface_score - ai_penalties["surface"])
    
    # 3. Raw hybrid grade
    hybrid_grade = compute_weighted_grade(
        centering_score, h_edge_score, h_corner_score, h_surface_score,
        profile.w_centering, profile.w_edges, profile.w_corners, profile.w_surface
    )
    
    # 4. Apply caps
    final_grade = hybrid_grade
    applied_caps = []
    for category, cap_cfg in profile.caps.items():
        score = {"edge": h_edge_score, "corner": h_corner_score, "surface": h_surface_score}.get(category, 10.0)
        if score < cap_cfg["threshold"] and final_grade > cap_cfg["max_grade"]:
            final_grade = cap_cfg["max_grade"]
            applied_caps.append({"category": category, "score": round(score, 2), "max_grade": cap_cfg["max_grade"]})

    conf = calculate_confidence([centering_score, h_edge_score, h_corner_score, h_surface_score])
    
    return GradingOutput(
        final_grade=round(float(final_grade), 2),
        centering_score=round(centering_score, 2),
        edge_score=round(h_edge_score, 2),
        corner_score=round(h_corner_score, 2),
        surface_score=round(h_surface_score, 2),
        confidence=conf,
        weights_json={
            "centering": profile.w_centering,
            "edges": profile.w_edges,
            "corners": profile.w_corners,
            "surface": profile.w_surface,
            "ai_penalty_scale": profile.ai_penalty_scale
        },
        metrics_json={
            "rule_scores": {"centering": centering_score, "edges": edge_score, "corners": corner_score, "surface": surface_score},
            "ai_penalties": ai_penalties,
            "applied_caps": applied_caps,
            "ai_detection_count": len(ai_detections),
            **metrics
        }
    )
