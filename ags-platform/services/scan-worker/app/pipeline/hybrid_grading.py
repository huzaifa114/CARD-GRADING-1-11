from __future__ import annotations

import logging
from typing import Any, Optional

from app.pipeline.grading import GradingOutput, _confidence, compute_final_grade
from app.pipeline.grading_profiles import get_profile

logger = logging.getLogger(__name__)

def run_hybrid(
    centering_score: float,
    edge_score: float,
    corner_score: float,
    surface_score: float,
    ai_detections: list[Any],
    profile_name: str = "balanced",
    centering_metrics: Optional[dict] = None,
    edge_metrics: Optional[dict] = None,
    corner_metrics: Optional[dict] = None,
    surface_metrics: Optional[dict] = None,
) -> GradingOutput:
    """
    Compute hybrid grade: Rule-based scores - AI penalties.
    """
    profile = get_profile(profile_name)
    
    # 1. Calculate AI penalties per category
    ai_penalties = {
        "edge": 0.0,
        "corner": 0.0,
        "surface": 0.0,
    }
    
    for det in ai_detections:
        # Penalize based on confidence and some area factor (simplified for now)
        # Assuming det has defect_type and confidence
        defect_type = det.defect_type
        if defect_type in ai_penalties:
            # Base penalty: 0.5 per defect, scaled by confidence and profile
            penalty = 0.5 * det.confidence * profile.ai_penalty_scale
            ai_penalties[defect_type] += penalty

    # 2. Apply penalties to rule scores
    h_edge_score = max(0.0, edge_score - ai_penalties["edge"])
    h_corner_score = max(0.0, corner_score - ai_penalties["corner"])
    h_surface_score = max(0.0, surface_score - ai_penalties["surface"])
    h_centering_score = centering_score  # AI doesn't usually penalize centering unless specifically trained
    
    # 3. Compute raw weighted grade
    hybrid_grade = compute_final_grade(
        centering=h_centering_score,
        edges=h_edge_score,
        corners=h_corner_score,
        surface=h_surface_score,
        w_centering=profile.w_centering,
        w_edges=profile.w_edges,
        w_corners=profile.w_corners,
        w_surface=profile.w_surface
    )
    
    # 4. Apply PSA-style caps
    applied_caps = []
    final_grade = hybrid_grade
    
    for category, cap_cfg in profile.caps.items():
        score = {
            "edge": h_edge_score,
            "corner": h_corner_score,
            "surface": h_surface_score
        }.get(category, 10.0)
        
        if score < cap_cfg["threshold"] and final_grade > cap_cfg["max_grade"]:
            final_grade = cap_cfg["max_grade"]
            applied_caps.append({
                "category": category,
                "score": round(score, 2),
                "max_grade": cap_cfg["max_grade"]
            })

    # 5. Calculate hybrid confidence
    # Combine rule confidence with AI count (more AI defects → lower confidence if they disagree)
    conf = _confidence(h_centering_score, h_edge_score, h_corner_score, h_surface_score)
    
    weights_json = {
        "centering": profile.w_centering,
        "edges": profile.w_edges,
        "corners": profile.w_corners,
        "surface": profile.w_surface,
        "ai_penalty_scale": profile.ai_penalty_scale
    }
    
    metrics_json = {
        "rule_scores": {
            "centering": centering_score,
            "edges": edge_score,
            "corners": corner_score,
            "surface": surface_score,
        },
        "ai_penalties": ai_penalties,
        "hybrid_scores": {
            "centering": h_centering_score,
            "edges": h_edge_score,
            "corners": h_corner_score,
            "surface": h_surface_score,
        },
        "applied_caps": applied_caps,
        "ai_detection_count": len(ai_detections),
        "centering_metrics": centering_metrics,
        "edge_metrics": edge_metrics,
        "corner_metrics": corner_metrics,
        "surface_metrics": surface_metrics,
    }
    
    return GradingOutput(
        final_grade=round(float(final_grade), 2),
        centering_score=round(h_centering_score, 2),
        edge_score=round(h_edge_score, 2),
        corner_score=round(h_corner_score, 2),
        surface_score=round(h_surface_score, 2),
        confidence=round(conf, 4),
        weights_json=weights_json,
        metrics_json=metrics_json
    )
