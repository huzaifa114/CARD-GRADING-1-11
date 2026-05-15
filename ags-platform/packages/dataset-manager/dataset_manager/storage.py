"""Canonical S3 path conventions for all AGS dataset artifacts.

All paths are deterministic given org_id and dataset_id / scan_id,
ensuring consistent storage layout across services.

Bucket layout:
  ags-raw-scans/              — original uploaded card scans
  ags-aligned-scans/          — aligned scan outputs from scan-worker
  ags-datasets/               — all training dataset artifacts
    raw/{org_id}/{dataset_id}/
    aligned/{org_id}/{dataset_id}/
    crops/{org_id}/{dataset_id}/defect-crops/
    annotations/{org_id}/{dataset_id}/
    heatmaps/{org_id}/{dataset_id}/
    inference/{org_id}/{scan_id}/
  ags-models/                 — model weight archives
  ags-mlflow-artifacts/       — MLflow experiment artifacts
  ags-heatmaps/               — heatmap images (future production viz)
  ags-inference-outputs/      — raw inference result blobs
"""
from __future__ import annotations

from dataclasses import dataclass

# ── Bucket names ──────────────────────────────────────────────────────────────

BUCKET_RAW_SCANS = "ags-raw-scans"
BUCKET_ALIGNED_SCANS = "ags-aligned-scans"
BUCKET_DATASETS = "ags-datasets"
BUCKET_MODELS = "ags-models"
BUCKET_MLFLOW_ARTIFACTS = "ags-mlflow-artifacts"
BUCKET_HEATMAPS = "ags-heatmaps"
BUCKET_INFERENCE_OUTPUTS = "ags-inference-outputs"

ALL_BUCKETS: list[str] = [
    BUCKET_RAW_SCANS,
    BUCKET_ALIGNED_SCANS,
    BUCKET_DATASETS,
    BUCKET_MODELS,
    BUCKET_MLFLOW_ARTIFACTS,
    BUCKET_HEATMAPS,
    BUCKET_INFERENCE_OUTPUTS,
]


@dataclass(frozen=True)
class DatasetPaths:
    """Generates all canonical S3 paths for a dataset within an org.

    Usage:
        paths = DatasetPaths(org_id="abc", dataset_id="xyz")
        raw_prefix = paths.raw_prefix       # ags-datasets/raw/abc/xyz/
        annot_prefix = paths.annotations_prefix
    """

    org_id: str
    dataset_id: str

    @property
    def _base(self) -> str:
        return f"{BUCKET_DATASETS}/{self.org_id}/{self.dataset_id}"

    @property
    def raw_prefix(self) -> str:
        """Prefix for raw scan images in dataset."""
        return f"{self._base}/raw/"

    @property
    def aligned_prefix(self) -> str:
        """Prefix for aligned scan images in dataset."""
        return f"{self._base}/aligned/"

    @property
    def defect_crops_prefix(self) -> str:
        """Prefix for defect crop images."""
        return f"{self._base}/crops/defect-crops/"

    @property
    def annotations_prefix(self) -> str:
        """Prefix for annotation files (YOLO / COCO)."""
        return f"{self._base}/annotations/"

    @property
    def heatmaps_prefix(self) -> str:
        """Prefix for heatmap overlays (future use)."""
        return f"{self._base}/heatmaps/"

    def inference_prefix(self, scan_id: str) -> str:
        """Prefix for per-scan inference outputs."""
        return f"{BUCKET_INFERENCE_OUTPUTS}/{self.org_id}/{scan_id}/"

    def raw_image_key(self, scan_id: str, ext: str = "jpg") -> str:
        """Full S3 key for a raw image."""
        return f"{self.raw_prefix}{scan_id}.{ext}"

    def aligned_image_key(self, scan_id: str, ext: str = "jpg") -> str:
        """Full S3 key for an aligned image."""
        return f"{self.aligned_prefix}{scan_id}.{ext}"

    def annotation_key(self, scan_id: str, fmt: str = "yolo") -> str:
        """Full S3 key for an annotation file.

        Args:
            scan_id: Source scan identifier.
            fmt: 'yolo' (produces .txt) or 'coco' (produces .json)
        """
        ext = "txt" if fmt == "yolo" else "json"
        return f"{self.annotations_prefix}{fmt}/{scan_id}.{ext}"

    def model_weights_key(self, model_name: str, version: str) -> str:
        """Full S3 key for model weight archive."""
        return f"{BUCKET_MODELS}/{model_name}/{version}/weights.pt"
