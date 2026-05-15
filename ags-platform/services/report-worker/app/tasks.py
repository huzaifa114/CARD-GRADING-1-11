import hashlib
import io
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import redis as sync_redis
from celery import Task
from celery.utils.log import get_task_logger
from db_core.models import AuditLog, Card, GradingResult, Report, Scan
from db_core.session import create_sync_engine, create_sync_session_factory, sync_tenant_session
from pdf2image import convert_from_bytes
from sqlalchemy import select
from storage_client import StorageClient, StorageZone

from app.celery_app import celery
from app.core.config import get_settings
from app.core.overlay_engine import OverlayEngine
from app.core.pdf_engine import PDFEngine
from app.core.webhook import WebhookService

logger = get_task_logger(__name__)
settings = get_settings()

_engine = create_sync_engine(settings.DATABASE_URL)
_session_factory = create_sync_session_factory(_engine)
_redis: Any = sync_redis.from_url(
    settings.REDIS_URL if hasattr(settings, "REDIS_URL") else "redis://localhost:6379/0",
    decode_responses=True,
)

from shared_schemas import ScanStatus, SystemEvent

# Initialize engines
_pdf_engine = PDFEngine(template_dir=os.path.join(os.path.dirname(__file__), "templates"))
_overlay_engine = OverlayEngine()
_storage = StorageClient(
    endpoint_url=settings.S3_ENDPOINT_URL,
    access_key=settings.S3_ACCESS_KEY,
    secret_key=settings.S3_SECRET_KEY,
    use_ssl=settings.S3_USE_SSL,
)
_webhook = WebhookService(
    callback_url=settings.NESTJS_CALLBACK_URL, secret=settings.INTERNAL_SERVICE_SECRET
)


def _publish_event(
    scan_id: str, org_id: uuid.UUID, event_name: str, payload: dict[str, Any]
) -> None:
    """Publish a standardized SystemEvent to Redis."""
    event = SystemEvent.create(
        event=event_name,
        entity_type="scan",
        entity_id=scan_id,
        org_id=org_id,
        payload=payload,
    )
    # Using generic organization channel for wider visibility
    org_channel = f"ags:events:org:{org_id}"
    scan_channel = f"scan:{scan_id}:updates"

    event_json = event.model_dump_json()
    _redis.publish(scan_channel, event_json)
    _redis.publish(org_channel, event_json)
    logger.info("sse_published", extra={"scan_id": scan_id, "event": event_name})


