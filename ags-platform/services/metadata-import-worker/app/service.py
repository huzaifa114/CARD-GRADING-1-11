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

# In a real monorepo, these would be in a shared package
# For this pass, we'll keep them consistent with the worker's scope
from app.importers import get_importer

logger = get_logger(__name__)

from shared_schemas.enums import MetadataImportStatus
from shared_schemas.events import SystemEvent


class MetadataImportWorkerService:
    def __init__(self, db: AsyncSession, storage: StorageClient, redis: Any = None):
        self.db = db
        self.storage = storage
        self.redis = redis

    async def _publish_event(self, event_name: str, job: MetadataImportJob, payload: dict[str, Any]) -> None:
        """Publish standardized event to Redis."""
        if not self.redis:
            return
        event = SystemEvent.create(
            event=event_name,
            entity_type="metadata_import",
            entity_id=job.id,
            org_id=job.org_id,
            payload=payload,
        )
        await self.redis.publish(f"ags:events:org:{job.org_id}", event.model_dump_json())

    async def run_import(self, job_id: uuid.UUID, overwrite: bool = False) -> None:
        """
        Executes the metadata import job with chunked processing and error handling.
        """
        # 1. Fetch job
        job = await self.db.get(MetadataImportJob, job_id)
        if not job:
            logger.error("import_job_not_found", job_id=str(job_id))
            return

        # State transition validation
        if job.status in [MetadataImportStatus.IMPORTING, MetadataImportStatus.COMPLETED]:
            logger.warning("import_job_invalid_state", job_id=str(job_id), status=job.status)
            return

        job.status = MetadataImportStatus.IMPORTING
        job.started_at = datetime.now(timezone.utc)
        await self.db.flush()
        
        await self._publish_event("metadata_import_started", job, {"status": job.status})

        try:
            # 2. Download file
            bucket, key = self.storage.parse_s3_uri(job.s3_uri)
            content = await self.storage.download_file_raw(bucket, key)

            # 3. Get appropriate importer
            importer = get_importer(job.source, job.mapping_json)

            # 4. Parse rows
            rows = importer.parse_csv(content)
            job.total_rows = len(rows)
            await self.db.flush()

            imported_count = 0
            failed_count = 0
            errors = []

            # 5. Chunked processing (e.g., commit every 100 rows)
            CHUNK_SIZE = 100
            for i in range(0, len(rows), CHUNK_SIZE):
                chunk = rows[i:i + CHUNK_SIZE]
                
                for row_idx, row in enumerate(chunk):
                    absolute_idx = i + row_idx
                    try:
                        normalized = importer.normalize(row)
                        if not importer.validate(normalized):
                            raise ValueError("Validation failed: missing required fields")

                        # Upsert logic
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

                        stmt = insert(CardIdentity).values(
                            id=uuid.uuid4(),
                            org_id=job.org_id,
                            dealer_id=job.dealer_id,
                            client_id=job.client_id,
                            source=job.source,
                            **identity_data,
                        )

                        if overwrite:
                            update_fields = {k: v for k, v in identity_data.items() if k != "external_id"}
                            update_fields["updated_at"] = datetime.now(timezone.utc)
                            stmt = stmt.on_conflict_do_update(
                                constraint="uq_card_identity_source_ext_id", set_=update_fields
                            )
                        else:
                            stmt = stmt.on_conflict_do_nothing(constraint="uq_card_identity_source_ext_id")

                        result = await self.db.execute(stmt)
                        if result.rowcount > 0:
                            imported_count += 1
                            
                    except Exception as e:
                        failed_count += 1
                        errors.append({"row": absolute_idx, "error": str(e), "data": row})

                # Commit chunk
                job.imported_rows = imported_count
                job.failed_rows = failed_count
                await self.db.commit()
                # Re-fetch job
                job = await self.db.get(MetadataImportJob, job_id)
                
                await self._publish_event("metadata_import_progress", job, {
                    "imported": imported_count,
                    "failed": failed_count,
                    "total": job.total_rows
                })

            # 6. Handle errors report
            if errors:
                error_report_key = f"imports/{job.org_id}/{job_id}/error_report.json"
                uri = await self.storage.upload_file(
                    StorageZone.IMPORTS,
                    error_report_key,
                    json.dumps(errors).encode("utf-8"),
                    "application/json",
                )
                job.error_report_s3_uri = uri

            # 7. Final status
            job.completed_at = datetime.now(timezone.utc)
            if failed_count == 0:
                job.status = MetadataImportStatus.COMPLETED
            elif imported_count > 0:
                job.status = MetadataImportStatus.COMPLETED_WITH_ERRORS
            else:
                job.status = MetadataImportStatus.FAILED

            await self.db.commit()
            await self._publish_event("metadata_import_completed", job, {"status": job.status})

        except Exception as e:
            logger.exception("metadata_import_job_failed", job_id=str(job_id))
            try:
                job = await self.db.get(MetadataImportJob, job_id)
                job.status = MetadataImportStatus.FAILED
                job.completed_at = datetime.now(timezone.utc)
                await self.db.commit()
                await self._publish_event("metadata_import_failed", job, {"error": str(e)})
            except:
                pass
            raise
