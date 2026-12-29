import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const SKU = __ENV.SKU || 'KB-1001';

if (!/^http:\/\/(api|localhost|127\.0\.0\.1)(:\d+)?$/.test(BASE_URL)) {
  throw new Error(`Refusing to send load to a non-local target: ${BASE_URL}`);
}

const succeeded = new Counter('responses_200');
const unavailable = new Counter('responses_503');
const unexpected = new Counter('responses_unexpected');

// A 503 is the correct answer during the outage. Anything else is a defect.
http.setResponseCallback(http.expectedStatuses(200, 503));

export const options = {
  scenarios: {
    steady: {
      executor: 'constant-arrival-rate',
      rate: Number(__ENV.RATE || 5),
      timeUnit: '1s',
      // The drill stops this earlier. The limit only matters if the drill is killed.
      duration: '15m',
      preAllocatedVUs: 10,
      maxVUs: 50,
    },
  },
  thresholds: {
    responses_unexpected: ['count<1'],
  },
};

export default function () {
  const response = http.get(`${BASE_URL}/api/stock/${SKU}`, { timeout: '5s' });
  const ok = check(response, {
    'status is 200 or a controlled 503': (r) => r.status === 200 || r.status === 503,
  });
  if (!ok) unexpected.add(1);
  else if (response.status === 200) succeeded.add(1);
  else unavailable.add(1);
}

export function handleSummary(data) {
  const count = (name) => (data.metrics[name] ? data.metrics[name].values.count : 0);
  const result = {
    requests: count('http_reqs'),
    status_200: count('responses_200'),
    status_503: count('responses_503'),
    unexpected: count('responses_unexpected'),
  };
  return { stdout: `TRAFFIC_SUMMARY ${JSON.stringify(result)}\n` };
}
