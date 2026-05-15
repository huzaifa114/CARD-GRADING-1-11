import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '2m',
};

const BASE_URL = __ENV.API_URL || 'http://localhost:8002';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || 'test_token';

export default function () {
  // 1. Get list of reports
  const listRes = http.get(`${BASE_URL}/api/v1/reports`, {
    headers: { 'Authorization': `Bearer ${AUTH_TOKEN}` },
  });

  check(listRes, {
    'list status is 200': (r) => r.status === 200,
  });

  const reports = listRes.json();
  if (reports.length > 0) {
    const reportId = reports[0].id;
    
    // 2. Download a PDF report
    const pdfRes = http.get(`${BASE_URL}/api/v1/reports/${reportId}/pdf`, {
      headers: { 'Authorization': `Bearer ${AUTH_TOKEN}` },
    });

    check(pdfRes, {
      'pdf status is 200': (r) => r.status === 200,
      'content type is pdf': (r) => r.headers['Content-Type'] === 'application/pdf',
    });
  }

  sleep(0.5);
}
