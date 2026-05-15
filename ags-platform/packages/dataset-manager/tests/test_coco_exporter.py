"""Tests for dataset_manager.exporters.coco module."""
from __future__ import annotations

import json
from typing import Any

from dataset_manager.exporters.coco import CocoExporter


def _make_sample(scan_id: str = "scan-001", class_name: str = "scratch") -> dict[str, Any]:
    return {
        "scan_id": scan_id,
        "img_width": 500,
        "img_height": 700,
        "annotations": [
            {
                "class_name": class_name,
                "bbox_x": 100,
                "bbox_y": 50,
                "bbox_w": 200,
                "bbox_h": 80,
            }
        ],
    }


class TestCocoExporter:
    def test_basic_export_structure(self) -> None:
        exporter = CocoExporter(class_names=["scratch", "dent"])
        result = exporter.export([_make_sample()])

        coco = result.coco_json
        assert "info" in coco
        assert "categories" in coco
        assert "images" in coco
        assert "annotations" in coco

    def test_categories_built_correctly(self) -> None:
        class_names = ["scratch", "dent", "crease"]
        exporter = CocoExporter(class_names=class_names)
        result = exporter.export([])

        cats = result.coco_json["categories"]
        assert len(cats) == 3
        assert cats[0]["id"] == 1  # COCO IDs start at 1
        assert cats[0]["name"] == "scratch"
        assert cats[0]["supercategory"] == "defect"

    def test_image_entry_created(self) -> None:
        exporter = CocoExporter(class_names=["scratch"])
        result = exporter.export([_make_sample("scan-001")])

        images = result.coco_json["images"]
        assert len(images) == 1
        assert images[0]["file_name"] == "scan-001.jpg"
        assert images[0]["width"] == 500
        assert images[0]["height"] == 700

    def test_annotation_entry_created(self) -> None:
        exporter = CocoExporter(class_names=["scratch"])
        result = exporter.export([_make_sample("scan-001", "scratch")])

        anns = result.coco_json["annotations"]
        assert len(anns) == 1
        ann = anns[0]
        assert ann["category_id"] == 1  # "scratch" is category 1
        assert ann["bbox"] == [100, 50, 200, 80]
        assert ann["area"] == 200 * 80
        assert ann["iscrowd"] == 0

    def test_unknown_class_generates_error(self) -> None:
        exporter = CocoExporter(class_names=["scratch"])
        sample = {
            "scan_id": "scan-001",
            "img_width": 500,
            "img_height": 700,
            "annotations": [{"class_name": "unknown", "bbox_x": 0, "bbox_y": 0, "bbox_w": 10, "bbox_h": 10}],
        }
        result = exporter.export([sample])

        assert len(result.errors) > 0
        assert "unknown" in result.errors[0]

    def test_empty_annotations_skipped(self) -> None:
        exporter = CocoExporter(class_names=["scratch"])
        sample = {"scan_id": "scan-empty", "img_width": 500, "img_height": 700, "annotations": []}
        result = exporter.export([sample])

        assert result.skipped == 1
        assert result.image_count == 0

    def test_json_str_is_valid_json(self) -> None:
        exporter = CocoExporter(class_names=["scratch", "dent"])
        result = exporter.export([_make_sample()])

        parsed = json.loads(result.json_str)
        assert isinstance(parsed, dict)
        assert "annotations" in parsed

    def test_multiple_images(self) -> None:
        exporter = CocoExporter(class_names=["scratch", "dent"])
        samples = [_make_sample("scan-001", "scratch"), _make_sample("scan-002", "dent")]
        result = exporter.export(samples)

        assert result.image_count == 2
        assert result.annotation_count == 2
        # Image IDs should be sequential
        image_ids = [img["id"] for img in result.coco_json["images"]]
        assert image_ids == [1, 2]

    def test_annotation_ids_sequential(self) -> None:
        exporter = CocoExporter(class_names=["scratch"])
        samples = [_make_sample("scan-001"), _make_sample("scan-002")]
        result = exporter.export(samples)

        ann_ids = [a["id"] for a in result.coco_json["annotations"]]
        assert ann_ids == [1, 2]

    def test_info_block_has_required_fields(self) -> None:
        exporter = CocoExporter(class_names=["scratch"], dataset_name="Test Dataset")
        result = exporter.export([])

        info = result.coco_json["info"]
        assert "description" in info
        assert "version" in info
        assert "year" in info
        assert info["description"] == "Test Dataset"