@celery.task(
    bind=True,
    name="report_worker.tasks.generate_report",
    queue="ags.report",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
)
def generate_report(
    self: Task,
    scan_id: str,
    org_id: str,
    report_type: str = "grading_certificate",
    force: bool = False,
) -> dict[str, Any]:
    """Generates a PDF grading report for a completed scan with versioning and hardening."""
    import asyncio

    from sqlalchemy import func

    scan_uuid = uuid.UUID(scan_id)
    org_uuid = uuid.UUID(org_id)

    logger.info("report_generation_started", extra={"scan_id": scan_id, "type": report_type})
    _publish_event(scan_id, org_uuid, "report_generation_started", {"status": "generating"})

    report_id = str(uuid.uuid4())
    version = 1

    try:
        with sync_tenant_session(_session_factory, org_id) as session:
            # 1. Fetch data
            scan = session.get(Scan, scan_uuid)
            if not scan:
                raise ValueError(f"Scan {scan_id} not found")

            # Immutability Check & Versioning
            latest_ver = (
                session.execute(
                    select(func.max(Report.report_version)).where(Report.scan_id == scan_uuid)
                ).scalar()
                or 0
            )

            if not force and latest_ver > 0:
                existing = session.execute(
                    select(Report)
                    .where(Report.scan_id == scan_uuid, Report.report_status == "completed")
                    .order_by(Report.report_version.desc())
                ).scalar_one_or_none()
                if existing:
                    return {"status": "skipped", "reason": "exists", "report_id": str(existing.id)}

            version = latest_ver + 1

            card = session.get(Card, scan.card_id) if scan.card_id else None
            grade_stmt = (
                select(GradingResult)
                .where(GradingResult.scan_id == scan_uuid)
                .order_by(GradingResult.version.desc())
            )
            grade = session.execute(grade_stmt).scalar_one_or_none()

            if not grade:
                raise ValueError(f"Grading result for scan {scan_id} not found")

            # 2. Assets (Overlays)
            overlay_uri = None
            if scan.aligned_s3_uri:
                bucket, key = _storage.parse_s3_uri(scan.aligned_s3_uri)
                img_bytes = asyncio.run(_storage.download_file_raw(bucket, key))

                from db_core.models.scan import AiDetection

                detections = (
                    session.execute(select(AiDetection).where(AiDetection.scan_id == scan_uuid))
                    .scalars()
                    .all()
                )

                det_list = [
                    {
                        "class_name": d.class_name,
                        "bbox_x": d.bbox_x,
                        "bbox_y": d.bbox_y,
                        "bbox_w": d.bbox_w,
                        "bbox_h": d.bbox_h,
                        "confidence": float(d.confidence),
                    }
                    for d in detections
                ]

                overlay_bytes = _overlay_engine.generate_defect_overlay(img_bytes, det_list)
                overlay_key = f"reports/{org_id}/{scan_id}/v{version}/overlay.png"
                overlay_uri = asyncio.run(
                    _storage.upload_file(
                        StorageZone.OVERLAYS, overlay_key, overlay_bytes, "image/png"
                    )
                )

            # 3. Render PDF & Hash
            context = {
                "report_id": report_id,
                "card_name": card.player_name if card else "Unknown Card",
                "year": card.year if card else "",
                "set_name": card.card_set if card else "",
                "card_number": card.card_number if card else "",
                "variant": card.variant if card else "",
                "provenance": "AGS Grading System",
                "final_grade": float(grade.final_grade) if grade.final_grade else 0.0,
                "centering_score": float(grade.centering_score) if grade.centering_score else 0.0,
                "edge_score": float(grade.edge_score) if grade.edge_score else 0.0,
                "corner_score": float(grade.corner_score) if grade.corner_score else 0.0,
                "surface_score": float(grade.surface_score) if grade.surface_score else 0.0,
                "grade_label": "Official Certified Grade",
                "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "verification_code": _pdf_engine.generate_verification_code(),
                "version": version,
            }

            template_map = {
                "grading_certificate": "certificate.html",
                "detailed_report": "report.html",
            }
            pdf_bytes = _pdf_engine.render_to_pdf(
                template_map.get(report_type, "certificate.html"), context
            )

            # 4. Canonical Hashing (Render once, hash once)
            final_hash = hashlib.sha256(pdf_bytes).hexdigest()

            # 5. Upload PDF
            pdf_key = f"reports/{org_id}/{scan_id}/v{version}/certificate.pdf"
            pdf_uri = asyncio.run(
                _storage.upload_file(StorageZone.REPORTS, pdf_key, pdf_bytes, "application/pdf")
            )

            # 6. Database
            report = Report(
                id=uuid.UUID(report_id),
                scan_id=scan_uuid,
                org_id=org_uuid,
                dealer_id=scan.dealer_id,
                client_id=scan.client_id,
                submission_id=scan.submission_id,
                card_id=scan.card_id,
                grading_result_id=grade.id,
                report_type=report_type,
                report_status="completed",
                report_version=version,
                verification_code=context["verification_code"],
                report_hash=final_hash,
                pdf_s3_uri=pdf_uri,
                overlay_s3_uri=overlay_uri,
                generated_at=datetime.now(timezone.utc),
                completed_at=datetime.now(timezone.utc),
            )
            session.add(report)

            scan.status = ScanStatus.REPORT_GENERATED

            audit = AuditLog(
                id=uuid.uuid4(),
                org_id=org_uuid,
                action="report_generated",
                entity_type="report",
                entity_id=report.id,
                after_json={"pdf_uri": pdf_uri, "hash": final_hash, "version": version},
            )
            session.add(audit)
            session.commit()

        _publish_event(
            scan_id,
            org_uuid,
            "report_generated",
            {"status": "completed", "report_id": report_id, "version": version, "pdf_uri": pdf_uri},
        )

        asyncio.run(
            _webhook.trigger(
                "report.generated",
                {
                    "scan_id": scan_id,
                    "report_id": report_id,
                    "version": version,
                    "pdf_uri": pdf_uri,
                },
            )
        )

        return {"status": "completed", "report_id": report_id, "pdf_uri": pdf_uri}

    except Exception as exc:
        logger.error("report_generation_failed", extra={"scan_id": scan_id, "error": str(exc)})

        with sync_tenant_session(_session_factory, org_id) as session:
            fail_report = Report(
                id=uuid.UUID(report_id),
                scan_id=scan_uuid,
                org_id=org_uuid,
                report_type=report_type,
                report_status="failed",
                error_message=str(exc),
                report_version=version,
                generated_at=datetime.now(timezone.utc),
                completed_at=datetime.now(timezone.utc),
                metadata_json={"error": str(exc)},
            )
            session.add(fail_report)

            audit = AuditLog(
                id=uuid.uuid4(),
                org_id=org_uuid,
                action="report_failed",
                entity_type="report",
                entity_id=fail_report.id,
                after_json={"error": str(exc)},
            )
            session.add(audit)
            session.commit()

        _publish_event(scan_id, org_uuid, "report_failed", {"error": str(exc)})

        asyncio.run(
            _webhook.trigger(
                "report.failed", {"scan_id": scan_id, "report_id": report_id, "error": str(exc)}
            )
        )

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc) from exc
        return {"status": "failed", "error": str(exc)}


