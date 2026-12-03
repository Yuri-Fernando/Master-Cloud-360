"""Credit inference workload for the Cloud 360 labs (observability, load, chaos, AIOps, tenancy).

The model is a fixed synthetic logistic scorecard labelled ``lab-scorecard``. It is
not the RiskCredit XGBoost champion; it exists to produce controllable, contract-valid
traffic (``scoring_result.v1``) for platform experiments on loopback only.
"""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
from threading import BoundedSemaphore, Lock
from time import perf_counter, sleep
from uuid import uuid4

from cloud360.telemetry import Counter, Gauge, Histogram, JsonLog, Registry
from cloud360.tracing import OtlpHttpExporter, Tracer

HOST = "127.0.0.1"
SERVICE = "credit-workload"
MODEL_VERSION = "lab-scorecard-1.0.0"
TENANTS = ("tenant-small", "tenant-medium", "tenant-large", "anonymous")
ROUTES = ("/v1/predict", "/v1/chaos", "/healthz", "/metrics", "other")
CODES = ("200", "400", "403", "404", "405", "413", "429", "500", "503")
BANDS = ("A", "B", "C", "D", "E", "F")
FAULTS = ("errors", "latency")
MAX_BODY = 16 * 1024
MAX_RECORDS = 32
CORRELATION = re.compile(r"[A-Za-z0-9-]{8,64}")
COEFFICIENTS = {"intercept": -2.2, "debt_ratio": 3.1, "delinquencies": 0.55,
                "utilization": 1.4, "income_k": -0.012, "tenure_years": -0.08}
FEATURES = {"debt_ratio": (0.0, 5.0), "delinquencies": (0, 50), "utilization": (0.0, 1.5),
            "income_k": (0.0, 2000.0), "tenure_years": (0.0, 60.0)}
CHAOS_LIMITS = {"error_rate": (0.0, 0.5), "latency_ms": (0, 2000), "duration_s": (1, 600)}


def score(record):
    """Return probability of default for one validated record."""
    z = COEFFICIENTS["intercept"] + sum(COEFFICIENTS[name] * record[name] for name in FEATURES)
    return 1.0 / (1.0 + math.exp(-z))


def band(pd):
    for limit, label in ((0.05, "A"), (0.10, "B"), (0.20, "C"), (0.35, "D"), (0.55, "E")):
        if pd < limit:
            return label
    return "F"


def validate_records(payload):
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list) or not 1 <= len(records) <= MAX_RECORDS:
        raise ValueError("records must be a list of 1 to 32 items")
    clean = []
    for record in records:
        if not isinstance(record, dict) or set(record) != set(FEATURES):
            raise ValueError("each record needs exactly the scorecard features")
        row = {}
        for name, (low, high) in FEATURES.items():
            value = record[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"{name} outside [{low}, {high}]")
            row[name] = float(value)
        clean.append(row)
    return clean


