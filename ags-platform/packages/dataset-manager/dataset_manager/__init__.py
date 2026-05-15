"""AGS Dataset Manager — lineage, QA, annotation export utilities.

This package provides:
  - S3 storage path conventions for all dataset artifacts
  - Dataset version tracking and lineage construction
  - Image quality assurance (corruption, duplicates, resolution)
  - Metadata consistency validation
  - YOLO and COCO annotation export utilities

AI grading is NOT enabled — this package supports data preparation only.
"""
from dataset_manager.lineage import LineageRecord, build_lineage_record
from dataset_manager.storage import DatasetPaths
from dataset_manager.versioning import DatasetVersion

__all__ = [
    "DatasetPaths",
    "DatasetVersion",
    "LineageRecord",
    "build_lineage_record",
]
