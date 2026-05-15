# Report & Export Schema Documentation

## 1. Reports Table

| Column | Type | Description |
| --- | --- | --- |
| id | UUID | Primary Key |
| scan_id | UUID | FK to scans |
| org_id | UUID | FK to organizations (RLS) |
| dealer_id | UUID | FK to dealers (Optional) |
| client_id | UUID | FK to clients (Optional) |
| submission_id | UUID | FK to submissions (Optional) |
| card_id | UUID | FK to cards (Optional) |
| grading_result_id | UUID | FK to grading_results (Immutable link) |
| report_type | String(50) | `grading_certificate`, `detailed_report`, etc. |
| report_status | String(50) | `pending`, `generating`, `completed`, `failed` |
| report_version | Integer | Incremental version for re-generation |
| verification_code | String(100) | Unique URL-safe public identifier |
| report_hash | String(64) | SHA256 hash of the PDF bytes |
| template_version | String(50) | Version of the HTML template used |
| model_version | String(50) | AI model version used for detections |
| grading_version | String(50) | Grading algorithm version |
| pdf_s3_uri | Text | Presigned-only access to final PDF |
| overlay_s3_uri | Text | Presigned-only access to defect overlay |
| slab_label_pdf_s3_uri| Text | Presigned-only access to slab label PDF |
| metadata_json | JSONB | Raw metadata captured during generation |
| generated_at | DateTime | Timestamp of completion |
| created_at | DateTime | Record creation time |

## 2. Export Jobs Table

| Column | Type | Description |
| --- | --- | --- |
| id | UUID | Primary Key |
| org_id | UUID | FK to organizations (RLS) |
| export_type | String(50) | `grading_results`, `submissions`, etc. |
| export_status | String(50) | `pending`, `processing`, `completed`, `failed` |
| filters_json | JSONB | Query filters applied |
| result_s3_uri | Text | Presigned-only access to CSV |
| row_count | Integer | Total records exported |
| error_message | Text | Error details if failed |
| started_at | DateTime | Start timestamp |
| completed_at | DateTime | Completion timestamp |
| created_by | UUID | User who initiated |
