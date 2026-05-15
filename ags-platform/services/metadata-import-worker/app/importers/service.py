from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from db_core.models.scan import CardIdentity, MetadataImportJob
from observability.logging import get_logger
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from storage_client.client import StorageClient, StorageZone

from app.domain.metadata.cdp import CDPCSVImporter
from app.domain.metadata.generic import GenericCSVImporter
from app.domain.metadata.kronozio import KronozioCSVImporter

logger = get_logger(__name__)


class MetadataImportService:
    def __init__(self, db: AsyncSession, storage: StorageClient, redis: Any = None):
        self.db = db
        self.storage = storage
        self.redis = redis

    async def _publish_event(self, event_name: str, payload: dict[str, Any]) -> None:
        if not self.redis:
            return
        org_id = payload.get("org_id")
        if org_id:
            channel = f"ags:events:org:{org_id}"
            await self.redis.publish(
                channel, json.dumps({"event": event_name, "payload": payload})
            )

    async def run_import(self, job_id: uuid.UUID, overwrite: bool = False) -> None:
        """
        Executes the metadata import job.
        Downloads CSV, parses rows, validates, and upserts CardIdentity records.
        """
        # 1. Fetch job
        job = await self.db.get(MetadataImportJob, job_id)
        if not job:
            logger.error("import_job_not_found", job_id=str(job_id))
            return

        if job.status == "importing":
            logger.warning("import_already_running", job_id=str(job_id))
            return

        job.status = "importing"
        job.started_at = datetime.now(timezone.utc)
        await self.db.flush()

        await self._publish_event(
            "metadata_import_started",
            {"job_id": str(job_id), "org_id": str(job.org_id), "status": job.status},
        )

        try:
            # 2. Download file
            bucket, key = self.storage.parse_s3_uri(job.s3_uri)
            content = await self.storage.download_file_raw(bucket, key)

            # 3. Choose importer
            importer: Any = None
            if job.source == "kronozio_csv":
                importer = KronozioCSVImporter(job.mapping_json)
            elif job.source == "cdp_csv":
                importer = CDPCSVImporter(job.mapping_json)
            elif job.source == "generic_csv":
                if not job.mapping_json:
                    raise ValueError("Mapping required for generic CSV import")
                importer = GenericCSVImporter(job.mapping_json)
            else:
                raise ValueError(f"Unsupported import source: {job.source}")

            # 4. Process rows
            rows = importer.parse_csv(content)
            job.total_rows = len(rows)
            await self.db.flush()

            imported_count = 0
            failed_count = 0
            errors = []

            for i, row in enumerate(rows):
                try:
                    normalized = importer.normalize(row)
                    if not importer.validate(normalized):
                        raise ValueError("Validation failed for row: missing required fields")

                    # Extract CardIdentity fields
                    # player_name, year, set_name, card_number, variation, sport, manufacturer, language, raw_metadata_json, external_id
                    identity_data = {
                        "player_name": normalized.get("player_name"),
                        "year": normalized.get("year"),
                        "set_name": normalized.get("set_name"),
                        "card_number": normalized.get("card_number"),
                        "variation": normalized.get("variation"),
                        "sport": normalized.get("sport"),
                        "manufacturer": normalized.get("manufacturer"),
                        "language": normalized.get("language"),
                        "raw_metadata_json": normalized.get("raw_metadata_json"),
                        "external_id": normalized.get("external_id"),
                    }

                    # Upsert CardIdentity
                    stmt = insert(CardIdentity).values(
                        id=uuid.uuid4(),
                        org_id=job.org_id,
                        dealer_id=job.dealer_id,
                        client_id=job.client_id,
                        source=job.source,
                        created_at=datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc),
                        **identity_data,
                    )

                    if overwrite:
                        # Exclude immutable fields from update
                        update_fields = {
                            k: v
                            for k, v in identity_data.items()
                            if k not in ["external_id"]
                        }
                        update_fields["updated_at"] = datetime.now(timezone.utc)
                        stmt = stmt.on_conflict_do_update(
                            constraint="uq_card_identity_source_ext_id", set_=update_fields
                        )
                    else:
                        stmt = stmt.on_conflict_do_nothing(
                            constraint="uq_card_identity_source_ext_id"
                        )

                    result = await self.db.execute(stmt)
                    if result.rowcount > 0:
                        imported_count += 1

                    # Periodic progress update
                    if i > 0 and i % 50 == 0:
                        job.imported_rows = imported_count
                        job.failed_rows = failed_count
                        await self.db.flush()
                        await self._publish_event(
                            "metadata_import_progress",
                            {
                                "job_id": str(job_id),
                                "org_id": str(job.org_id),
                                "imported": imported_count,
                                "failed": failed_count,
                                "total": job.total_rows,
                            },
                        )

                except Exception as e:
                    failed_count += 1
                    errors.append({"row": i, "error": str(e), "data": row})

            # 5. Handle errors report
            if errors:
                error_report_key = f"imports/{job.org_id}/{job_id}/error_report.json"
                error_report_content = json.dumps(errors).encode("utf-8")
                uri = await self.storage.upload_file(
                    StorageZone.IMPORTS,
                    error_report_key,
                    error_report_content,
                    "application/json",
                )
                job.error_report_s3_uri = uri

            # 6. Final status
            job.imported_rows = imported_count
            job.failed_rows = failed_count
            job.completed_at = datetime.now(timezone.utc)

            if failed_count == 0:
                job.status = "completed"
            elif imported_count > 0:
                job.status = "completed_with_errors"
            else:
                job.status = "failed"

            await self.db.flush()

            await self._publish_event(
                "metadata_import_completed",
                {
                    "job_id": str(job_id),
                    "org_id": str(job.org_id),
                    "status": job.status,
                    "imported": imported_count,
                    "failed": failed_count,
                },
            )

        except Exception as e:
            logger.exception("metadata_import_failed", job_id=str(job_id))
            job.status = "failed"
            job.completed_at = datetime.now(timezone.utc)
            await self.db.flush()

            await self._publish_event(
                "metadata_import_failed",
                {"job_id": str(job_id), "org_id": str(job.org_id), "error": str(e)},
            )
            raise