class Chaos:
    """Bounded, self-expiring fault injection. Deterministic error spacing for reproducibility."""

    def __init__(self, clock=perf_counter):
        self.clock, self.lock = clock, Lock()
        self.state = None
        self.calls = 0

    def configure(self, error_rate=0.0, latency_ms=0, duration_s=60):
        values = {"error_rate": error_rate, "latency_ms": latency_ms, "duration_s": duration_s}
        for name, (low, high) in CHAOS_LIMITS.items():
            value = values[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise ValueError(f"{name} outside [{low}, {high}]")
        with self.lock:
            self.state = {"error_rate": float(error_rate), "latency_ms": int(latency_ms),
                          "expires_at": self.clock() + float(duration_s)}
            self.calls = 0
        return self.view()

    def clear(self):
        with self.lock:
            self.state = None
        return self.view()

    def active(self):
        with self.lock:
            if self.state and self.clock() >= self.state["expires_at"]:
                self.state = None
            return dict(self.state) if self.state else None

    def view(self):
        state = self.active()
        if not state:
            return {"active": False}
        return {"active": True, "error_rate": state["error_rate"], "latency_ms": state["latency_ms"],
                "remaining_s": round(max(0.0, state["expires_at"] - self.clock()), 1)}

    def decide(self):
        """Return (latency_seconds, inject_error) for the next request."""
        state = self.active()
        if not state:
            return 0.0, False
        with self.lock:
            self.calls += 1
            before = math.floor((self.calls - 1) * state["error_rate"])
            after = math.floor(self.calls * state["error_rate"])
        return state["latency_ms"] / 1000.0, after > before


class Workload:
    def __init__(self, port, allowed_hosts=(), max_inflight=16, log_path=None, tracer=None):
        self.registry = Registry()
        labels = {"route": ROUTES}
        self.requests = Counter(self.registry, "cloud360_http_requests_total", "HTTP requests by route, code and tenant",
                                {"route": ROUTES, "code": CODES, "tenant": TENANTS})
        self.latency = Histogram(self.registry, "cloud360_http_request_duration_seconds",
                                 "HTTP request latency by route", labels)
        self.inferences = Counter(self.registry, "cloud360_inference_total", "Scored records by risk band",
                                  {"risk_band": BANDS})
        self.inflight = Gauge(self.registry, "cloud360_inflight_requests", "Requests being served", {})
        self.chaos_active = Gauge(self.registry, "cloud360_chaos_active", "Active fault injection", {"fault": FAULTS})
        self.rejected = Counter(self.registry, "cloud360_rejected_total", "Requests shed or refused",
                                {"reason": ("saturated", "invalid", "host")})
        for fault in FAULTS:
            self.chaos_active.set(0, fault=fault)
        self.chaos = Chaos()
        self.port = port
        self.allowed_hosts = set(allowed_hosts)
        self.slots = BoundedSemaphore(max_inflight)
        self.log = JsonLog(SERVICE, log_path)
        self.spans = Counter(self.registry, "cloud360_trace_spans_total", "Spans handed to the trace exporter",
                             {"outcome": ("exported", "dropped", "failed")})
        self.tracer = tracer or Tracer(SERVICE, None, 0.0)

    def span_outcome(self, outcome, count):
        self.spans.inc(count, outcome=outcome)

    def refresh_chaos(self):
        state = self.chaos.active() or {}
        self.chaos_active.set(1 if state.get("error_rate") else 0, fault="errors")
        self.chaos_active.set(1 if state.get("latency_ms") else 0, fault="latency")

    def host_ok(self, values):
        return values == [f"{HOST}:{self.port}"] or (len(values) == 1 and values[0] in self.allowed_hosts)


class LabServer(ThreadingHTTPServer):
    request_queue_size = 128  # listen backlog; the stdlib default of 5 refuses connection bursts
    daemon_threads = True


def handler_for(workload):
    class Handler(BaseHTTPRequestHandler):
        server_version = "cloud360-workload"
        protocol_version = "HTTP/1.1"  # keep-alive: avoids one TCP connection (and TIME_WAIT) per request

        def log_message(self, *args):
            return

        def reply(self, status, payload, route, tenant, started, correlation, content_type="application/json"):
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Correlation-Id", correlation)
            self.send_header("X-Trace-Id", self.span.trace_id)
            pending = self.headers.get("Content-Length", "0")
            if not self.body_read and pending.isdecimal() and int(pending) > 0:
                self.send_header("Connection", "close")  # unread request body: do not reuse the connection
                self.close_connection = True
            self.end_headers()
            self.wfile.write(body)
            elapsed = perf_counter() - started
            code = str(int(status))
            workload.requests.inc(route=route, code=code if code in CODES else "500", tenant=tenant)
            workload.latency.observe(elapsed, route=route)
            self.span.set(http__response__status_code=int(status), cloud360__tenant=tenant)
            if int(status) >= 500:
                self.span.fail(f"http_{int(status)}")
            self.span.end()
            if route != "/metrics":
                workload.log.write("request", route=route, status=int(status), duration_ms=round(elapsed * 1000, 2),
                                   correlation_id=correlation, trace_id=self.span.trace_id,
                                   level="error" if int(status) >= 500 else "info")

        def context(self):
            self.body_read = False
            started = perf_counter()
            path = self.path.split("?", 1)[0]
            route = path if path in ROUTES else "other"
            tenant = self.headers.get("X-Tenant-Id", "anonymous")
            tenant = tenant if tenant in TENANTS else "anonymous"
            supplied = self.headers.get("X-Correlation-Id", "")
            correlation = supplied if CORRELATION.fullmatch(supplied) else uuid4().hex
            self.span = workload.tracer.start(f"{self.command} {route}", traceparent=self.headers.get("traceparent"),
                                              http__request__method=self.command, http__route=route,
                                              cloud360__correlation_id=correlation)
            return started, route, tenant, correlation

        def body(self):
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) > MAX_BODY:
                raise OverflowError
            data = self.rfile.read(int(length))
            self.body_read = True
            return json.loads(data or b"{}")

        def guard(self, started, route, tenant, correlation):
            if workload.host_ok(self.headers.get_all("Host") or []):
                return True
            workload.rejected.inc(reason="host")
            self.reply(HTTPStatus.FORBIDDEN, {"error": "host_not_allowed"}, route, tenant, started, correlation)
            return False

        def do_GET(self):
            started, route, tenant, correlation = self.context()
            if not self.guard(started, route, tenant, correlation):
                return
            workload.refresh_chaos()
            if route == "/healthz":
                self.reply(HTTPStatus.OK, {"status": "ok", "model_version": MODEL_VERSION}, route, tenant, started,
                           correlation)
            elif route == "/metrics":
                self.reply(HTTPStatus.OK, workload.registry.render(), route, tenant, started, correlation,
                           "text/plain; version=0.0.4")
            elif route == "/v1/chaos":
                self.reply(HTTPStatus.OK, workload.chaos.view(), route, tenant, started, correlation)
            else:
                self.reply(HTTPStatus.NOT_FOUND, {"error": "not_found"}, route, tenant, started, correlation)

        def do_POST(self):
            started, route, tenant, correlation = self.context()
            if not self.guard(started, route, tenant, correlation):
                return
            try:
                payload = self.body()
            except OverflowError:
                workload.rejected.inc(reason="invalid")
                self.reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body_too_large"}, route, tenant, started,
                           correlation)
                return
            except ValueError:
                workload.rejected.inc(reason="invalid")
                self.reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"}, route, tenant, started, correlation)
                return
            if route == "/v1/chaos":
                self.configure_chaos(payload, started, route, tenant, correlation)
            elif route == "/v1/predict":
                self.predict(payload, started, route, tenant, correlation)
            else:
                self.reply(HTTPStatus.NOT_FOUND, {"error": "not_found"}, route, tenant, started, correlation)

        def configure_chaos(self, payload, started, route, tenant, correlation):
            try:
                if not isinstance(payload, dict) or set(payload) - set(CHAOS_LIMITS):
                    raise ValueError("unexpected chaos fields")
                view = workload.chaos.configure(**payload)
            except (TypeError, ValueError) as error:
                self.reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_chaos", "detail": str(error)}, route, tenant,
                           started, correlation)
                return
            workload.refresh_chaos()
            workload.log.write("chaos_configured", route=route, correlation_id=correlation, level="warning",
                               fault=f"error_rate={view['error_rate']};latency_ms={view['latency_ms']}")
            self.reply(HTTPStatus.OK, view, route, tenant, started, correlation)

        def predict(self, payload, started, route, tenant, correlation):
            if not workload.slots.acquire(blocking=False):
                workload.rejected.inc(reason="saturated")
                self.reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "saturated"}, route, tenant, started, correlation)
                return
            workload.inflight.inc()
            try:
                with self.span.child("chaos.decide") as span:
                    delay, inject = workload.chaos.decide()
                    if delay:
                        span.set(cloud360__fault="latency")
                        sleep(delay)
                    if inject:
                        span.set(cloud360__fault="errors")
                if inject:
                    self.reply(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "injected_fault"}, route, tenant, started,
                               correlation)
                    return
                try:
                    with self.span.child("validate_records") as span:
                        records = validate_records(payload)
                        span.set(cloud360__records=len(records))
                except ValueError as error:
                    workload.rejected.inc(reason="invalid")
                    self.reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_records", "detail": str(error)}, route,
                               tenant, started, correlation)
                    return
                results = []
                with self.span.child("score", cloud360__model_version=MODEL_VERSION, cloud360__records=len(records)):
                    for record in records:
                        pd = round(score(record), 6)
                        results.append({"pd": pd, "risk_band": band(pd)})
                        workload.inferences.inc(risk_band=results[-1]["risk_band"])
                self.reply(HTTPStatus.OK, {"model_version": MODEL_VERSION, "results": results}, route, tenant,
                           started, correlation)
            finally:
                workload.inflight.inc(-1)
                workload.slots.release()

        def do_DELETE(self):
            started, route, tenant, correlation = self.context()
            if not self.guard(started, route, tenant, correlation):
                return
            if route != "/v1/chaos":
                self.reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed"}, route, tenant, started,
                           correlation)
                return
            view = workload.chaos.clear()
            workload.refresh_chaos()
            workload.log.write("chaos_cleared", route=route, correlation_id=correlation, level="info")
            self.reply(HTTPStatus.OK, view, route, tenant, started, correlation)

        def do_PUT(self):
            started, route, tenant, correlation = self.context()
            self.reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed"}, route, tenant, started,
                       correlation)

        do_PATCH = do_PUT

    return Handler