@celery.task(
    bind=True,
    name="report_worker.tasks.generate_export",
    queue="ags.report",
    max_retries=2,
    default_retry_delay=300,
)
def generate_export(self: Task, export_job_id: str, org_id: str) -> dict[str, Any]:
    """Generates a CSV export for various entities with memory-efficient streaming."""
    import asyncio
    import csv

    from db_core.models import AuditLog, Card, ExportJob, GradingResult, Report, Scan, Submission

    export_uuid = uuid.UUID(export_job_id)
    org_uuid = uuid.UUID(org_id)

    logger.info("export_generation_started", extra={"export_id": export_job_id})

    try:
        with sync_tenant_session(_session_factory, org_id) as session:
            job = session.get(ExportJob, export_uuid)
            if not job:
                raise ValueError(f"Export job {export_job_id} not found")

            # Fail fast if unsupported type
            valid_types = {"grading_results", "submissions", "cards", "reports", "audit_logs"}
            if job.export_type not in valid_types:
                raise ValueError(f"Unsupported export type: {job.export_type}")

            job.export_status = "processing"
            job.started_at = datetime.now(timezone.utc)
            session.commit()

            filters = job.filters_json or {}

            # 1. Determine Query and Apply Filters
            if job.export_type == "grading_results":
                stmt = (
                    select(GradingResult, Scan, Card)
                    .join(Scan, GradingResult.scan_id == Scan.id)
                    .outerjoin(Card, Scan.card_id == Card.id)
                )
                if "status" in filters:
                    stmt = stmt.where(Scan.status == filters["status"])
                if "min_grade" in filters:
                    stmt = stmt.where(GradingResult.final_grade >= float(filters["min_grade"]))
                if "max_grade" in filters:
                    stmt = stmt.where(GradingResult.final_grade <= float(filters["max_grade"]))
                if "dealer_id" in filters:
                    stmt = stmt.where(Scan.dealer_id == uuid.UUID(filters["dealer_id"]))
                if "client_id" in filters:
                    stmt = stmt.where(Scan.client_id == uuid.UUID(filters["client_id"]))

            elif job.export_type == "submissions":
                stmt = select(Submission)
                if "status" in filters:
                    stmt = stmt.where(Submission.status == filters["status"])
                if "dealer_id" in filters:
                    stmt = stmt.where(Submission.dealer_id == uuid.UUID(filters["dealer_id"]))

            elif job.export_type == "cards":
                stmt = select(Card)
                if "year" in filters:
                    stmt = stmt.where(Card.year == int(filters["year"]))

            elif job.export_type == "reports":
                stmt = select(Report)
                if "report_type" in filters:
                    stmt = stmt.where(Report.report_type == filters["report_type"])
                if "report_status" in filters:
                    stmt = stmt.where(Report.report_status == filters["report_status"])

            elif job.export_type == "audit_logs":
                stmt = select(AuditLog)
                if "action" in filters:
                    stmt = stmt.where(AuditLog.action == filters["action"])
                if "entity_type" in filters:
                    stmt = stmt.where(AuditLog.entity_type == filters["entity_type"])
            else:
                # Should not happen due to fail-fast above, but for mypy
                raise ValueError(f"Unsupported export type: {job.export_type}")

            output = io.StringIO()
            writer = csv.writer(output)

            # 2. Define structured mappers based on type
            if job.export_type == "grading_results":
                header = [
                    "Scan ID",
                    "Card Name",
                    "Year",
                    "Grade",
                    "Centering",
                    "Edges",
                    "Corners",
                    "Surface",
                    "Created At",
                ]

                def row_mapper(row_data):
                    r, s, c = row_data
                    return [
                        str(s.id),
                        c.player_name if c else "",
                        c.year if c else "",
                        r.final_grade,
                        r.centering_score,
                        r.edge_score,
                        r.corner_score,
                        r.surface_score,
                        r.created_at.isoformat() if r.created_at else "",
                    ]
            elif job.export_type == "submissions":
                header = ["Submission ID", "Status", "Card Count", "Notes", "Created At"]

                def row_mapper(row_data):
                    s = row_data[0]
                    return [
                        str(s.id),
                        s.status,
                        s.card_count,
                        s.notes,
                        s.created_at.isoformat() if s.created_at else "",
                    ]
            elif job.export_type == "cards":
                header = ["Card ID", "Player Name", "Set", "Year", "Number", "Sport"]

                def row_mapper(row_data):
                    c = row_data[0]
                    return [str(c.id), c.player_name, c.card_set, c.year, c.card_number, c.sport]
            elif job.export_type == "reports":
                header = [
                    "Report ID",
                    "Scan ID",
                    "Type",
                    "Status",
                    "Version",
                    "Verification Code",
                    "Generated At",
                ]

                def row_mapper(row_data):
                    r = row_data[0]
                    return [
                        str(r.id),
                        str(r.scan_id),
                        r.report_type,
                        r.report_status,
                        r.report_version,
                        r.verification_code,
                        r.generated_at.isoformat() if r.generated_at else "",
                    ]
            elif job.export_type == "audit_logs":
                header = ["Log ID", "Action", "Entity Type", "Entity ID", "Timestamp"]

                def row_mapper(row_data):
                    a = row_data[0]
                    return [
                        str(a.id),
                        a.action,
                        a.entity_type,
                        str(a.entity_id) if a.entity_id else "",
                        a.created_at.isoformat() if a.created_at else "",
                    ]
            else:
                raise ValueError(f"Unsupported export type: {job.export_type}")

            writer.writerow(header)

            # Chunked execution for memory efficiency
            row_count = 0
            result_stream = session.execute(stmt.execution_options(yield_per=100))
            for partition in result_stream.partitions(100):
                for row in partition:
                    # Explicit mapping (no *row unpacking)
                    raw_values = row_mapper(row)
                    writer.writerow([_sanitize_csv_value(v) for v in raw_values])
                    row_count += 1

            csv_bytes = output.getvalue().encode("utf-8")
            export_key = f"exports/{org_id}/{export_job_id}/export.csv"
            result_uri = asyncio.run(
                _storage.upload_file(StorageZone.EXPORTS, export_key, csv_bytes, "text/csv")
            )

            job.export_status = "completed"
            job.result_s3_uri = result_uri
            job.row_count = row_count
            job.completed_at = datetime.now(timezone.utc)
            session.commit()

        _publish_event(
            export_job_id,
            org_uuid,
            "export_completed",
            {"status": "completed", "result_uri": result_uri, "row_count": row_count},
        )

        asyncio.run(
            _webhook.trigger(
                "export.completed",
                {"export_id": export_job_id, "result_uri": result_uri, "row_count": row_count},
            )
        )

        return {"status": "completed", "result_uri": result_uri, "row_count": row_count}

    except Exception as exc:
        logger.error(
            "export_generation_failed", extra={"export_id": export_job_id, "error": str(exc)}
        )

        with sync_tenant_session(_session_factory, org_id) as session:
            job = session.get(ExportJob, export_uuid)
            if job:
                job.export_status = "failed"
                job.error_message = str(exc)
                job.completed_at = datetime.now(timezone.utc)
                session.commit()

        _publish_event(export_job_id, org_uuid, "export_failed", {"error": str(exc)})

        asyncio.run(
            _webhook.trigger("export.failed", {"export_id": export_job_id, "error": str(exc)})
        )

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc) from exc
        return {"status": "failed", "error": str(exc)}


