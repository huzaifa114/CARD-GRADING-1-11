from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GradingProfile:
    name: str
    # Component weights
    w_centering: float = 0.25
    w_edges: float = 0.30
    w_corners: float = 0.30
    w_surface: float = 0.15
    
    # AI Penalty scaling
    ai_penalty_scale: float = 1.0
    
    # Max grade caps (PSA-style)
    # If a defect category score is below threshold, cap the final grade
    caps: dict[str, dict[str, float]] = field(default_factory=lambda: {
        "edge": {"threshold": 5.0, "max_grade": 6.0},
        "corner": {"threshold": 5.0, "max_grade": 6.0},
        "surface": {"threshold": 4.0, "max_grade": 5.0},
    })
    
    # AI Confidence threshold for auto-grading
    auto_grade_min_confidence: float = 0.85

PROFILES: dict[str, GradingProfile] = {
    "psa_strict": GradingProfile(
        name="psa_strict",
        w_centering=0.20,
        w_edges=0.35,
        w_corners=0.35,
        w_surface=0.10,
        ai_penalty_scale=1.5,
        caps={
            "edge": {"threshold": 7.0, "max_grade": 8.0},
            "corner": {"threshold": 7.0, "max_grade": 8.0},
            "surface": {"threshold": 6.0, "max_grade": 7.0},
        }
    ),
    "balanced": GradingProfile(
        name="balanced",
        w_centering=0.25,
        w_edges=0.30,
        w_corners=0.30,
        w_surface=0.15,
        ai_penalty_scale=1.0,
    ),
    "lenient": GradingProfile(
        name="lenient",
        w_centering=0.30,
        w_edges=0.25,
        w_corners=0.25,
        w_surface=0.20,
        ai_penalty_scale=0.5,
        caps={}
    )
}

def get_profile(name: str) -> GradingProfile:
    return PROFILES.get(name, PROFILES["balanced"])
