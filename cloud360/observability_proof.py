"""End-to-end proof: workload -> metrics/logs -> SLO alert -> webhook -> AIOps -> remediation -> recovery.

  py -3.10 -B -m cloud360.observability_proof [--approve-lab-remediation]

Without the flag the AIOps engine runs in ``recommend_only`` and the fault expires by
its own TTL. With the flag, the single allowlisted action ``clear_fault_injection`` on
the disposable lab workload is approved for this run. Everything runs on loopback; the
lab profile is torn down at the end (containers, network and lab-owned volumes).
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
from threading import Thread
from time import monotonic, sleep, time
from urllib.parse import urlencode
from uuid import uuid4
import base64

from cloud360 import alert_receiver, loadgen, tracing, workload
from cloud360.aiops import engine
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr15"
PROM = "http://127.0.0.1:19090"
WORKLOAD_PORT, RECEIVER_PORT = 8780, 8790
ALERT = "Cloud360ErrorBudgetFastBurn"
LATENCY_ALERT, SATURATION_ALERT = "Cloud360LatencyP95High", "Cloud360Saturation"
OTLP = "http://127.0.0.1:14318/v1/traces"
TRACE_SAMPLE = 0.2  # head sampling for successes; error traces are always kept


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_json(port, path, params=None, auth=None):
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Authorization": "Basic " + base64.b64encode(auth.encode()).decode()} if auth else {}
    try:
        connection.request("GET", path + (f"?{urlencode(params)}" if params else ""), headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read() or b"null")
    finally:
        connection.close()


def prom_value(query):
    status, payload = get_json(19090, "/api/v1/query", {"query": query})
    if status != 200 or not payload["data"]["result"]:
        return None
    return float(payload["data"]["result"][0]["value"][1])


def wait_until(predicate, timeout, interval=2.0):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            value = predicate()
        except (OSError, ValueError, KeyError):
            value = None
        if value:
            return value
        sleep(interval)
    return None


def alert_state(name):
    status, payload = get_json(19090, "/api/v1/alerts")
    states = [row["state"] for row in payload["data"]["alerts"] if row["labels"].get("alertname") == name]
    return states[0] if states else "inactive"


class Proof:
    def __init__(self, approve):
        self.approve = approve
        self.run_id = f"cloud360-pr15-obs-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, ok, **detail):
        self.checks.append({"name": name, "status": "PASS" if ok else "FAIL", **detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return ok

    def execute(self):
        started = utc()
        log_file = lab.lab_dir() / "logs" / "credit-workload.jsonl"
        servers, load, self.exporter = [], None, None
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        try:
            lab.require_local_docker()
            free = all(lab.port_free(port) for port in (WORKLOAD_PORT, RECEIVER_PORT))
            if not self.check("preflight_local_docker_and_ports", free):
                return self.finish(started)
            t0 = monotonic()
            lab.up(["observability"])
            self.check("lab_profile_up", True, seconds=round(monotonic() - t0, 1),
                       services=sorted(row["service"] for row in lab.status()))
            log_file.parent.mkdir(parents=True, exist_ok=True)
            receiver = alert_receiver.serve(RECEIVER_PORT, (f"host.docker.internal:{RECEIVER_PORT}",))
            self.exporter = tracing.OtlpHttpExporter(OTLP)
            tracer = tracing.Tracer(workload.SERVICE, self.exporter, TRACE_SAMPLE)
            service = workload.serve(WORKLOAD_PORT, (f"host.docker.internal:{WORKLOAD_PORT}",), 16, log_file, tracer)
            self.exporter.on_outcome = service.workload.span_outcome
            servers = [receiver, service]
            for server in servers:
                Thread(target=server.serve_forever, daemon=True).start()
            up = wait_until(lambda: prom_value('up{job="credit-workload"}') == 1.0, 120)
            self.check("prometheus_scrapes_workload", bool(up))
            status, rules = get_json(19090, "/api/v1/rules")
            names = sorted(rule["name"] for group in rules["data"]["groups"] for rule in group["rules"])
            self.check("slo_rules_loaded", ALERT in names and "cloud360:errors:ratio30s" in names, rules=len(names))

            load = loadgen.Run("127.0.0.1", WORKLOAD_PORT, [(6, 900)], think_s=0.05, stop_error_rate=0.9)
            load_thread = Thread(target=load.execute, daemon=True)
            load_thread.start()
            sleep(45)
            baseline = prom_value("cloud360:errors:ratio30s")
            rps = prom_value("cloud360:requests:rate30s")
            self.check("baseline_healthy", baseline is not None and baseline < 0.001 and (rps or 0) > 1,
                       error_ratio=baseline, rps=rps)

            injected_at = monotonic()
            injected_epoch = time()
            service.workload.chaos.configure(error_rate=0.3, latency_ms=0, duration_s=300)
            service.workload.refresh_chaos()
            service.workload.log.write("chaos_configured", level="warning", fault="error_rate=0.3", run_id=self.run_id)
            firing = wait_until(lambda: alert_state(ALERT) == "firing", 180)
            mttd = round(monotonic() - injected_at, 1)
            self.check("slo_burn_alert_fires", bool(firing), mttd_s=mttd)
            notified = receiver.inbox.wait_for(ALERT, "firing", 90)
            self.check("alertmanager_webhook_delivers_firing", notified is not None,
                       seconds_from_injection=round(monotonic() - injected_at, 1))

            mode = "approved" if self.approve else "recommend_only"
            result = engine.run_pipeline(PROM, f"http://127.0.0.1:{WORKLOAD_PORT}", mode=mode,
                                         approved_by="operator:--approve-lab-remediation" if self.approve else None,
                                         audit_path=EVIDENCE / f"{self.run_id}-audit.jsonl", window_s=240,
                                         capacity_rps=50)
            incident = result["incident"] or {}
            outcomes = {entry["action"]: entry["outcome"] for entry in result.get("decisions", [])}
            self.facts["aiops"] = {"incident": {k: incident.get(k) for k in ("id", "confidence", "symptoms",
                                                                            "probable_cause")},
                                   "top_hypothesis": (incident.get("diagnosis", {}).get("hypotheses") or [{}])[0],
                                   "decisions": outcomes, "verification": result.get("verification"),
                                   "stages": [row["stage"] for row in result["timeline"]]}
            self.check("aiops_detects_and_diagnoses", incident.get("probable_cause") == "active fault injection",
                       symptoms=incident.get("symptoms"), confidence=incident.get("confidence"))
            expected = "executed" if self.approve else "recommended"
            self.check("aiops_governed_remediation", outcomes.get("clear_fault_injection") == expected,
                       outcomes=outcomes)
            if not self.approve:
                service.workload.chaos.clear()
                service.workload.refresh_chaos()
            resolved = wait_until(lambda: alert_state(ALERT) == "inactive", 240, 3.0)
            mttr = round(monotonic() - injected_at, 1)
            self.check("alert_resolves_after_remediation", bool(resolved), mttr_s=mttr)
            self.check("alertmanager_webhook_delivers_resolved",
                       receiver.inbox.wait_for(ALERT, "resolved", 120) is not None)
            self.facts["timing"] = {"injected_epoch": round(injected_epoch, 1), "mttd_s": mttd, "mttr_s": mttr}
            self.latency_and_saturation(service, receiver)

            count = wait_until(lambda: self.loki_errors(), 90, 5.0)
            self.check("loki_ingests_error_logs_with_correlation", bool(count), **(count or {}))
            status, labels = get_json(13100, "/loki/api/v1/labels")
            self.check("log_labels_bounded", status == 200 and "correlation_id" not in labels.get("data", []),
                       labels=labels.get("data"))
            series = prom_value("count(cloud360_http_requests_total)")
            self.check("metric_cardinality_bounded", series is not None and series <= 60, series=series)
            self.traces()
            self.grafana()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            if load is not None:
                load.stop.set()
                self.facts["load"] = {"requests": len(load.samples)}
            for server in servers:
                server.shutdown()
                server.server_close()
            if self.exporter is not None:
                self.exporter.close()
                self.facts["tracing"] = dict(self.exporter.stats)
            self.teardown()
        return self.finish(started)

    def latency_and_saturation(self, service, receiver):
        """Slow every request and add load until the bulkhead fills; both alerts must fire and resolve."""
        burst = loadgen.Run("127.0.0.1", WORKLOAD_PORT, [(12, 600)], think_s=0.0, stop_error_rate=0.99,
                            stop_p95_s=60.0)
        started = monotonic()
        service.workload.chaos.configure(error_rate=0.0, latency_ms=800, duration_s=300)
        service.workload.refresh_chaos()
        service.workload.log.write("chaos_configured", level="warning", fault="latency_ms=800", run_id=self.run_id)
        Thread(target=burst.execute, daemon=True).start()
        try:
            detected = {}
            for name in (LATENCY_ALERT, SATURATION_ALERT):
                firing = wait_until(lambda: alert_state(name) == "firing", 180)
                detected[name] = round(monotonic() - started, 1) if firing else None
            p95 = prom_value('cloud360:latency:p95_30s{service="credit-workload"}')
            inflight = prom_value("sum(cloud360_inflight_requests)")
            self.check("latency_alert_fires", detected[LATENCY_ALERT] is not None,
                       mttd_s=detected[LATENCY_ALERT], p95_s=p95)
            self.check("saturation_alert_fires", detected[SATURATION_ALERT] is not None,
                       mttd_s=detected[SATURATION_ALERT], inflight=inflight)
            self.check("alertmanager_delivers_latency_and_saturation",
                       all(receiver.inbox.wait_for(name, "firing", 90) is not None
                           for name in (LATENCY_ALERT, SATURATION_ALERT)))
        finally:
            burst.stop.set()
            service.workload.chaos.clear()
            service.workload.refresh_chaos()
        cleared = monotonic()
        resolved = {name: wait_until(lambda: alert_state(name) == "inactive", 240, 3.0)
                    for name in (LATENCY_ALERT, SATURATION_ALERT)}
        self.check("latency_and_saturation_resolve", all(resolved.values()),
                   seconds_after_clear=round(monotonic() - cleared, 1))
        self.facts["latency_saturation"] = {"mttd_s": detected, "p95_s": p95, "inflight": inflight,
                                            "burst_requests": len(burst.samples)}

    def loki_errors(self):
        params = {"query": '{job="cloud360", level="error"}', "limit": "5",
                  "start": str(int((time() - 900) * 1e9)), "end": str(int(time() * 1e9))}
        status, payload = get_json(13100, "/loki/api/v1/query_range", params)
        lines = [json.loads(value[1]) for stream in payload["data"]["result"] for value in stream["values"]]
        if status != 200 or not lines:
            return None
        sample = lines[0]
        return {"lines_sampled": len(lines), "has_correlation_id": bool(sample.get("correlation_id")),
                "sample_status": sample.get("status")}

    def traces(self):
        self.exporter.flush()
        traces = wait_until(lambda: self.jaeger_traces(), 60, 3.0)
        self.check("traces_exported_to_jaeger", bool(traces), **(traces or {}), exporter=dict(self.exporter.stats))
        linked = wait_until(lambda: self.log_trace_link(), 60, 3.0)
        self.check("error_log_links_to_trace", bool(linked), **(linked or {}))

    def jaeger_traces(self):
        status, payload = get_json(16686, "/api/traces", {"service": workload.SERVICE, "limit": "50",
                                                          "lookback": "1h"})
        rows = (payload or {}).get("data") or []
        if status != 200 or not rows:
            return None
        predict = [trace for trace in rows if any(span["operationName"] == "POST /v1/predict"
                                                  for span in trace["spans"])]
        complete = [trace for trace in predict if len(trace["spans"]) >= 2 and all(
            span["references"][0]["spanID"] in {other["spanID"] for other in trace["spans"]}
            for span in trace["spans"] if span["references"])]
        operations = sorted({span["operationName"] for trace in rows for span in trace["spans"]})
        return {"traces": len(rows), "predict_traces_linked": len(complete),
                "operations": operations[:12]} if complete else None

    def log_trace_link(self):
        params = {"query": '{job="cloud360", level="error"} |= "trace_id"', "limit": "20",
                  "start": str(int((time() - 900) * 1e9)), "end": str(int(time() * 1e9))}
        status, payload = get_json(13100, "/loki/api/v1/query_range", params)
        lines = [json.loads(value[1]) for stream in (payload or {}).get("data", {}).get("result", [])
                 for value in stream["values"]]
        for line in lines:
            trace_id = line.get("trace_id")
            if not trace_id:
                continue
            status, found = get_json(16686, f"/api/traces/{trace_id}")
            spans = ((found or {}).get("data") or [{}])[0].get("spans", [])
            errors = [span for span in spans if any(tag["key"] == "error" and tag["value"] in (True, "true")
                                                    for tag in span.get("tags", []))]
            if status == 200 and errors:
                return {"log_status": line.get("status"), "spans_in_trace": len(spans), "error_spans": len(errors)}
        return None

    def grafana(self):
        # Grafana 12 runs its database migrations on first start and resets connections meanwhile.
        wait_until(lambda: get_json(13000, "/api/health")[0] == 200, 180)
        status, health = get_json(13000, "/api/health")
        self.check("grafana_healthy", status == 200 and health.get("database") == "ok", version=health.get("version"))
        password = lab.lab_secrets()["CLOUD360_GRAFANA_PASSWORD"]
        status, found = get_json(13000, "/api/search", {"query": "Cloud 360"}, auth=f"admin:{password}")
        uids = [row.get("uid") for row in found or []]
        self.check("grafana_dashboard_provisioned", "cloud360-sre" in uids, uids=uids)
        status, sources = get_json(13000, "/api/datasources", auth=f"admin:{password}")
        self.check("grafana_datasources_provisioned",
                   {"cloud360-prometheus", "cloud360-loki", "cloud360-jaeger"} <= {row["uid"] for row in sources or []})

    def teardown(self):
        try:
            remaining = lab.down(["observability"], volumes=True)
            ports = all(lab.port_free(port) for port in (19090, 19093, 13000, 13100, 16686, 14318,
                                                          WORKLOAD_PORT, RECEIVER_PORT))
            self.check("teardown_verified", not remaining and ports, remaining=[row["name"] for row in remaining])
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            self.check("teardown_verified", False, error=str(error)[:300])

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] == "PASS" for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "scope": "local lab on loopback; synthetic workload",
                  "started_utc": started, "finished_utc": utc(), "source_commit": commit,
                  "worktree_dirty": dirty, "mode": "approved" if self.approve else "recommend_only",
                  "real_cloud_spend_brl": 0, "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        path = EVIDENCE / f"{self.run_id}.json"
        data = json.dumps(record, indent=2, sort_keys=True).encode()
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--approve-lab-remediation", action="store_true")
    args = parser.parse_args()
    record = Proof(args.approve_lab_remediation).execute()
    raise SystemExit(0 if record["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
