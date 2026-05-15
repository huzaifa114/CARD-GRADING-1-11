# CSV Export System Documentation

## Overview
AGS supports background CSV exports for large datasets. Exports are tenant-scoped and processed asynchronously to ensure API responsiveness.

## Security: CSV Injection Protection
Every exported value is sanitized. If a value starts with any of the following characters:
`=`, `+`, `-`, `@`
It is prefixed with a single quote `'` to prevent formula execution in spreadsheet software (Excel, Google Sheets).

## Export Workflow
1. **Initiate**: `POST /api/v1/exports/csv`
2. **Track**: `GET /api/v1/exports/{id}` (Status: `pending` -> `processing` -> `completed`)
3. **Download**: `GET /api/v1/exports/{id}/download-url` (Returns presigned S3 link)

## Supported Export Types
- `grading_results`: Full grading breakdown per scan.
- `submissions`: List of customer submissions.
- `cards`: Inventory of card identities.
- `reports`: List of generated certificates and verification status.
- `audit_logs`: Traceability for compliance.
