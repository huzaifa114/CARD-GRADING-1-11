import asyncio
import uuid
import hashlib
import os
from app.core.config import get_settings
from storage_client.client import StorageClient, StorageZone
from app.domain.scan.service import ScanService
from db_core.repositories.scan import ScanRepository
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import text

class MockQueue:
    async def dispatch_scan_validated(self, scan_id, org_id):
        print(f"   [MockQueue] Dispatched Scan {scan_id}")

async def validate():
    print("--- Starting Final Native Service Validation ---")
    settings = get_settings()
    
    storage = StorageClient(
        endpoint_url=settings.S3_ENDPOINT_URL,
        access_key=settings.S3_ACCESS_KEY,
        secret_key=settings.S3_SECRET_KEY,
    )
    
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine)
    
    org_id = uuid.UUID("11111111-1111-1111-1111-111111111111")
    
    async with session_factory() as db:
        repo = ScanRepository(db, org_id)
        # Set RLS Context
        await db.execute(text(f"SELECT set_config('app.current_org_id', '{org_id}', true)"))
        
        service = ScanService(repo, storage, MockQueue())
        
        # 1. Initiate
        print("1. Initiating Upload...")
        u_id, key = await service.initiate_upload("final_native.jpg", "image/jpeg")
        
        # 2. Upload Part Directly
        print("2. Uploading Part Directly to S3...")
        data = b"final native dummy data"
        async with storage._client() as s3:
            resp = await s3.upload_part(
                Bucket=StorageZone.RAW.value,
                Key=key,
                UploadId=u_id,
                PartNumber=1,
                Body=data
            )
            etag = resp["ETag"].strip('"')
        print(f"   Upload Success. ETag: {etag}")

        # 3. Complete
        print("3. Completing Upload...")
        parts = [{"PartNumber": 1, "ETag": etag}]
        checksum = hashlib.sha256(data).hexdigest()
        scan = await service.complete_upload(u_id, key, parts, checksum)
        
        # 4. Commit (Very Important!)
        scan_id = scan.id
        status = scan.status
        await db.commit()
        print(f"   SUCCESS! Scan ID: {scan_id} (Status: {status})")
        
    print("\n--- PHASE 1 PIPELINE IS FULLY HARDENED! ---")

if __name__ == "__main__":
    try:
        asyncio.run(validate())
    except Exception as e:
        print(f"\n!!! Validation Failed: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
