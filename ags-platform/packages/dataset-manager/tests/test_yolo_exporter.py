"""Tests for dataset_manager.exporters.yolo module."""
from __future__ import annotations

from typing import Any

import pytest
from dataset_manager.exporters.yolo import BoundingBox, YoloExporter


def _make_sample(
    scan_id: str = "scan-001",
    class_name: str = "scratch",
    split: str = "train",
) -> dict[str, Any]:
    return {
        "scan_id": scan_id,
        "split": split,
        "annotations": [
            {
                "class_name": class_name,
                "bbox_x": 100,
                "bbox_y": 50,
                "bbox_w": 200,
                "bbox_h": 80,
                "img_width": 500,
                "img_height": 700,
            }
        ],
    }


class TestBoundingBox:
    def test_from_absolute_normalized(self) -> None:
        bbox = BoundingBox.from_absolute(
            class_id=0,
            x=100, y=50, w=200, h=80,
            img_width=500, img_height=700,
        )
        # x_center = (100 + 100) / 500 = 0.4
        assert abs(bbox.x_center - 0.4) < 1e-6
        # y_center = (50 + 40) / 700 ≈ 0.1286
        assert abs(bbox.y_center - (90 / 700)) < 1e-6
        assert abs(bbox.width - (200 / 500)) < 1e-6
        assert abs(bbox.height - (80 / 700)) < 1e-6

    def test_to_yolo_line_format(self) -> None:
        bbox = BoundingBox(class_id=1, x_center=0.5, y_center=0.5, width=0.2, height=0.3)
        line = bbox.to_yolo_line()
        parts = line.split()
        assert len(parts) == 5
        assert parts[0] == "1"
        assert float(parts[1]) == pytest.approx(0.5, abs=1e-5)

    def test_class_id_zero(self) -> None:
        bbox = BoundingBox(class_id=0, x_center=0.1, y_center=0.1, width=0.1, height=0.1)
        assert bbox.to_yolo_line().startswith("0 ")


class TestYoloExporter:
    def test_basic_export(self) -> None:
        exporter = YoloExporter(class_names=["scratch", "dent", "crease"])
        result = exporter.export([_make_sample("scan-001", "scratch")])

        assert result.sample_count == 1
        assert result.skipped == 0
        assert "scan-001" in result.label_files
        assert len(result.errors) == 0

    def test_label_file_has_correct_class_id(self) -> None:
        exporter = YoloExporter(class_names=["scratch", "dent"])
        result = exporter.export([_make_sample("scan-001", "dent")])

        label = result.label_files["scan-001"]
        class_id = int(label.split()[0])
        assert class_id == 1  # "dent" is index 1

    def test_unknown_class_generates_error(self) -> None:
        exporter = YoloExporter(class_names=["scratch"])
        sample = _make_sample("scan-001", "unknown_class")
        result = exporter.export([sample])

        assert len(result.errors) > 0
        assert "unknown_class" in result.errors[0]

    def test_empty_annotations_skipped(self) -> None:
        exporter = YoloExporter(class_names=["scratch"])
        sample = {"scan_id": "scan-empty", "annotations": [], "split": "train"}
        result = exporter.export([sample])

        assert result.skipped == 1
        assert result.sample_count == 0
        assert "scan-empty" not in result.label_files

    def test_data_yaml_contains_class_names(self) -> None:
        class_names = ["scratch", "dent", "crease"]
        exporter = YoloExporter(class_names=class_names)
        result = exporter.export([])

        yaml = result.data_yaml
        assert "nc: 3" in yaml
        for name in class_names:
            assert name in yaml

    def test_data_yaml_contains_split_paths(self) -> None:
        exporter = YoloExporter(class_names=["scratch"])
        result = exporter.export([])

        assert "train: images/train" in result.data_yaml
        assert "val: images/val" in result.data_yaml

    def test_multiple_samples(self) -> None:
        exporter = YoloExporter(class_names=["scratch", "dent"])
        samples = [
            _make_sample("scan-001", "scratch"),
            _make_sample("scan-002", "dent"),
        ]
        result = exporter.export(samples)

        assert result.sample_count == 2
        assert "scan-001" in result.label_files
        assert "scan-002" in result.label_files
