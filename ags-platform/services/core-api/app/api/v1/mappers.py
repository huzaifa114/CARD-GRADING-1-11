from __future__ import annotations

from db_core.models.scan import Scan
from shared_schemas.scan import GradeOut, ScanAssets, ScanOut
from storage_client.client import StorageClient, StorageZone


async def map_scan_to_out(scan: Scan, storage: StorageClient) -> ScanOut:
    """Helper to map SQLAlchemy Scan model to ScanOut Pydantic model with presigned URLs."""
    assets = ScanAssets()
    if scan.raw_s3_uri:
        _, key = StorageClient.parse_s3_uri(scan.raw_s3_uri)
        assets.raw_url = await storage.get_presigned_url(StorageZone.RAW, key)

    if scan.aligned_s3_uri:
        _, key = StorageClient.parse_s3_uri(scan.aligned_s3_uri)
        assets.aligned_url = await storage.get_presigned_url(StorageZone.ALIGNED, key)

    if scan.preview_s3_uri:
        _, key = StorageClient.parse_s3_uri(scan.preview_s3_uri)
        assets.preview_url = await storage.get_presigned_url(StorageZone.PREVIEW, key)

    if scan.thumbnail_s3_uri:
        _, key = StorageClient.parse_s3_uri(scan.thumbnail_s3_uri)
        assets.thumbnail_url = await storage.get_presigned_url(StorageZone.THUMBNAILS, key)

    if scan.heatmap_s3_uri:
        _, key = StorageClient.parse_s3_uri(scan.heatmap_s3_uri)
        assets.heatmap_url = await storage.get_presigned_url(StorageZone.HEATMAPS, key)

    grade = None
    # Use __dict__ check to avoid lazy loading MissingGreenlet errors in async context
    if "grade" in scan.__dict__ and scan.grade:
        grade = GradeOut(
            final_grade=scan.grade.final_grade,
            centering_score=scan.grade.centering_score,
            edge_score=scan.grade.edge_score,
            corner_score=scan.grade.corner_score,
            surface_score=scan.grade.surface_score,
            confidence=scan.grade.confidence,
            is_ai_graded=scan.grade.is_ai_graded,
            grading_profile=scan.grade.grading_profile,
            weights_json=scan.grade.weights_json,
            metrics_json=scan.grade.metrics_json,
        )

    return ScanOut(
        id=scan.id,
        org_id=scan.org_id,
        status=scan.status,
        source=scan.source,
        checksum=scan.checksum,
        grade=grade,
        assets=assets,
        preprocessing_ver=scan.preprocessing_ver,
        ai_model_ver=scan.ai_model_ver,
        created_at=scan.created_at,
        processed_at=scan.processed_at,
    )
