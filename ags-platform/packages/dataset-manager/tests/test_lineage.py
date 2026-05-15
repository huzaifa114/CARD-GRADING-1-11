"""Tests for dataset_manager lineage and versioning modules."""
from __future__ import annotations

import uuid

from dataset_manager.lineage import build_lineage_record
from dataset_manager.versioning import (
    compute_dataset_hash,
    compute_image_hash,
    make_version_tag,
)


class TestComputeImageHash:
    def test_returns_64_char_sha256(self) -> None:
        result = compute_image_hash(b"test image")
        assert len(result) == 64

    def test_deterministic(self) -> None:
        data = b"same bytes"
        assert compute_image_hash(data) == compute_image_hash(data)

    def test_different_bytes_different_hash(self) -> None:
        assert compute_image_hash(b"abc") != compute_image_hash(b"def")


class TestComputeDatasetHash:
    def test_order_independent(self) -> None:
        uris = ["s3://bucket/a.jpg", "s3://bucket/b.jpg", "s3://bucket/c.jpg"]
        h1 = compute_dataset_hash(uris)
        h2 = compute_dataset_hash(list(reversed(uris)))
        assert h1 == h2  # Sorted before hashing

    def test_different_contents_different_hash(self) -> None:
        h1 = compute_dataset_hash(["s3://bucket/a.jpg"])
        h2 = compute_dataset_hash(["s3://bucket/b.jpg"])
        assert h1 != h2

    def test_empty_list_produces_hash(self) -> None:
        result = compute_dataset_hash([])
        assert len(result) == 64


class TestMakeVersionTag:
    def test_default_version(self) -> None:
        assert make_version_tag() == "v1.0.0"

    def test_custom_version(self) -> None:
        assert make_version_tag(2, 3, 4) == "v2.3.4"

    def test_starts_with_v(self) -> None:
        assert make_version_tag(1, 0, 0).startswith("v")


class TestBuildLineageRecord:
    def _valid_jpeg_bytes(self) -> bytes:
        import cv2
        import numpy as np
        img = np.full((700, 500, 3), 128, dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", img)
        return bytes(buf)

    def test_builds_record_correctly(self) -> None:
        scan_id = uuid.uuid4()
        org_id = uuid.uuid4()
        img_bytes = self._valid_jpeg_bytes()

        record = build_lineage_record(
            scan_id=scan_id,
            org_id=org_id,
            raw_s3_uri="s3://ags-raw-scans/raw/scan-001/image.jpg",
            aligned_s3_uri="s3://ags-aligned-scans/aligned/scan-001/aligned.jpg",
            grading_ver="rule-based-v1",
            preprocessing_ver="rule-based-v1",
            image_bytes=img_bytes,
        )

        assert record.scan_id == scan_id
        assert record.org_id == org_id
        assert record.grading_ver == "rule-based-v1"
        assert len(record.duplicate_hash) == 64
        assert record.qa_status == "pending"

    def test_duplicate_hash_based_on_image(self) -> None:
        img_bytes = self._valid_jpeg_bytes()
        scan_id = uuid.uuid4()
        org_id = uuid.uuid4()

        r1 = build_lineage_record(
            scan_id=scan_id, org_id=org_id,
            raw_s3_uri="s3://bucket/a.jpg",
            aligned_s3_uri="s3://bucket/aligned/a.jpg",
            grading_ver="v1", preprocessing_ver="v1",
            image_bytes=img_bytes,
        )
        r2 = build_lineage_record(
            scan_id=uuid.uuid4(), org_id=org_id,
            raw_s3_uri="s3://bucket/b.jpg",
            aligned_s3_uri="s3://bucket/aligned/b.jpg",
            grading_ver="v1", preprocessing_ver="v1",
            image_bytes=img_bytes,  # Same bytes → same hash
        )
        assert r1.duplicate_hash == r2.duplicate_hash

    def test_to_dict_serializable(self) -> None:
        img_bytes = self._valid_jpeg_bytes()
        record = build_lineage_record(
            scan_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            raw_s3_uri="s3://bucket/img.jpg",
            aligned_s3_uri="s3://bucket/aligned.jpg",
            grading_ver="v1",
            preprocessing_ver="v1",
            image_bytes=img_bytes,
        )
        d = record.to_dict()
        assert "scan_id" in d
        assert "org_id" in d
        assert "duplicate_hash" in d
        assert isinstance(d["scan_id"], str)

    def test_extra_metadata_stored(self) -> None:
        img_bytes = self._valid_jpeg_bytes()
        record = build_lineage_record(
            scan_id=uuid.uuid4(),
            org_id=uuid.uuid4(),
            raw_s3_uri="s3://bucket/img.jpg",
            aligned_s3_uri="s3://bucket/aligned.jpg",
            grading_ver="v1",
            preprocessing_ver="v1",
            image_bytes=img_bytes,
            extra_metadata={"final_grade": 8.5},
        )
        assert record.metadata["final_grade"] == 8.5
