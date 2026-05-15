"""Inference sub-package — model abstraction layer.

Phase 5: All classes are abstract scaffolding only.
No models are loaded. No inference is executed.
Concrete implementations (YOLOLoader, etc.) are Phase 6+ work.
"""
from app.inference.loader import ModelLoader
from app.inference.predictor import Predictor
from app.inference.schema import BoundingBox, DetectionClass, PredictionResult

__all__ = [
    "ModelLoader",
    "Predictor",
    "BoundingBox",
    "DetectionClass",
    "PredictionResult",
]
