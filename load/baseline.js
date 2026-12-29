import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const SKU = __ENV.SKU || 'KB-1001';
const RATE = Number(__ENV.RATE || 10);

if (!/^http:\/\/(api|localhost|127\.0\.0\.1)(:\d+)?$/.test(BASE_URL)) {
  throw new Error(`Refusing to send load to a non-local target: ${BASE_URL}`);
}

export const options = {
  scenarios: {
    baseline: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: __ENV.DURATION || '60s',
      preAllocatedVUs: 10,
      maxVUs: 50,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<300'],
    checks: ['rate>0.99'],
    dropped_iterations: ['count<1'],
  },
};

export default function () {
  const response = http.get(`${BASE_URL}/api/stock/${SKU}`, { timeout: '5s' });
  check(response, {
    'status is 200': (r) => r.status === 200,
    'body has the requested SKU and a quantity': (r) => {
      if (r.status !== 200) return false;
      const body = r.json();
      return body.sku === SKU && Number.isInteger(body.quantity);
    },
  });
}

export function handleSummary(data) {
  const { http_reqs, http_req_failed, http_req_duration, checks } = data.metrics;
  const thresholds = Object.values(data.metrics).flatMap((m) => Object.values(m.thresholds || {}));
  const result = {
    target_rate_per_second: RATE,
    requests: http_reqs.values.count,
    measured_rate_per_second: http_reqs.values.rate,
    failed_ratio: http_req_failed.values.rate,
    checks_passed_ratio: checks.values.rate,
    latency_ms: {
      median: http_req_duration.values.med,
      p95: http_req_duration.values['p(95)'],
      max: http_req_duration.values.max,
    },
    thresholds_passed: thresholds.every((t) => t.ok),
  };
  return { stdout: `${JSON.stringify(result, null, 2)}\n` };
}
