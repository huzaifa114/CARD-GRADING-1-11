import os
import uuid
from unittest.mock import MagicMock, patch

import pytest

# Set env vars before importing watcher
os.environ["WATCHER_INCOMING_DIR"] = "/tmp/incoming"
os.environ["WATCHER_ARCHIVE_DIR"] = "/tmp/archive"
os.environ["WATCHER_FAILED_DIR"] = "/tmp/failed"
os.environ["DATABASE_URL"] = "postgresql+psycopg2://test:test@localhost:5432/test"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"

from app.watcher import ScanEventHandler, parse_metadata, wait_for_stability


@pytest.fixture
def temp_dirs(tmp_path):
    incoming = tmp_path / "incoming"
    archive = tmp_path / "archive"
    failed = tmp_path / "failed"
    incoming.mkdir()
    archive.mkdir()
    failed.mkdir()
    
    with patch("app.watcher.INCOMING_DIR", str(incoming)), \
         patch("app.watcher.ARCHIVE_DIR", str(archive)), \
         patch("app.watcher.FAILED_DIR", str(failed)):
        yield incoming, archive, failed

@pytest.fixture
def mock_db_session():
    with patch("app.watcher.sync_tenant_session") as mock_session:
        session_instance = MagicMock()
        mock_session.return_value.__enter__.return_value = session_instance
        yield session_instance

@pytest.fixture
def mock_celery():
    with patch("app.watcher.celery_app.send_task") as mock_send:
        yield mock_send

@pytest.fixture
def mock_s3():
    with patch("app.watcher.s3_client") as mock_client:
        yield mock_client

def test_wait_for_stability(tmp_path):
    f = tmp_path / "test.jpg"
    f.write_bytes(b"data")
    assert wait_for_stability(f, wait_time=0.01)

def test_metadata_missing(tmp_path):
    status, data = parse_metadata("mock_card", tmp_path)
    assert status == "missing"
    assert data == {}

def test_metadata_json(tmp_path):
    f = tmp_path / "mock_card.json"
    f.write_text('{"key": "value"}')
    status, data = parse_metadata("mock_card", tmp_path)
    assert status == "present"
    assert data == {"key": "value"}

def test_process_file_success(temp_dirs, mock_db_session, mock_celery, mock_s3):
    incoming, archive, failed = temp_dirs
    org_id = uuid.uuid4()
    org_dir = incoming / str(org_id)
    org_dir.mkdir()
    
    img_file = org_dir / "card1.jpg"
    img_file.write_bytes(b"image data")
    
    meta_file = org_dir / "card1.json"
    meta_file.write_text('{"player": "Test"}')
    
    # Mock duplicate check to return None (no duplicate)
    mock_db_session.execute.return_value.scalar_one_or_none.return_value = None
    
    handler = ScanEventHandler()
    
    with patch("app.watcher.wait_for_stability", return_value=True):
        handler.process_file(str(img_file))
    
    # Verify S3 upload
    mock_s3.upload_file.assert_called_once()
    kwargs = mock_s3.upload_file.call_args[1]
    assert kwargs["Bucket"] == "ags-raw-scans"
    assert "card1.jpg" in kwargs["Filename"]
    
    # Verify DB insertion
    mock_db_session.add.assert_called_once()
    added_scan = mock_db_session.add.call_args[0][0]
    assert added_scan.org_id == org_id
    assert added_scan.source == "keyence_export"
    assert added_scan.metadata_status == "present"
    assert added_scan.metadata_json == {"player": "Test"}
    
    # Verify Celery dispatch
    mock_celery.assert_called_once()
    assert mock_celery.call_args[0][0] == "scan_worker.tasks.process_scan"
    
    # Verify archive move
    archived_img = archive / str(org_id) / "card1.jpg"
    archived_meta = archive / str(org_id) / "card1.json"
    assert archived_img.exists()
    assert archived_meta.exists()
    assert not img_file.exists()

def test_process_file_duplicate(temp_dirs, mock_db_session, mock_celery, mock_s3):
    incoming, archive, failed = temp_dirs
    org_id = uuid.uuid4()
    org_dir = incoming / str(org_id)
    org_dir.mkdir()
    
    img_file = org_dir / "card2.jpg"
    img_file.write_bytes(b"duplicate data")
    
    # Mock duplicate check to return an existing record
    mock_db_session.execute.return_value.scalar_one_or_none.return_value = MagicMock()
    
    handler = ScanEventHandler()
    with patch("app.watcher.wait_for_stability", return_value=True):
        handler.process_file(str(img_file))
    
    # S3 should NOT be called
    mock_s3.put_object.assert_not_called()
    
    # Should move to archive directly
    archived_img = archive / str(org_id) / "card2.jpg"
    assert archived_img.exists()

def test_process_file_failure_moves_to_failed(temp_dirs, mock_db_session, mock_celery, mock_s3):
    incoming, archive, failed = temp_dirs
    org_id = uuid.uuid4()
    org_dir = incoming / str(org_id)
    org_dir.mkdir()
    
    img_file = org_dir / "card3.jpg"
    img_file.write_bytes(b"bad data")
    
    # Force an exception during processing
    mock_db_session.execute.side_effect = Exception("DB connection failed")
    
    handler = ScanEventHandler()
    with patch("app.watcher.wait_for_stability", return_value=True):
        handler.process_file(str(img_file))
    
    # Verify failed move
    failed_img = failed / str(org_id) / "processing_error" / "card3.jpg"
    assert failed_img.exists()
    assert not img_file.exists()
