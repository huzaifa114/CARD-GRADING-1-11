"""
Integration tests for scan_worker.tasks.process_scan.
All external dependencies (DB, S3, Redis) are mocked.
"""
from __future__ import annotations

import json
import uuid
import numpy as np
import cv2
from unittest.mock import MagicMock, patch
from shared_schemas import ScanStatus, JobStatus

# ── Shared test fixtures ───────────────────────────────────────

SCAN_ID = str(uuid.uuid4())
ORG_ID = str(uuid.uuid4())


def _make_jpeg_bytes() -> bytes:
    img = np.full((700, 500, 3), 180, dtype=np.uint8)
    _, buf = cv2.imencode(".jpg", img)
    return bytes(buf)


# Configure celery for testing
from app.celery_app import celery
celery.conf.update(
    task_always_eager=True,
    task_eager_propagates=True,
)


# ── Tests ──────────────────────────────────────────────────────

class TestProcessScanSuccess:
    """Full successful run — S3 returns a valid JPEG."""

    def test_returns_completed(self) -> None:
        jpeg = _make_jpeg_bytes()

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis"),
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.pipeline.preprocess.upload_to_s3") as mock_upload,
            patch("app.tasks._engine"),
            patch("app.tasks.celery.send_task") as mock_send_task,
        ):
            # DB mock — return raw_s3_uri row
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            # Setup mock scan and job
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session_ctx.return_value = mock_session

            # S3 mock — return valid JPEG for download, noop for upload
            mock_download.return_value = jpeg
            mock_upload.return_value = "s3://mock-bucket/mock-key"

            from app.tasks import process_scan
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.COMPLETED
        assert mock_send_task.called

    def test_sse_events_published(self) -> None:
        jpeg = _make_jpeg_bytes()

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis") as mock_redis,
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.pipeline.preprocess.upload_to_s3") as mock_upload,
            patch("app.tasks._engine"),
            patch("app.tasks.celery.send_task"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session_ctx.return_value = mock_session

            mock_download.return_value = jpeg
            mock_upload.return_value = "s3://mock-bucket/mock-key"

            from app.tasks import process_scan
            process_scan.apply(args=[SCAN_ID, ORG_ID])

        published_channels = [c[0][0] for c in mock_redis.publish.call_args_list]
        expected_channel = f"scan:{SCAN_ID}:updates"
        assert any(expected_channel in ch for ch in published_channels)

    def test_grading_result_is_not_ai_graded(self) -> None:
        jpeg = _make_jpeg_bytes()
        added_objects: list[object] = []

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis"),
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.pipeline.preprocess.upload_to_s3") as mock_upload,
            patch("app.tasks._engine"),
            patch("app.tasks.celery.send_task"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session.add.side_effect = added_objects.append
            mock_session_ctx.return_value = mock_session

            mock_download.return_value = jpeg
            mock_upload.return_value = "s3://mock-bucket/mock-key"

            from app.tasks import process_scan
            from db_core.models.scan import GradingResult
            process_scan.apply(args=[SCAN_ID, ORG_ID])

        grading_results = [o for o in added_objects if isinstance(o, GradingResult)]
        assert len(grading_results) >= 1
        for gr in grading_results:
            assert gr.is_ai_graded is False


class TestProcessScanMissingS3Object:
    def test_scan_marked_failed_on_missing_s3(self) -> None:
        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis") as mock_redis,
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.tasks._engine"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                "s3://ags-raw-scans/raw/missing/image.jpg",
                "queued",
            )
            mock_session_ctx.return_value = mock_session

            mock_download.side_effect = FileNotFoundError("S3 Key not found")

            from app.tasks import process_scan
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.FAILED


class TestProcessScanCorruptImage:
    def test_corrupt_image_fails_gracefully(self) -> None:
        corrupt_bytes = b"\xff\xd8" + b"\x00" * 100

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis") as mock_redis,
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.tasks._engine"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session_ctx.return_value = mock_session

            mock_download.return_value = corrupt_bytes

            from app.tasks import process_scan
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.FAILED


class TestProcessScanScanNotFound:
    def test_scan_not_found_fails(self) -> None:
        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis"),
            patch("app.tasks._engine"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            mock_session.execute.return_value.one_or_none.return_value = None
            mock_session_ctx.return_value = mock_session

            from app.tasks import process_scan
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.FAILED


class TestPhase5DatasetLineage:
    def test_dataset_sample_written_on_success(self) -> None:
        jpeg = _make_jpeg_bytes()
        added_objects: list[object] = []

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis"),
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.pipeline.preprocess.upload_to_s3") as mock_upload,
            patch("app.tasks._engine"),
            patch("app.tasks.celery.send_task"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session.add.side_effect = added_objects.append
            mock_session_ctx.return_value = mock_session

            mock_download.return_value = jpeg
            mock_upload.return_value = "s3://mock-bucket/mock-key"

            from app.tasks import process_scan
            from db_core.models.mlops import DatasetSample
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.COMPLETED

        dataset_samples = [o for o in added_objects if isinstance(o, DatasetSample)]
        assert len(dataset_samples) >= 1

    def test_dataset_sample_not_written_on_failure(self) -> None:
        added_objects: list[object] = []

        with (
            patch("app.tasks._session_factory"),
            patch("app.tasks.sync_tenant_session") as mock_session_ctx,
            patch("app.tasks._redis"),
            patch("app.pipeline.preprocess.download_from_s3") as mock_download,
            patch("app.tasks._engine"),
        ):
            mock_session = MagicMock()
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            
            mock_scan = MagicMock()
            mock_scan.status = "queued"
            mock_session.get.return_value = mock_scan
            
            mock_session.execute.return_value.one_or_none.return_value = (
                f"s3://ags-raw-scans/raw/{SCAN_ID}/image.jpg",
                "queued",
            )
            mock_session.add.side_effect = added_objects.append
            mock_session_ctx.return_value = mock_session

            mock_download.side_effect = ValueError("S3 error")

            from app.tasks import process_scan
            from db_core.models.mlops import DatasetSample
            result = process_scan.apply(args=[SCAN_ID, ORG_ID]).result

        assert result["status"] == ScanStatus.FAILED
        dataset_samples = [o for o in added_objects if isinstance(o, DatasetSample)]
        assert len(dataset_samples) == 0
