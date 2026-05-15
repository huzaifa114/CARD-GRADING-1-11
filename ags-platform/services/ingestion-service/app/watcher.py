import csv
import hashlib
import json
import logging
import os
import shutil
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

# Avoid circular imports / direct celery imports in watcher where possible, 
# or just use Celery app setup locally.
from celery import Celery
from db_core.models.scan import Scan
from db_core.session import create_sync_engine, create_sync_session_factory, sync_tenant_session
from shared_schemas.enums import ScanSource
from storage_client.client import StorageClient
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from observability.logging import configure_logging, get_logger

configure_logging(service_name="ingestion-watcher", log_level="INFO")
logger = get_logger("ingestion-watcher")

INCOMING_DIR = os.getenv("WATCHER_INCOMING_DIR", "/data/incoming")
ARCHIVE_DIR = os.getenv("WATCHER_ARCHIVE_DIR", "/data/archive")
FAILED_DIR = os.getenv("WATCHER_FAILED_DIR", "/data/failed")

DATABASE_URL = os.getenv("DATABASE_URL")
REDIS_URL = os.getenv("REDIS_URL")
CELERY_BROKER = os.getenv("CELERY_BROKER_URL", REDIS_URL)

S3_ENDPOINT = os.getenv("S3_ENDPOINT_URL")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY")
S3_REGION = os.getenv("S3_REGION", "us-east-1")
S3_USE_SSL = os.getenv("S3_USE_SSL", "false").lower() == "true"
import boto3
from botocore.config import Config

# ── Centralized S3 Client ─────────────────────────────────────
s3_config = Config(
    retries={'max_attempts': 3, 'mode': 'standard'},
    connect_timeout=5,
    read_timeout=60
)
s3_client = boto3.client(
    's3',
    endpoint_url=S3_ENDPOINT,
    aws_access_key_id=S3_ACCESS_KEY,
    aws_secret_access_key=S3_SECRET_KEY,
    region_name=S3_REGION,
    use_ssl=S3_USE_SSL,
    config=s3_config
)

# ── Antivirus Abstraction ─────────────────────────────────────
def scan_file_for_threats(path: Path) -> bool:
    """Antivirus hook abstraction. Return True if clean, False if threat found.
    Integration point for ClamAV or commercial scanners.
    """
    logger.info(f"Scanning {path.name} for threats...")
    # Placeholder: return True (clean)
    return True

# ── Incremental Hash Calculation ──────────────────────────────
def calculate_file_hash(path: Path) -> str:
    """Calculate SHA-256 hash using streaming to avoid memory pressure."""
    sha256 = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()

RAW_BUCKET = "ags-raw-scans"
celery_app = Celery("ingestion_celery", broker=CELERY_BROKER)
engine = create_sync_engine(DATABASE_URL)
session_factory = create_sync_session_factory(engine)

def wait_for_stability(file_path: Path, wait_time: float = 1.0, retries: int = 10) -> bool:
    """Ensure the file is completely written before processing."""
    for _ in range(retries):
        try:
            initial_size = file_path.stat().st_size
            time.sleep(wait_time)
            if initial_size == file_path.stat().st_size and initial_size > 0:
                return True
        except FileNotFoundError:
            return False
    return False

def parse_metadata(basename: str, parent_dir: Path) -> tuple[str, dict]:
    """Look for .json, .csv, .xml with same basename and parse."""
    for ext in ['.json', '.csv', '.xml']:
        meta_file = parent_dir / f"{basename}{ext}"
        if meta_file.exists() and wait_for_stability(meta_file):
            try:
                if ext == '.json':
                    with open(meta_file) as f:
                        return "present", json.load(f)
                elif ext == '.csv':
                    with open(meta_file) as f:
                        reader = csv.DictReader(f)
                        return "present", {"rows": list(reader)}
                elif ext == '.xml':
                    tree = ET.parse(meta_file)
                    root = tree.getroot()
                    # simple dict representation
                    return "present", {root.tag: {child.tag: child.text for child in root}}
            except Exception as e:
                logger.error(f"Failed to parse {meta_file}: {e}")
                return "invalid", {}
    return "missing", {}

class ScanEventHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        self.process_file(event.src_path)
    
    def on_moved(self, event):
        if event.is_directory:
            return
        self.process_file(event.dest_path)

    def process_file(self, file_path_str: str):
        path = Path(file_path_str)
        if path.suffix.lower() not in ('.jpg', '.jpeg', '.png'):
            return

        logger.info(f"Discovered new image: {path}")

        # Derive org_id from parent folder name
        try:
            org_id_str = path.parent.name
            org_id = uuid.UUID(org_id_str)
        except ValueError:
            logger.warning(f"Invalid Org ID in path: {path}. Skipping.")
            return

    def process_file(self, file_path_str: str):
        path = Path(file_path_str)
        if path.suffix.lower() not in ('.jpg', '.jpeg', '.png'):
            return

        # ── 1. Stability Check ───────────────────────────────────────
        if not wait_for_stability(path):
            logger.warning("file_unstable", extra={"path": str(path)})
            return

        # ── 2. Locking Strategy ──────────────────────────────────────
        # Use .processing suffix as a primitive lock to prevent double-processing
        processing_path = path.with_suffix(path.suffix + ".processing")
        try:
            path.rename(processing_path)
        except Exception:
            # Likely already being processed
            return

        logger.info("ingestion_started", extra={"file": path.name})

        # Derive org_id from parent folder name
        try:
            org_id_str = path.parent.name
            org_id = uuid.UUID(org_id_str)
        except ValueError:
            self.quarantine(processing_path, "invalid_org_id")
            return

        # Prepare routing directories
        org_archive = Path(ARCHIVE_DIR) / str(org_id)
        org_archive.mkdir(parents=True, exist_ok=True)

        try:
            # ── 3. Antivirus Scan ────────────────────────────────────
            if not scan_file_for_threats(processing_path):
                self.quarantine(processing_path, "virus_detected", org_id)
                return

            # ── 4. Incremental Hash ──────────────────────────────────
            checksum = calculate_file_hash(processing_path)

            # ── 5. Duplicate check ───────────────────────────────────
            from sqlalchemy import select
            with sync_tenant_session(session_factory, str(org_id)) as session:
                existing = session.execute(
                    select(Scan).where(Scan.org_id == org_id, Scan.checksum == checksum)
                ).scalar_one_or_none()

                if existing:
                    logger.warning("duplicate_scan_rejected", extra={"checksum": checksum})
                    shutil.move(str(processing_path), str(org_archive / path.name))
                    return

                # ── 6. Parse Metadata ────────────────────────────────────
                meta_status, meta_json = parse_metadata(path.stem, path.parent)
                
                # ── 7. Streaming Upload to S3 ────────────────────────────
                object_key = f"raw/{uuid.uuid4()}/{path.name}"
                s3_uri = f"s3://{RAW_BUCKET}/{object_key}"
                
                logger.info("streaming_to_s3", extra={"bucket": RAW_BUCKET, "key": object_key})
                s3_client.upload_file(
                    Filename=str(processing_path),
                    Bucket=RAW_BUCKET,
                    Key=object_key,
                    ExtraArgs={"ContentType": "image/jpeg"}
                )

                # ── 8. Create Scan ───────────────────────────────────────
                scan = Scan(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    checksum=checksum,
                    status="uploaded",
                    raw_s3_uri=s3_uri,
                    source=ScanSource.KEYENCE_EXPORT.value,
                    metadata_status=meta_status,
                    metadata_json=meta_json if meta_json else None
                )
                session.add(scan)
                session.commit()
                
                scan_id_str = str(scan.id)

            # ── 9. Dispatch ──────────────────────────────────────────
            celery_app.send_task(
                "scan_worker.tasks.process_scan",
                args=[scan_id_str, str(org_id)],
                queue="ags.scan"
            )

            logger.info("ingestion_complete", extra={"scan_id": scan_id_str})
            shutil.move(str(processing_path), str(org_archive / path.name))
            
            # Cleanup metadata
            for ext in ['.json', '.csv', '.xml']:
                meta_file = path.parent / f"{path.stem}{ext}"
                if meta_file.exists():
                    shutil.move(str(meta_file), str(org_archive / meta_file.name))

        except Exception as e:
            logger.error("ingestion_failed", extra={"file": path.name, "error": str(e)})
            self.quarantine(processing_path, "processing_error", org_id, error=str(e))

    def quarantine(self, path: Path, reason: str, org_id: Optional[uuid.UUID] = None, error: str = ""):
        """Move failed files to quarantine with metadata."""
        dest_dir = Path(FAILED_DIR)
        if org_id:
            dest_dir = dest_dir / str(org_id)
        
        dest_dir = dest_dir / reason
        dest_dir.mkdir(parents=True, exist_ok=True)
        
        original_name = path.name.replace(".processing", "")
        dest_path = dest_dir / original_name
        
        try:
            shutil.move(str(path), str(dest_path))
            # Write error report
            report_path = dest_path.with_suffix(".error.json")
            with open(report_path, "w") as f:
                json.dump({
                    "timestamp": time.time(),
                    "reason": reason,
                    "error": error,
                    "original_path": str(path)
                }, f)
            logger.info("file_quarantined", extra={"reason": reason, "path": str(dest_path)})
        except Exception as e:
            logger.error("quarantine_failed", extra={"error": str(e)})


def main():
    Path(INCOMING_DIR).mkdir(parents=True, exist_ok=True)
    Path(ARCHIVE_DIR).mkdir(parents=True, exist_ok=True)
    Path(FAILED_DIR).mkdir(parents=True, exist_ok=True)
    
    logger.info(f"Starting watchdog observer on {INCOMING_DIR}")
    
    event_handler = ScanEventHandler()
    observer = Observer()
    observer.schedule(event_handler, INCOMING_DIR, recursive=True)
    observer.start()

    from observability.health_server import start_health_server
    def ready_check():
        checks = {"watcher": "ok"}
        try:
            # Check DB
            with engine.connect() as conn:
                from sqlalchemy import text
                conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "fail"
        return checks

    start_health_server(
        service_name="ags-ingestion-service",
        port=8080,
        ready_check=ready_check
    )
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()

if __name__ == "__main__":
    main()
