# Report & Export Security Model

## 1. Multi-Tenancy & Isolation
- **RLS Enforced**: All reports and exports are strictly scoped by `org_id` via `TenantRepository`.
- **Scoped S3 Keys**: Storage keys follow the pattern `reports/{org_id}/{scan_id}/...`, preventing cross-tenant access even at the storage layer.

## 2. Secure Access
- **Presigned URLs**: PDFs and CSVs are NEVER publicly accessible. The system generates short-lived (15-60 min) presigned URLs for authenticated users only.
- **X-Service-Token**: Internal systems (NestJS) can bypass JWT auth using a secure service token for server-to-server operations.

## 3. Integrity & Tamper Protection
- **SHA256 Hashing**: Every finalized PDF is hashed. The hash is stored in the DB and displayed on the report.
- **Verification API**: Public parties can verify a report's hash against the AGS database to ensure it hasn't been edited.
- **Immutability**: Once `report_status` is `completed`, the record is immutable. Regeneration creates a new `report_version`.

## 4. CSV Injection Hardening
- Automatic escaping of dangerous spreadsheet characters (`=`, `+`, `-`, `@`) in all exports.

## 5. Audit Logging
- Every generation, download, and verification attempt is logged in the `audit_logs` table with actor context.
