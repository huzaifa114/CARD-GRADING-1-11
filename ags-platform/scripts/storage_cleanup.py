import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from storage_client.client import StorageClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("storage-cleanup")

S3_ENDPOINT = os.getenv("S3_ENDPOINT_URL")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY")
S3_USE_SSL = os.getenv("S3_USE_SSL", "false").lower() == "true"

BUCKETS_TO_CLEAN = ["ags-raw-scans", "ags-grading-outputs"]

async def cleanup_multipart_uploads(storage: StorageClient):
    """Abort multipart uploads that have been active for more than 24 hours."""
    logger.info("Cleaning up stale multipart uploads...")
    # This requires adding an 'abort_stale_uploads' method to StorageClient
    # or using boto3 directly here.
    
    import boto3
    s3 = boto3.client(
        's3',
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
        use_ssl=S3_USE_SSL
    )

    for bucket in BUCKETS_TO_CLEAN:
        try:
            uploads = s3.list_multipart_uploads(Bucket=bucket)
            if 'Uploads' in uploads:
                for upload in uploads['Uploads']:
                    initiated = upload['Initiated']
                    if datetime.now(timezone.utc) - initiated > timedelta(hours=24):
                        logger.warning(f"Aborting stale upload: {upload['Key']} (ID: {upload['UploadId']}) in {bucket}")
                        s3.abort_multipart_upload(
                            Bucket=bucket,
                            Key=upload['Key'],
                            UploadId=upload['UploadId']
                        )
        except Exception as e:
            logger.error(f"Failed to cleanup bucket {bucket}: {e}")

async def main():
    storage = StorageClient(
        endpoint_url=S3_ENDPOINT,
        access_key=S3_ACCESS_KEY,
        secret_key=S3_SECRET_KEY,
        use_ssl=S3_USE_SSL
    )
    await cleanup_multipart_uploads(storage)
    logger.info("Cleanup complete.")

if __name__ == "__main__":
    asyncio.run(main())
