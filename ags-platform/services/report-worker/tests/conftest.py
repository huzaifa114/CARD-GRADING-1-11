from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def mock_settings():
    settings = MagicMock()
    settings.DATABASE_URL = "postgresql://test:test@localhost/test"
    settings.S3_ENDPOINT_URL = "http://localhost:9000"
    settings.S3_ACCESS_KEY = "test"
    settings.S3_SECRET_KEY = "test"
    settings.S3_USE_SSL = "false"
    settings.NESTJS_CALLBACK_URL = "http://localhost:3000/callback"
    settings.INTERNAL_SERVICE_SECRET = "test_secret"
    return settings


@pytest.fixture
def mock_db_session():
    session = MagicMock()
    session.execute.return_value = MagicMock()
    return session


@pytest.fixture
def mock_storage():
    storage = MagicMock()
    storage.upload_file = AsyncMock(return_value="s3://bucket/key")
    storage.download_file_raw = AsyncMock(return_value=b"fake-image")
    storage.parse_s3_uri.return_value = ("bucket", "key")
    return storage


@pytest.fixture
def mock_pdf_engine():
    engine = MagicMock()
    engine.render_to_pdf.return_value = b"fake-pdf"
    engine.generate_verification_code.return_value = "VCODE"
    return engine


@pytest.fixture
def mock_overlay_engine():
    engine = MagicMock()
    engine.generate_defect_overlay.return_value = b"fake-overlay"
    return engine
