"""Minimal stdlib tracing for Cloud 360 lab services, exported as OTLP/HTTP JSON.

Spans carry W3C ``traceparent`` context, a fixed attribute allowlist (no payloads,
no customer fields) and are exported in the background so a slow or absent collector
never blocks a request. Sampling is decided when the root span starts; a trace that
ends with an error is always kept, so every failed request can be followed from its
log line (``trace_id``) to Jaeger.
"""

from http.client import HTTPConnection, HTTPException
import json
import queue
import random
import re
import secrets
from threading import Event, Lock, Thread
from time import time_ns
from urllib.parse import urlsplit

SERVER, INTERNAL, CLIENT = 2, 1, 3  # OTLP SpanKind
ATTRIBUTES = {"http.request.method", "http.route", "http.response.status_code", "cloud360.tenant",
              "cloud360.correlation_id", "cloud360.model_version", "cloud360.records", "cloud360.fault",
              "cloud360.result_rows", "cloud360.stage", "error.type"}
TRACEPARENT = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})")
LOOPBACK = ("127.0.0.1", "localhost")
MAX_SPANS_PER_TRACE = 64


def parse_traceparent(value):
    match = TRACEPARENT.fullmatch(value or "")
    if not match or match.group(1) == "0" * 32 or match.group(2) == "0" * 16:
        return None
    return match.group(1), match.group(2), int(match.group(3), 16) & 1 == 1


class Span:
    def __init__(self, tracer, name, kind, trace_id, parent_id, root, attributes):
        self.tracer, self.name, self.kind = tracer, name, kind
        self.trace_id, self.span_id, self.parent_id = trace_id, secrets.token_hex(8), parent_id
        self.root = root or self
        self.start_ns, self.end_ns = time_ns(), None
        self.attributes, self.error = {}, None
        self.set(**attributes)
        if root is None:
            self.finished, self.lock, self.failed = [], Lock(), False

    @property
    def traceparent(self):
        return f"00-{self.trace_id}-{self.span_id}-{'01' if self.root.sampled else '00'}"

    def set(self, **attributes):
        for key, value in attributes.items():
            name = key.replace("__", ".")
            if name not in ATTRIBUTES:
                raise ValueError(f"span attribute outside the allowlist: {name}")
            if isinstance(value, (str, int, float, bool)):
                self.attributes[name] = value[:128] if isinstance(value, str) else value
        return self

    def fail(self, kind):
        self.error = str(kind)[:64]
        self.set(error__type=self.error)
        self.root.failed = True
        return self

    def child(self, name, kind=INTERNAL, **attributes):
        return Span(self.tracer, name, kind, self.trace_id, self.span_id, self.root, attributes)

    def end(self):
        if self.end_ns is not None:
            return
        self.end_ns = time_ns()
        root = self.root
        with root.lock:
            if len(root.finished) < MAX_SPANS_PER_TRACE:
                root.finished.append(self)
        if self is root:
            self.tracer.finish(root)

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind is not None:
            self.fail(kind.__name__)
        self.end()
        return False

    def otlp(self):
        span = {"traceId": self.trace_id, "spanId": self.span_id, "name": self.name, "kind": self.kind,
                "startTimeUnixNano": str(self.start_ns), "endTimeUnixNano": str(self.end_ns),
                "attributes": [_attribute(key, value) for key, value in sorted(self.attributes.items())],
                "status": {"code": 2, "message": self.error} if self.error else {"code": 1 if self.kind == SERVER
                                                                                  else 0}}
        if self.parent_id:
            span["parentSpanId"] = self.parent_id
        return span


def _attribute(key, value):
    if isinstance(value, bool):
        typed = {"boolValue": value}
    elif isinstance(value, int):
        typed = {"intValue": str(value)}
    elif isinstance(value, float):
        typed = {"doubleValue": value}
    else:
        typed = {"stringValue": value}
    return {"key": key, "value": typed}


class Tracer:
    def __init__(self, service, exporter=None, sample_ratio=1.0, rng=random.random):
        if not 0.0 <= sample_ratio <= 1.0:
            raise ValueError("sample_ratio must be within 0..1")
        self.service, self.exporter, self.sample_ratio, self.rng = service, exporter, sample_ratio, rng

    def start(self, name, kind=SERVER, traceparent=None, **attributes):
        parent = parse_traceparent(traceparent)
        trace_id, parent_id = (parent[0], parent[1]) if parent else (secrets.token_hex(16), None)
        span = Span(self, name, kind, trace_id, parent_id, None, attributes)
        span.sampled = parent[2] if parent else self.rng() < self.sample_ratio
        return span

    def finish(self, root):
        if self.exporter is not None and (root.sampled or root.failed):
            self.exporter.submit(self.service, [span.otlp() for span in root.finished])


class MemoryExporter:
    """Keeps exported spans in memory (tests and dry runs)."""

    def __init__(self):
        self.spans, self.lock = [], Lock()

    def submit(self, service, spans):
        with self.lock:
            self.spans.extend({"service": service, **span} for span in spans)


class OtlpHttpExporter:
    """Batched background export to an OTLP/HTTP collector on loopback (e.g. Jaeger :4318)."""

    def __init__(self, endpoint, max_queue=4096, batch=256, interval_s=1.0, timeout_s=3.0, on_outcome=None):
        parts = urlsplit(endpoint)
        if parts.scheme != "http" or parts.hostname not in LOOPBACK or not parts.port:
            raise ValueError("the OTLP endpoint must be http on loopback with an explicit port")
        self.host, self.port, self.path = parts.hostname, parts.port, parts.path or "/v1/traces"
        self.queue, self.batch, self.interval_s, self.timeout_s = queue.Queue(max_queue), batch, interval_s, timeout_s
        self.on_outcome = on_outcome or (lambda outcome, count: None)
        self.stats = {"exported": 0, "dropped": 0, "failed": 0}
        self.closed = Event()
        self.thread = Thread(target=self.run, daemon=True)
        self.thread.start()

    def submit(self, service, spans):
        for span in spans:
            try:
                self.queue.put_nowait((service, span))
            except queue.Full:
                self.count("dropped", 1)

    def count(self, outcome, amount):
        self.stats[outcome] += amount
        self.on_outcome(outcome, amount)

    def drain(self):
        items = []
        while len(items) < self.batch:
            try:
                items.append(self.queue.get_nowait())
            except queue.Empty:
                break
        return items

    def run(self):
        while not self.closed.wait(self.interval_s):
            self.flush()
        self.flush()

    def flush(self):
        while True:
            items = self.drain()
            if not items:
                return
            by_service = {}
            for service, span in items:
                by_service.setdefault(service, []).append(span)
            body = json.dumps({"resourceSpans": [
                {"resource": {"attributes": [_attribute("service.name", service)]},
                 "scopeSpans": [{"scope": {"name": "cloud360.tracing", "version": "1"}, "spans": spans}]}
                for service, spans in by_service.items()]}).encode()
            connection = HTTPConnection(self.host, self.port, timeout=self.timeout_s)
            try:
                connection.request("POST", self.path, body, {"Content-Type": "application/json"})
                response = connection.getresponse()
                response.read()
                self.count("exported" if 200 <= response.status < 300 else "failed", len(items))
            except (OSError, HTTPException):
                self.count("failed", len(items))
            finally:
                connection.close()

    def close(self):
        self.closed.set()
        self.thread.join(timeout=self.timeout_s + self.interval_s + 1)
