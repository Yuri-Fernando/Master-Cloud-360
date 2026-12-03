from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import tempfile
from pathlib import Path
from threading import Thread
import unittest

from cloud360 import tracing, workload

RECORD = {"debt_ratio": 0.3, "delinquencies": 0, "utilization": 0.2, "income_k": 120.0, "tenure_years": 6.0}
PARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


class TracerTests(unittest.TestCase):
    def test_traceparent_parsing_rejects_malformed_and_zero_ids(self):
        self.assertEqual(tracing.parse_traceparent(PARENT),
                         ("4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7", True))
        for bad in ("", "garbage", "00-" + "0" * 32 + "-00f067aa0ba902b7-01", "01-abc-def-01"):
            self.assertIsNone(tracing.parse_traceparent(bad))

    def test_children_link_to_root_and_attributes_are_allowlisted(self):
        exporter = tracing.MemoryExporter()
        tracer = tracing.Tracer("svc", exporter, 1.0)
        root = tracer.start("POST /x", http__route="/x")
        with root.child("step", cloud360__records=3):
            pass
        with self.assertRaises(ValueError):
            root.set(customer__email="a@b.c")
        root.end()
        spans = {span["name"]: span for span in exporter.spans}
        self.assertEqual(spans["step"]["parentSpanId"], spans["POST /x"]["spanId"])
        self.assertEqual({span["traceId"] for span in exporter.spans}, {root.trace_id})
        self.assertNotIn("parentSpanId", spans["POST /x"])

    def test_unsampled_success_is_dropped_but_errors_are_kept(self):
        exporter = tracing.MemoryExporter()
        tracer = tracing.Tracer("svc", exporter, 0.0)
        tracer.start("ok").end()
        self.assertEqual(exporter.spans, [])
        failing = tracer.start("bad")
        with self.assertRaises(RuntimeError), failing.child("inner"):
            raise RuntimeError("boom")
        failing.end()
        self.assertEqual(len(exporter.spans), 2)
        self.assertEqual([span["status"]["code"] for span in exporter.spans], [2, 1])

    def test_incoming_context_is_continued(self):
        exporter = tracing.MemoryExporter()
        root = tracing.Tracer("svc", exporter, 0.0).start("in", traceparent=PARENT)
        root.end()
        self.assertEqual(exporter.spans[0]["traceId"], "4bf92f3577b34da6a3ce929d0e0e4736")
        self.assertEqual(exporter.spans[0]["parentSpanId"], "00f067aa0ba902b7")


class Collector(BaseHTTPRequestHandler):
    received = []

    def log_message(self, *args):
        return

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Collector.received.append((self.path, self.headers["Content-Type"], json.loads(body)))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class ExporterTests(unittest.TestCase):
    def test_endpoint_must_be_loopback_http_with_port(self):
        for bad in ("https://127.0.0.1:4318/v1/traces", "http://10.0.0.5:4318/v1/traces", "http://127.0.0.1/v1/traces",
                    "http://collector.example.com:4318/v1/traces"):
            with self.assertRaises(ValueError):
                tracing.OtlpHttpExporter(bad)

    def test_batches_are_posted_as_otlp_json_and_counted(self):
        Collector.received = []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Collector)
        Thread(target=server.serve_forever, daemon=True).start()
        outcomes = []
        try:
            exporter = tracing.OtlpHttpExporter(f"http://127.0.0.1:{server.server_port}/v1/traces", interval_s=0.05,
                                                on_outcome=lambda outcome, count: outcomes.append((outcome, count)))
            tracer = tracing.Tracer("svc-a", exporter, 1.0)
            root = tracer.start("GET /a")
            root.child("inner").end()
            root.end()
            exporter.close()
        finally:
            server.shutdown()
            server.server_close()
        path, content_type, body = Collector.received[0]
        self.assertEqual((path, content_type), ("/v1/traces", "application/json"))
        resource = body["resourceSpans"][0]
        self.assertEqual(resource["resource"]["attributes"][0], {"key": "service.name",
                                                                 "value": {"stringValue": "svc-a"}})
        self.assertEqual(len(resource["scopeSpans"][0]["spans"]), 2)
        self.assertEqual(exporter.stats, {"exported": 2, "dropped": 0, "failed": 0})
        self.assertEqual(outcomes, [("exported", 2)])

    def test_unreachable_collector_counts_failures_without_raising(self):
        exporter = tracing.OtlpHttpExporter("http://127.0.0.1:9/v1/traces", interval_s=0.05, timeout_s=0.5)
        tracing.Tracer("svc", exporter, 1.0).start("x").end()
        exporter.close()
        self.assertEqual(exporter.stats["failed"], 1)


class WorkloadTracingTests(unittest.TestCase):
    def test_predict_produces_linked_spans_and_logs_the_trace_id(self):
        exporter = tracing.MemoryExporter()
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "w.jsonl"
            server = workload.serve(0, max_inflight=4, log_path=log,
                                    tracer=tracing.Tracer(workload.SERVICE, exporter, 1.0))
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                connection.request("POST", "/v1/predict", json.dumps({"records": [RECORD]}),
                                   {"Content-Type": "application/json", "traceparent": PARENT})
                response = connection.getresponse()
                response.read()
                connection.close()
            finally:
                server.shutdown()
                server.server_close()
            line = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(response.getheader("X-Trace-Id"), "4bf92f3577b34da6a3ce929d0e0e4736")
        self.assertEqual(line["trace_id"], "4bf92f3577b34da6a3ce929d0e0e4736")
        names = {span["name"]: span for span in exporter.spans}
        self.assertEqual(set(names), {"POST /v1/predict", "chaos.decide", "validate_records", "score"})
        root = names["POST /v1/predict"]
        self.assertTrue(all(names[child]["parentSpanId"] == root["spanId"]
                            for child in ("chaos.decide", "validate_records", "score")))
        attributes = {row["key"]: row["value"] for row in root["attributes"]}
        self.assertEqual(attributes["http.response.status_code"], {"intValue": "200"})
        self.assertNotIn("debt_ratio", json.dumps(exporter.spans))


if __name__ == "__main__":
    unittest.main()
