# Verification API Contract

## Public Verification Endpoint

`GET /api/v1/verification/reports/{verification_code}`

### Request
- **URL Parameter**: `verification_code` (String, required)

### Response (200 OK)
```json
{
  "report_id": "uuid",
  "verification_code": "code",
  "card_name": "Player Name",
  "year": "2024",
  "final_grade": 9.5,
  "issued_at": "2024-05-14T10:00:00Z",
  "report_hash": "sha256_hash",
  "verification_status": "verified"
}
```

### Security Considerations
- **No Auth Required**: Publicly accessible.
- **Limited Data**: Does NOT return `org_id`, `customer_info`, or `s3_links`.
- **Tamper Protection**: The `report_hash` allows external parties to verify that a PDF file they possess matches the one issued by AGS.
- **Audit Logging**: Every verification access is logged for analytics and fraud detection.
