# Report Worker Architecture

## Overview
The `report-worker` is a dedicated Celery worker (queue: `ags.report`) responsible for heavyweight asset generation. It is designed to be idempotent and multi-tenant scoped.

## Components

1. **PDF Engine (WeasyPrint)**:
   - Converts Jinja2 HTML templates + CSS into production-grade PDFs.
   - High visual fidelity for certificates and reports.
   
2. **Overlay Engine (Pillow)**:
   - Composites AI detection bounding boxes and labels onto aligned images.
   - Generates PNG assets for reports.

3. **Storage Pipeline**:
   - Downloads source images from S3.
   - Uploads generated assets (PDFs, Overlays, Labels) to scoped buckets.
   - Generates unique, tamper-evident `report_hash`.

4. **Event & Notification Logic**:
   - Publishes `SystemEvent` to Redis for SSE updates.
   - Triggers signed HMAC webhooks to the NestJS CRM.

## Report Generation Flow

1. **Trigger**: Grading completion or manual API request.
2. **Data Fetch**: Pull card metadata, grading results, and AI detections.
3. **Asset Generation**: Create visual overlays.
4. **Rendering**: First pass PDF rendering to include metadata.
5. **Hashing**: SHA256 of the PDF bytes.
6. **Finalization**: Store `report_hash` and `verification_code` in DB; mark as `completed`.
7. **Callback**: Notify external systems.
