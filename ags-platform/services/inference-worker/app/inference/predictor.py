from __future__ import annotations

import io
import time
from abc import ABC, abstractmethod

from PIL import Image

from app.inference.class_mapping import get_defect_type
from app.inference.loader import ModelLoader, YOLOLoader
from app.inference.schema import BoundingBox, DetectionClass, PredictionResult


class Predictor(ABC):
    """Abstract base class for AI model predictors."""

    def __init__(self, loader: ModelLoader) -> None:
        self._loader = loader

    @abstractmethod
    def predict(self, image_bytes: bytes, scan_id: str, conf_threshold: float = 0.25, iou_threshold: float = 0.45) -> PredictionResult:
        """Run inference on raw image bytes."""

    @property
    def loader(self) -> ModelLoader:
        """Return the underlying model loader."""
        return self._loader


class YOLOPredictor(Predictor):
    """Concrete predictor for YOLO models."""

    def __init__(self, loader: YOLOLoader) -> None:
        super().__init__(loader)

    def predict(self, image_bytes: bytes, scan_id: str, conf_threshold: float = 0.25, iou_threshold: float = 0.45) -> PredictionResult:
        if not self.loader.is_loaded:
            raise RuntimeError("YOLO model is not loaded.")

        # 1. Load image
        img = Image.open(io.BytesIO(image_bytes))
        
        start_time = time.time()
        
        # 2. Run inference
        # Using the underlying ultralytics model
        results = self.loader.model.predict(
            source=img,
            conf=conf_threshold,
            iou=iou_threshold,
            verbose=False
        )
        
        end_time = time.time()
        inference_time_ms = (end_time - start_time) * 1000

        # 3. Parse results
        detections = []
        # YOLO returns a list of Results objects
        for r in results:
            boxes = r.boxes
            for box in boxes:
                # Get class name
                cls_id = int(box.cls[0])
                class_name = self.loader.model.names[cls_id]
                
                # Get confidence
                conf = float(box.conf[0])
                
                # Get bounding box (x1, y1, x2, y2)
                xyxy = box.xyxy[0].tolist()
                x, y, x2, y2 = map(int, xyxy)
                width = x2 - x
                height = y2 - y
                
                detections.append(DetectionClass(
                    class_name=class_name,
                    defect_type=get_defect_type(class_name),
                    confidence=conf,
                    bbox=BoundingBox(
                        x=x,
                        y=y,
                        width=width,
                        height=height
                    )
                ))

        return PredictionResult(
            scan_id=scan_id,
            model_version=getattr(self.loader, "_weights_path", "unknown"),
            detections=detections,
            inference_time_ms=inference_time_ms,
            is_ai_graded=True  # Phase 6+: This indicates AI was successfully used
        )
