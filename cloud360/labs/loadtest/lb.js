// k6 constant-VU profile for the PR-22 load-balancer comparison (lab targets only).
// TARGET and HOST_HEADER pick the single replica or the HAProxy front end; no thresholds abort
// the run, because the proof compares both measurements. The summary is printed as one JSON line.
import http from 'k6/http';
import { check } from 'k6';

const TARGET = __ENV.TARGET || 'http://haproxy:8090';
const HOST_HEADER = __ENV.HOST_HEADER || 'haproxy:8090';
const TENANTS = ['tenant-small', 'tenant-small', 'tenant-medium', 'tenant-large'];

export const options = {
  vus: Number(__ENV.VUS || 30),
  duration: __ENV.DURATION || '20s',
  summaryTrendStats: ['avg', 'p(50)', 'p(95)', 'p(99)', 'max'],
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
      'Host': HOST_HEADER,
      'X-Tenant-Id': TENANTS[Math.floor(Math.random() * TENANTS.length)],
    },
    tags: { name: 'predict' },
  });
  check(response, { 'status 200': (r) => r.status === 200, 'status 503': (r) => r.status === 503 });
}

export function handleSummary(data) {
  const m = data.metrics;
  const checks = Object.fromEntries((data.root_group.checks || []).map((c) => [c.name, c.passes]));
  const out = {
    requests: m.http_reqs.values.count,
    rps: m.http_reqs.values.rate,
    failed_rate: m.http_req_failed.values.rate,
    p50_ms: m.http_req_duration.values['p(50)'],
    p95_ms: m.http_req_duration.values['p(95)'],
    p99_ms: m.http_req_duration.values['p(99)'],
    ok: checks['status 200'] || 0,
    shed_503: checks['status 503'] || 0,
  };
  return { stdout: 'K6_SUMMARY ' + JSON.stringify(out) + '\n' };
}
