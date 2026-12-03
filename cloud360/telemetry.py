"""Stdlib Prometheus exposition and structured logs shared by every Cloud 360 service.

Label values are restricted to declared allowlists so that customer, request or
prompt identifiers can never become unbounded Prometheus label values.
"""

from bisect import bisect_left
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from threading import Lock

NAME = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")
DEFAULT_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
MAX_SERIES = 512


def _escape(value):
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


class Metric:
    kind = "untyped"

    def __init__(self, registry, name, help_text, labels=None):
        if not NAME.fullmatch(name):
            raise ValueError(f"invalid metric name: {name}")
        self.name, self.help, self.labels = name, help_text, dict(labels or {})
        for label, allowed in self.labels.items():
            if not NAME.fullmatch(label) or not allowed or not all(isinstance(item, str) for item in allowed):
                raise ValueError(f"label {label} needs a non-empty allowlist")
        self.lock = Lock()
        self.series = {}
        registry.register(self)

    def key(self, values):
        if set(values) != set(self.labels):
            raise ValueError(f"{self.name} expects labels {sorted(self.labels)}")
        for label, value in values.items():
            if value not in self.labels[label]:
                raise ValueError(f"{self.name}: value outside the allowlist for {label}")
        key = tuple(sorted(values.items()))
        if key not in self.series and len(self.series) >= MAX_SERIES:
            raise ValueError(f"{self.name}: series limit reached")
        return key

    @staticmethod
    def render_labels(key, extra=()):
        pairs = [*key, *extra]
        return "{" + ",".join(f'{name}="{_escape(value)}"' for name, value in pairs) + "}" if pairs else ""


class Counter(Metric):
    kind = "counter"

    def inc(self, amount=1.0, **labels):
        if amount < 0:
            raise ValueError("counters only increase")
        with self.lock:
            key = self.key(labels)
            self.series[key] = self.series.get(key, 0.0) + amount

    def value(self, **labels):
        return self.series.get(tuple(sorted(labels.items())), 0.0)

    def samples(self):
        return [(self.name, key, value) for key, value in sorted(self.series.items())]


class Gauge(Counter):
    kind = "gauge"

    def set(self, value, **labels):
        with self.lock:
            self.series[self.key(labels)] = float(value)

    def inc(self, amount=1.0, **labels):
        with self.lock:
            key = self.key(labels)
            self.series[key] = self.series.get(key, 0.0) + amount


class Histogram(Metric):
    kind = "histogram"

    def __init__(self, registry, name, help_text, labels=None, buckets=DEFAULT_BUCKETS):
        if list(buckets) != sorted(set(buckets)):
            raise ValueError("buckets must be increasing")
        self.buckets = tuple(buckets)
        super().__init__(registry, name, help_text, labels)

    def observe(self, value, **labels):
        with self.lock:
            key = self.key(labels)
            counts, total = self.series.get(key, ([0] * len(self.buckets), [0, 0.0]))
            index = bisect_left(self.buckets, value)
            if index < len(counts):
                counts[index] += 1
            total[0] += 1
            total[1] += value
            self.series[key] = (counts, total)

    def samples(self):
        rows = []
        for key, (counts, (count, total)) in sorted(self.series.items()):
            running = 0
            for bound, hits in zip(self.buckets, counts):
                running += hits
                rows.append((f"{self.name}_bucket", key, running, (("le", repr(float(bound))),)))
            rows.append((f"{self.name}_bucket", key, count, (("le", "+Inf"),)))
            rows.append((f"{self.name}_count", key, count, ()))
            rows.append((f"{self.name}_sum", key, total, ()))
        return rows


class Registry:
    def __init__(self):
        self.metrics = {}

    def register(self, metric):
        if metric.name in self.metrics:
            raise ValueError(f"duplicate metric {metric.name}")
        self.metrics[metric.name] = metric

    def render(self):
        lines = []
        for metric in self.metrics.values():
            lines += [f"# HELP {metric.name} {metric.help}", f"# TYPE {metric.name} {metric.kind}"]
            for row in metric.samples():
                name, key, value = row[:3]
                extra = row[3] if len(row) > 3 else ()
                lines.append(f"{name}{Metric.render_labels(key, extra)} {float(value)!r}")
        return ("\n".join(lines) + "\n").encode()

    def names(self):
        return sorted(self.metrics)


class JsonLog:
    """Append-only JSON lines with a fixed field allowlist (no payloads, no PII)."""

    FIELDS = {"service", "event", "route", "status", "duration_ms", "correlation_id", "trace_id", "run_id",
              "fault", "level", "detail"}

    def __init__(self, service, path=None):
        self.service, self.path, self.lock = service, Path(path) if path else None, Lock()

    def write(self, event, **fields):
        unknown = set(fields) - self.FIELDS
        if unknown:
            raise ValueError(f"log fields outside the allowlist: {sorted(unknown)}")
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "service": self.service, "event": event, **fields}
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
        if self.path is not None:
            with self.lock, self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        return record