@celery.task(
    bind=True,
    name="report_worker.tasks.generate_slab_label",
    queue="ags.report",
    max_retries=3,
    default_retry_delay=60,
)
def generate_slab_label(self: Task, scan_id: str, org_id: str) -> dict[str, Any]:
    """Generates slab label assets (PDF/PNG) with hardening."""
    import asyncio

    scan_uuid = uuid.UUID(scan_id)
    org_uuid = uuid.UUID(org_id)

    try:
        with sync_tenant_session(_session_factory, org_id) as session:
            # Find the latest report for this scan to link assets
            report = session.execute(
                select(Report)
                .where(Report.scan_id == scan_uuid)
                .order_by(Report.report_version.desc())
            ).scalar_one_or_none()

            if report:
                report.slab_label_status = "generating"
                session.commit()

            scan = session.get(Scan, scan_uuid)
            card = session.get(Card, scan.card_id) if scan.card_id else None
            grade_stmt = (
                select(GradingResult)
                .where(GradingResult.scan_id == scan_uuid)
                .order_by(GradingResult.version.desc())
            )
            grade = session.execute(grade_stmt).scalar_one_or_none()

            context = {
                "card_name": card.player_name if card else "Unknown",
                "year": card.year if card else "",
                "set_name": card.card_set if card else "",
                "final_grade": float(grade.final_grade) if grade else 0.0,
                "cert_id": str(scan_id)[:8].upper(),
            }

            pdf_bytes = _pdf_engine.render_to_pdf("slab_label.html", context)

            # Convert to PNG for preview
            images = convert_from_bytes(pdf_bytes, fmt="png", dpi=300)
            png_bytes = io.BytesIO()
            if images:
                images[0].save(png_bytes, format="PNG")
            png_content = png_bytes.getvalue()

            # Upload Assets
            pdf_key = f"labels/{org_id}/{scan_id}/label.pdf"
            pdf_uri = asyncio.run(
                _storage.upload_file(StorageZone.LABELS, pdf_key, pdf_bytes, "application/pdf")
            )

            png_key = f"labels/{org_id}/{scan_id}/label.png"
            png_uri = asyncio.run(
                _storage.upload_file(StorageZone.LABELS, png_key, png_content, "image/png")
            )

            if report:
                report.slab_label_status = "completed"
                report.slab_label_pdf_s3_uri = pdf_uri
                report.slab_label_png_s3_uri = png_uri
                report.slab_label_generated_at = datetime.now(timezone.utc)
                report.slab_label_error = None
                session.commit()

        _publish_event(
            scan_id, org_uuid, "slab_label_generated", {"pdf_uri": pdf_uri, "png_uri": png_uri}
        )

        asyncio.run(
            _webhook.trigger(
                "slab_label.generated", {"scan_id": scan_id, "pdf_uri": pdf_uri, "png_uri": png_uri}
            )
        )

        return {"status": "completed", "pdf_uri": pdf_uri, "png_uri": png_uri}
    except Exception as exc:
        logger.error("slab_label_failed", extra={"scan_id": scan_id, "error": str(exc)})

        with sync_tenant_session(_session_factory, org_id) as session:
            # Update report status to failed
            report = session.execute(
                select(Report)
                .where(Report.scan_id == scan_uuid)
                .order_by(Report.report_version.desc())
            ).scalar_one_or_none()
            if report:
                report.slab_label_status = "failed"
                report.slab_label_error = str(exc)

            audit = AuditLog(
                id=uuid.uuid4(),
                org_id=org_uuid,
                action="slab_label_failed",
                entity_type="scan",
                entity_id=scan_uuid,
                after_json={"error": str(exc)},
            )
            session.add(audit)
            session.commit()

        _publish_event(scan_id, org_uuid, "slab_label_failed", {"error": str(exc)})

        asyncio.run(_webhook.trigger("slab_label.failed", {"scan_id": scan_id, "error": str(exc)}))

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc) from exc
        return {"status": "failed", "error": str(exc)}


def _sanitize_csv_value(val: Any) -> str:
    """Escape values that could trigger CSV injection in Excel/Sheets."""
    s = str(val) if val is not None else ""
    if s.startswith(("=", "+", "-", "@")):
        return "'" + s
    return s
