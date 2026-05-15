from __future__ import annotations

from db_core.models.mlops import DatasetSample
from db_core.models.scan import GradingResult, Scan


def test_models_importable():
    """Verify all Phase 5 models are importable and registered in metadata."""
    from db_core.base import Base

    tables = Base.metadata.tables.keys()
    assert "dataset_samples" in tables
    assert "inference_jobs" in tables
    assert "heatmap_metadata" in tables
    assert "datasets" in tables
    assert "model_registry" in tables
    assert "training_runs" in tables


def test_grading_result_is_ai_graded_default():
    """Verify is_ai_graded has a default value of False in the schema."""
    # We check the default value of the column in the table definition
    col = GradingResult.__table__.columns.is_ai_graded
    # For SQLAlchemy 2.0+ mapped_column, default is stored in col.default
    assert col.default.arg is False


def test_dataset_sample_fields():
    """Verify DatasetSample has required Phase 5 lineage fields."""
    sample = DatasetSample(
        raw_s3_uri="s3://bucket/raw.jpg",
        aligned_s3_uri="s3://bucket/aligned.jpg",
        duplicate_hash="sha256hash",
        grading_ver="1.0.0",
        preprocessing_ver="1.0.0",
        metadata_json={"is_ai_graded": False},
    )
    assert sample.raw_s3_uri == "s3://bucket/raw.jpg"
    assert sample.duplicate_hash == "sha256hash"
    assert sample.metadata_json["is_ai_graded"] is False


def test_scan_relationships_exist():
    """Verify Scan relationships to new MLOps tables are configured."""
    scan = Scan()
    # These should be initialized as empty lists or None
    assert hasattr(scan, "heatmaps")
    assert hasattr(scan, "inference_jobs")
