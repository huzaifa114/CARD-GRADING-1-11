from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Optional

import torch
from ultralytics import YOLO


class ModelLoader(ABC):
    """Abstract base class for AI model loaders."""

    @abstractmethod
    def load(self, weights_path: str) -> None:
        """Load model weights from a local file path."""

    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        """Return True if a model is currently loaded in memory."""

    @abstractmethod
    def unload(self) -> None:
        """Release model from memory."""

    @abstractmethod
    def framework(self) -> str:
        """Return the framework identifier string."""


class YOLOLoader(ModelLoader):
    """Concrete loader for YOLO models using ultralytics."""

    def __init__(self) -> None:
        self._model: Optional[YOLO] = None
        self._weights_path: Optional[str] = None

    def load(self, weights_path: str) -> None:
        if not os.path.exists(weights_path):
            raise FileNotFoundError(f"Model weights not found at: {weights_path}")
        
        # Singleton-ish check: if same path is already loaded, skip
        if self._model and self._weights_path == weights_path:
            return

        try:
            self._model = YOLO(weights_path)
            self._weights_path = weights_path
            
            # Detect device
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self._model.to(device)
            
            # Warmup
            self.warmup()
        except Exception as e:
            raise RuntimeError(f"Failed to load YOLO model from {weights_path}: {e}") from e

    def warmup(self) -> None:
        """Run a dummy inference to initialize the model on the device."""
        if not self._model:
            return
        # Create a dummy black image
        import numpy as np
        dummy_img = np.zeros((640, 640, 3), dtype=np.uint8)
        self._model.predict(dummy_img, verbose=False)

    @property
    def device(self) -> str:
        return "cuda" if torch.cuda.is_available() else "cpu"

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def unload(self) -> None:
        self._model = None
        self._weights_path = None

    def framework(self) -> str:
        return "yolo"

    @property
    def model(self) -> YOLO:
        if not self._model:
            raise RuntimeError("Model not loaded. Call load() first.")
        return self._model
