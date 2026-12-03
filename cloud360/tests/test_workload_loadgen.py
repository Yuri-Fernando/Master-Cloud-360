from http.client import HTTPConnection
import json
from threading import Thread
import unittest

from cloud360 import loadgen, telemetry, workload
from contracts.validate import validate

RECORD = {"debt_ratio": 0.3, "delinquencies": 0, "utilization": 0.2, "income_k": 120.0, "tenure_years": 6.0}


class TelemetryTests(unittest.TestCase):
    def test_labels_are_bounded_and_rendered(self):
        registry = telemetry.Registry()
        counter = telemetry.Counter(registry, "lab_total", "help", {"route": ("/a", "other")})
        histogram = telemetry.Histogram(registry, "lab_seconds", "help", {}, buckets=(0.1, 1.0))
        counter.inc(route="/a")
        histogram.observe(0.5)
        with self.assertRaises(ValueError):
            counter.inc(route="/customer/123")
        text = registry.render().decode()
        self.assertIn('lab_total{route="/a"} 1.0', text)
        self.assertIn('lab_seconds_bucket{le="1.0"} 1', text)
        self.assertIn('lab_seconds_bucket{le="+Inf"} 1', text)

    def test_log_rejects_unknown_fields(self):
        log = telemetry.JsonLog("svc")
        self.assertEqual(log.write("x", route="/a")["service"], "svc")
        with self.assertRaises(ValueError):
            log.write("x", customer_email="a@b.c")


class ScorecardTests(unittest.TestCase):
    def test_bands_are_monotonic_and_validation_rejects_bad_records(self):
        low = workload.score(RECORD)
        high = workload.score({**RECORD, "debt_ratio": 2.5, "delinquencies": 6})
        self.assertLess(low, high)
        self.assertEqual(workload.band(0.01), "A")
        self.assertEqual(workload.band(0.9), "F")
        for bad in ({"records": []}, {"records": [{**RECORD, "extra": 1}]},
                    {"records": [{**RECORD, "debt_ratio": 99}]}, {"records": [{**RECORD, "income_k": True}]}):
            with self.assertRaises(ValueError):
                workload.validate_records(bad)

    def test_chaos_is_bounded_deterministic_and_expires(self):
        now = [0.0]
        chaos = workload.Chaos(clock=lambda: now[0])
        with self.assertRaises(ValueError):
            chaos.configure(error_rate=0.9)
        chaos.configure(error_rate=0.25, latency_ms=0, duration_s=10)
        injected = sum(chaos.decide()[1] for _ in range(100))
        self.assertEqual(injected, 25)
        now[0] = 11.0
        self.assertEqual(chaos.decide(), (0.0, False))
        self.assertFalse(chaos.view()["active"])


class WorkloadHttpTests(unittest.TestCase):
    def setUp(self):
        self.server = workload.serve(0, max_inflight=4)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, method, path, payload=None, host=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = None if payload is None else json.dumps(payload)
        all_headers = {"Content-Type": "application/json", **(headers or {})}
        if host:
            all_headers["Host"] = host
        connection.request(method, path, body, all_headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data, response.getheader("X-Correlation-Id")

    def test_predict_matches_contract_and_metrics_follow(self):
        status, data, correlation = self.call("POST", "/v1/predict", {"records": [RECORD]},
                                              headers={"X-Tenant-Id": "tenant-small",
                                                       "X-Correlation-Id": "abcd1234-test"})
        self.assertEqual(status, 200)
        self.assertEqual(correlation, "abcd1234-test")
        self.assertEqual(validate("scoring_result.v1", json.loads(data)), [])
        status, metrics, _ = self.call("GET", "/metrics")
        text = metrics.decode()
        self.assertIn('cloud360_http_requests_total{code="200",route="/v1/predict",tenant="tenant-small"} 1.0', text)
        self.assertIn("cloud360_inference_total", text)
        self.assertNotIn("abcd1234", text)

    def test_chaos_injects_errors_then_clears(self):
        status, _, _ = self.call("POST", "/v1/chaos", {"error_rate": 0.5, "duration_s": 30})
        self.assertEqual(status, 200)
        codes = [self.call("POST", "/v1/predict", {"records": [RECORD]})[0] for _ in range(10)]
        self.assertEqual(codes.count(500), 5)
        self.assertIn('cloud360_chaos_active{fault="errors"} 1.0', self.call("GET", "/metrics")[1].decode())
        self.call("DELETE", "/v1/chaos")
        self.assertEqual(self.call("POST", "/v1/predict", {"records": [RECORD]})[0], 200)
        self.assertEqual(self.call("POST", "/v1/chaos", {"error_rate": 0.9})[0], 400)

    def test_host_and_size_guards(self):
        self.assertEqual(self.call("GET", "/healthz", host="evil.example:80")[0], 403)
        self.assertEqual(self.call("POST", "/v1/predict", {"records": [RECORD] * 40})[0], 400)
        self.assertEqual(self.call("PUT", "/v1/predict", {})[0], 405)


class LoadgenTests(unittest.TestCase):
    def test_percentiles_saturation_and_target_guard(self):
        self.assertEqual(loadgen.percentile([1, 2, 3, 4], 50), 2.5)
        steps = [{"vus": 5, "error_rate": 0.0, "p95_ms": 10.0, "rps": 50},
                 {"vus": 10, "error_rate": 0.0, "p95_ms": 12.0, "rps": 90},
                 {"vus": 20, "error_rate": 0.05, "p95_ms": 15.0, "rps": 95}]
        knee = loadgen.saturation_point(steps)
        self.assertEqual((knee["vus"], knee["reason"], knee["last_healthy"]["vus"]), (20, "errors", 10))
        with self.assertRaises(ValueError):
            loadgen.Run("10.0.0.5", 80, [(1, 1)])
        with self.assertRaises(ValueError):
            loadgen.Run("127.0.0.1", 80, [(1000, 1)])

    def test_short_run_against_workload_respects_littles_law(self):
        server = workload.serve(0, max_inflight=8)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = loadgen.Run("127.0.0.1", server.server_port, [(2, 2), (4, 2)]).execute()
        finally:
            server.shutdown()
            server.server_close()
        self.assertGreater(result["overall"]["requests"], 20)
        self.assertEqual(result["overall"]["error_rate"], 0.0)
        self.assertEqual([step["vus"] for step in result["steps"]], [2, 4])
        self.assertEqual(result["little_law"]["steps_consistent"], 2)
        self.assertTrue(all(0.9 <= step["little_ratio"] <= 1.1 for step in result["steps"]))


if __name__ == "__main__":
    unittest.main()
