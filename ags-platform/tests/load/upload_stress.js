import http from 'k6/http';
import { check, sleep } from 'k6';
import { FormData } from 'https://jslib.k6.io/formdata/0.0.2/index.js';

export const options = {
  stages: [
    { duration: '1m', target: 20 }, // Ramp up to 20 users
    { duration: '3m', target: 20 }, // Stay at 20 users
    { duration: '1m', target: 0 },  // Ramp down
  ],
  thresholds: {
    http_req_duration: ['p(95)<1000'], // 95% of requests must be below 1s
    http_req_failed: ['rate<0.01'],    // Less than 1% failures
  },
};

const BASE_URL = __ENV.API_URL || 'http://localhost:8002';
const ORG_ID = '00000000-0000-0000-0000-000000000001';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || 'test_token';

// Small sample image for testing
const binFile = open('./sample_card.jpg', 'b');

export default function () {
  const fd = new FormData();
  fd.append('file', http.file(binFile, 'card.jpg', 'image/jpeg'));

  const params = {
    headers: {
      'Authorization': `Bearer ${AUTH_TOKEN}`,
      'X-Request-ID': `k6-${Date.now()}`,
    },
  };

  const res = http.post(`${BASE_URL}/api/v1/uploads/raw`, fd.body(), {
    headers: Object.assign({}, params.headers, { 'Content-Type': 'multipart/form-data; boundary=' + fd.boundary }),
  });

  check(res, {
    'upload status is 201': (r) => r.status === 201,
    'has scan_id': (r) => r.json().scan_id !== undefined,
  });

  sleep(1);
}
