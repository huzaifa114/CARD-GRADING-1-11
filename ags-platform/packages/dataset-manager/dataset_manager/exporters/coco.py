"""COCO format annotation exporter.

Exports bounding box annotations in MS COCO JSON format:
  {
    "info": {...},
    "categories": [{"id": 1, "name": "scratch"}, ...],
    "images":     [{"id": 1, "file_name": "scan_id.jpg", "width": W, "height": H}],
    "annotations": [{"id": 1, "image_id": 1, "category_id": 1,
                     "bbox": [x, y, w, h], "area": w*h, "iscrowd": 0}]
  }

COCO bbox format: [x_min, y_min, width, height] (absolute pixels).

No AI inference is triggered. This exports existing annotations only.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class CocoExportResult:
    """Result of COCO format export.

    Attributes:
        coco_json:     Complete COCO JSON as a Python dict (serializable).
        json_str:      JSON string representation.
        image_count:   Number of images in the export.
        annotation_count: Number of bounding box annotations.
        category_count: Number of defect categories.
        skipped:       Number of samples skipped (no annotations).
        errors:        List of error descriptions.
    """

    coco_json: dict[str, Any]
    json_str: str
    image_count: int
    annotation_count: int
    category_count: int
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


class CocoExporter:
    """Export annotations to MS COCO JSON format.

    Usage:
        exporter = CocoExporter(class_names=["scratch", "dent", "crease"])
        result = exporter.export(samples)
        # Write result.json_str to S3 as annotations.json
    """

    def __init__(self, class_names: list[str], dataset_name: str = "AGS Dataset") -> None:
        self.class_names = class_names
        self.dataset_name = dataset_name
        self._class_index: dict[str, int] = {
            name: idx + 1 for idx, name in enumerate(class_names)
        }  # COCO category IDs start at 1

    def export(self, samples: list[dict[str, Any]]) -> CocoExportResult:
        """Export annotated samples to COCO format.

        Args:
            samples: List of dicts with keys:
                - scan_id:      str
                - img_width:    int
                - img_height:   int
                - annotations:  list of dicts:
                    - class_name: str
                    - bbox_x, bbox_y, bbox_w, bbox_h: int (absolute pixels)

        Returns:
            CocoExportResult with complete COCO JSON structure.
        """
        categories = self._build_categories()
        images: list[dict[str, Any]] = []
        annotations: list[dict[str, Any]] = []
        errors: list[str] = []
        skipped = 0
        ann_id = 1

        for img_id, sample in enumerate(samples, start=1):
            scan_id = sample.get("scan_id", f"unknown_{img_id}")
            img_width = sample.get("img_width", 0)
            img_height = sample.get("img_height", 0)
            sample_annotations = sample.get("annotations", [])

            if not sample_annotations:
                skipped += 1
                continue

            images.append({
                "id": img_id,
                "file_name": f"{scan_id}.jpg",
                "width": img_width,
                "height": img_height,
            })

            for ann in sample_annotations:
                class_name = ann.get("class_name", "")
                category_id = self._class_index.get(class_name)
                if category_id is None:
                    errors.append(
                        f"scan {scan_id}: unknown class '{class_name}' — skipping annotation."
                    )
                    continue

                try:
                    x = int(ann["bbox_x"])
                    y = int(ann["bbox_y"])
                    w = int(ann["bbox_w"])
                    h = int(ann["bbox_h"])
                    area = w * h

                    annotations.append({
                        "id": ann_id,
                        "image_id": img_id,
                        "category_id": category_id,
                        "bbox": [x, y, w, h],
                        "area": area,
                        "iscrowd": 0,
                        "segmentation": [],
                    })
                    ann_id += 1
                except (KeyError, ValueError) as exc:
                    errors.append(f"scan {scan_id}: annotation error — {exc}")

        coco_json: dict[str, Any] = {
            "info": {
                "description": self.dataset_name,
                "version": "1.0",
                "year": datetime.now(timezone.utc).year,
                "contributor": "AGS Platform — dataset_manager",
                "date_created": datetime.now(timezone.utc).isoformat(),
            },
            "licenses": [],
            "categories": categories,
            "images": images,
            "annotations": annotations,
        }
        json_str = json.dumps(coco_json, indent=2)

        return CocoExportResult(
            coco_json=coco_json,
            json_str=json_str,
            image_count=len(images),
            annotation_count=len(annotations),
            category_count=len(categories),
            skipped=skipped,
            errors=errors,
        )

    def _build_categories(self) -> list[dict[str, Any]]:
        """Build COCO categories list from class names."""
        return [
            {"id": idx + 1, "name": name, "supercategory": "defect"}
            for idx, name in enumerate(self.class_names)
        ]
