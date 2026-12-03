from pathlib import Path
import unittest

from cloud360 import lb_proof, tenant_proof
from tools import lab

ROOT = Path(__file__).resolve().parents[2]


class LoadBalancerConfigTests(unittest.TestCase):
    def setUp(self):
        self.cfg = (ROOT / "cloud360/labs/loadbalancer/haproxy.cfg").read_text(encoding="utf-8")
        compose = (ROOT / "cloud360/labs/compose.yml").read_text(encoding="utf-8")
        self.service = compose.split("\n  haproxy:", 1)[1].split("\n  # ---", 1)[0]

    def test_compose_service_is_pinned_hardened_and_loopback_only(self):
        self.assertIn(f"image: {lb_proof.IMAGE}", self.service)
        for port in (lb_proof.LB_PORT, lb_proof.TENANT_PORT, lb_proof.STATS_PORT, lb_proof.RUNTIME_PORT):
            self.assertIn(f'"127.0.0.1:{port}:', self.service)
        for line in ("read_only: true", 'cap_drop: ["ALL"]', "no-new-privileges:true", "mem_limit: 128m"):
            self.assertIn(line, self.service)
        self.assertNotIn("docker.sock", self.service)
        self.assertIn("loadbalancer", lab.PROFILES)

    def test_backends_match_the_replicas_and_bulkhead(self):
        for name, port in lb_proof.REPLICAS.items():
            self.assertIn(f"server {name} host.docker.internal:{port} check", self.cfg)
        self.assertIn("maxconn 16", self.cfg)
        self.assertIn(f"set-header Host {lb_proof.VHOST}", self.cfg)
        self.assertIn(f"hdr Host {lb_proof.VHOST}", self.cfg)

    def test_front_end_denies_foreign_hosts_and_retries_only_safe_failures(self):
        self.assertIn("deny_status 403 unless", self.cfg)
        self.assertIn("retry-on conn-failure empty-response", self.cfg)
        self.assertNotIn("retry-on all-retryable-errors", self.cfg)

    def test_tenant_front_end_admits_known_tenants_and_applies_each_quota(self):
        tenants = self.cfg.split("frontend tenants", 1)[1].split("\nbackend ", 1)[0]
        self.assertIn("deny_status 400 unless known_tenant", tenants)
        for tenant, quota in tenant_proof.QUOTAS.items():
            self.assertIn(f"int({quota}) if {{ req.hdr(x-tenant-id) -m str {tenant} }}", tenants)
        # the quota counts admitted requests only (gpc), so refusals do not lock a tenant out
        self.assertIn("sc_gpc_rate(0,0),sub(txn.quota) ge 0", tenants)
        self.assertLess(tenants.index("deny_status 429"), tenants.index("sc-inc-gpc(0,0)"))
        self.assertIn("store gpc_rate(1,1s)", self.cfg)

    def test_tenant_metering_parser_groups_admitted_requests(self):
        text = "\n".join((
            'cloud360_http_requests_total{code="200",route="/v1/predict",tenant="tenant-small"} 4.0',
            'cloud360_http_requests_total{code="429",route="/v1/predict",tenant="tenant-small"} 9.0',
            'cloud360_http_requests_total{code="200",route="/v1/predict",tenant="tenant-large"} 2.0'))
        self.assertEqual(dict(tenant_proof.TENANT_OK.findall(text)), {"tenant-small": "4.0", "tenant-large": "2.0"})
        row = "0x55: key=tenant-small use=0 exp=29000 shard=0 gpc_rate(1000)=0 http_req_rate(1000)=3 http_req_cnt=812"
        self.assertEqual(tenant_proof.TABLE_ROW.findall(row), [("tenant-small", "812")])

    def test_metric_parser_reads_successful_predictions_only(self):
        text = "\n".join((
            'cloud360_http_requests_total{code="200",route="/v1/predict",tenant="tenant-small"} 4.0',
            'cloud360_http_requests_total{code="200",route="/v1/predict",tenant="tenant-large"} 2.0',
            'cloud360_http_requests_total{code="503",route="/v1/predict",tenant="tenant-small"} 9.0',
            'cloud360_http_requests_total{code="200",route="/healthz",tenant="none"} 7.0'))
        self.assertEqual(sum(float(value) for value in lb_proof.PREDICT_OK.findall(text)), 6.0)

    def test_k6_profile_prints_a_parseable_summary(self):
        script = (ROOT / "cloud360/labs/loadtest/lb.js").read_text(encoding="utf-8")
        self.assertIn("K6_SUMMARY ", script)
        self.assertIn("__ENV.TARGET", script)


if __name__ == "__main__":
    unittest.main()