def serve(port=8780, allowed_hosts=(), max_inflight=16, log_path=None, tracer=None):
    """Create a loopback server; the caller runs serve_forever()."""
    server = LabServer((HOST, port), None)
    workload = Workload(server.server_port, allowed_hosts, max_inflight, log_path, tracer)
    server.RequestHandlerClass = handler_for(workload)
    server.daemon_threads = True
    server.workload = workload
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--max-inflight", type=int, default=16)
    parser.add_argument("--allow-host", action="append", default=[],
                        help="extra Host header value, e.g. host.docker.internal:8780 for the lab scraper")
    parser.add_argument("--log", type=Path, help="JSON lines file for the log collector")
    parser.add_argument("--otlp-endpoint", help="loopback OTLP/HTTP traces URL, e.g. http://127.0.0.1:14318/v1/traces")
    parser.add_argument("--trace-sample", type=float, default=0.1, help="head sampling ratio; errors are always kept")
    args = parser.parse_args()
    if not 1 <= args.max_inflight <= 256 or not 0 <= args.port <= 65535:
        parser.error("invalid port or inflight limit")
    if any(not re.fullmatch(r"(host\.docker\.internal|127\.0\.0\.1|localhost):[0-9]{1,5}", host)
           for host in args.allow_host):
        parser.error("allowed hosts are limited to loopback and the Docker Desktop host alias")
    exporter = OtlpHttpExporter(args.otlp_endpoint) if args.otlp_endpoint else None
    tracer = Tracer(SERVICE, exporter, args.trace_sample if exporter else 0.0)
    with serve(args.port, args.allow_host, args.max_inflight, args.log, tracer) as server:
        if exporter:
            exporter.on_outcome = server.workload.span_outcome
        print(f"http://{HOST}:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if exporter:
                exporter.close()


if __name__ == "__main__":
    main()
