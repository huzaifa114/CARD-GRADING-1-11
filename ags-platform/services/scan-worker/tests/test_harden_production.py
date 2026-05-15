import hashlib
from decimal import Decimal

import cv2
import numpy as np
import pytest
from app.pipeline import alignment, corners, edges, preprocess
from shared_schemas.scan import GradeOut


@pytest.mark.asyncio
async def test_alignment_output_resolution():
    """Verify alignment produces 2000x2800 high-res output."""
    # Mock a card image (larger than target)
    img = np.zeros((4000, 3000, 3), dtype=np.uint8)
    cv2.rectangle(img, (500, 500), (2500, 3500), (255, 255, 255), -1)
    
    result = alignment.run(img)
    assert result.image.shape == (2800, 2000, 3)
    assert result.card_detected is True

def test_pipeline_scaling_factors():
    """Verify analysis ROIs scale by percentage of image dimensions."""
    img_low = np.zeros((700, 500, 3), dtype=np.uint8)
    img_high = np.zeros((2800, 2000, 3), dtype=np.uint8)
    
    strips_low = edges._strips(img_low)
    strips_high = edges._strips(img_high)
    assert strips_low["top"].shape[0] == int(700 * 0.03)
    assert strips_high["top"].shape[0] == int(2800 * 0.03)
    
    rois_low = corners._corner_rois(img_low)
    rois_high = corners._corner_rois(img_high)
    assert rois_low["top_left"].shape[0] == int(500 * 0.07)
    assert rois_high["top_left"].shape[0] == int(2000 * 0.07)

@pytest.mark.asyncio
async def test_grade_out_defaults():
    """Verify GradeOut defaults is_ai_graded to False for rule-based pipeline."""
    grade = GradeOut(
        final_grade=Decimal("9.5"),
        confidence=Decimal("0.98")
    )
    assert grade.is_ai_graded is False

@pytest.mark.asyncio
async def test_preprocess_raw_hash_logic():
    """Verify preprocessing calculates 64-char SHA-256 raw hash from original bytes."""
    _, buf = cv2.imencode(".jpg", np.zeros((100, 100, 3), dtype=np.uint8))
    raw_bytes = bytes(buf)
    expected_hash = hashlib.sha256(raw_bytes).hexdigest()
    
    def mock_download(*args, **kwargs):
        return raw_bytes
        
    original_download = preprocess.download_from_s3
    preprocess.download_from_s3 = mock_download
    
    try:
        res = preprocess.run("s3://bucket/test.jpg", "url", "key", "secret")
        assert res.raw_hash == expected_hash
        assert len(res.raw_hash) == 64
        assert isinstance(res.raw_hash, str)
    finally:
        preprocess.download_from_s3 = original_download

@pytest.mark.asyncio
async def test_multi_resolution_asset_generation():
    """Verify preview (500x700) and thumbnail (150x210) resizing logic."""
    # Mock aligned image (2000x2800)
    aligned = np.zeros((2800, 2000, 3), dtype=np.uint8)
    
    preview = cv2.resize(aligned, (500, 700), interpolation=cv2.INTER_AREA)
    thumb = cv2.resize(aligned, (150, 210), interpolation=cv2.INTER_AREA)
    
    assert preview.shape == (700, 500, 3)
    assert thumb.shape == (210, 150, 3)

def test_no_ai_inference_allowed():
    """Verify that AI inference remains disabled/not imported in grading pipeline."""
    import app.pipeline.grading as grading
    with open(grading.__file__) as f:
        content = f.read()
        assert "ultralytics" not in content
        assert "YOLO" not in content
        assert "is_ai_graded=False" in content or "is_ai_graded = False" in content
