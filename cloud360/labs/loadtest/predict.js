// k6 profile for the Cloud 360 credit workload (lab target only, via Docker Desktop host alias).
// Thresholds mirror the lab SLO: error rate < 1% and p95 < 500 ms. Abort early on breach.
import http from 'k6/http';
import { check } from 'k6';

const TARGET = __ENV.TARGET || 'http://host.docker.internal:8780';
const TENANTS = ['tenant-small', 'tenant-small', 'tenant-small', 'tenant-medium', 'tenant-medium', 'tenant-large'];

export const options = {
  stages: [
    { duration: '15s', target: 5 },
    { duration: '30s', target: 20 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: [{ threshold: 'rate<0.01', abortOnFail: true, delayAbortEval: '10s' }],
    http_req_duration: ['p(95)<500'],
  },
  summaryTrendStats: ['avg', 'p(50)', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const record = {
    debt_ratio: Math.round(Math.random() * 1000) / 1000,
    delinquencies: Math.floor(Math.random() * 3),
    utilization: Math.round(Math.random() * 1000) / 1000,
    income_k: 20 + Math.floor(Math.random() * 300),
    tenure_years: Math.floor(Math.random() * 25),
  };
  const response = http.post(`${TARGET}/v1/predict`, JSON.stringify({ records: [record] }), {
    headers: {
      'Content-Type': 'application/json',
      'Host': 'host.docker.internal:8780',
      'X-Tenant-Id': TENANTS[Math.floor(Math.random() * TENANTS.length)],
    },
  });
  check(response, { 'status 200': (r) => r.status === 200 });
}
