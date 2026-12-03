"""CloudOps Intelligence pipeline over the local Prometheus of the lab.

OBSERVE -> DETECT -> CORRELATE -> PREDICT -> DIAGNOSE -> PLAN -> VALIDATE POLICY ->
APPROVE -> REMEDIATE -> VERIFY -> ROLLBACK (if needed) -> RECORD.

Data sources are restricted to loopback endpoints. Remediation uses the typed
executors in ``EXECUTORS``; nothing here can reach a cloud API or a shell.
"""

from http.client import HTTPConnection
import json
from time import sleep, time
from urllib.parse import urlencode, urlsplit

from cloud360.aiops import detectors, forecast, rca
from cloud360.aiops.remediation import Remediator
from cloud360.tracing import LOOPBACK

TOPOLOGY = {"loadgen": ["credit-workload"], "credit-workload": []}
QUERIES = {
    "error_ratio": '(sum(rate(cloud360_http_requests_total{route="/v1/predict",code=~"5.."}[30s]))'
                   ' or 0 * sum(rate(cloud360_http_requests_total{route="/v1/predict"}[30s])))'
                   ' / clamp_min(sum(rate(cloud360_http_requests_total{route="/v1/predict"}[30s])), 1e-9)',
    "p95_latency_s": 'histogram_quantile(0.95, sum by (le) '
                     '(rate(cloud360_http_request_duration_seconds_bucket{route="/v1/predict"}[30s])))',
    "rps": 'sum(rate(cloud360_http_requests_total{route="/v1/predict"}[30s]))',
    "inflight": "sum(cloud360_inflight_requests)",
    "chaos_errors": 'max(cloud360_chaos_active{fault="errors"})',
    "chaos_latency": 'max(cloud360_chaos_active{fault="latency"})',
}
ERROR_SLO = 0.01
LATENCY_SLO_S = 0.5


def loopback(url):
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in LOOPBACK or not parts.port:
        raise ValueError("AIOps sources and targets must be http loopback endpoints with a port")
    return parts.hostname, parts.port


class Prometheus:
    def __init__(self, url):
        self.host, self.port = loopback(url)

    def get(self, path, params):
        connection = HTTPConnection(self.host, self.port, timeout=10)
        try:
            connection.request("GET", f"{path}?{urlencode(params)}")
            response = connection.getresponse()
            payload = json.loads(response.read())
        finally:
            connection.close()
        if response.status != 200 or payload.get("status") != "success":
            raise RuntimeError(f"prometheus query failed with HTTP {response.status}")
        return payload["data"]

    def range(self, query, start, end, step):
        data = self.get("/api/v1/query_range", {"query": query, "start": start, "end": end, "step": step})
        if not data["result"]:
            return []
        return [(float(t), _number(v)) for t, v in data["result"][0]["values"]]

    def alerts(self):
        return [{"name": row["labels"].get("alertname"), "state": row["state"],
                 "active_at": row.get("activeAt")} for row in self.get("/api/v1/alerts", {})["alerts"]]


def _number(value):
    number = float(value)
    return 0.0 if number != number else number  # NaN (no traffic) becomes 0


def http_call(url, method, path):
    host, port = loopback(url)
    connection = HTTPConnection(host, port, timeout=5)
    try:
        connection.request(method, path)
        response = connection.getresponse()
        return response.status, json.loads(response.read() or b"{}")
    finally:
        connection.close()


def executors_for(workload_url):
    def clear_fault_injection(target):
        status, body = http_call(workload_url, "DELETE", "/v1/chaos")
        if status != 200 or body.get("active"):
            raise RuntimeError("fault injection was not cleared")
        return {"chaos": body}

    def notify_incident(target):
        return {"notified": "local audit log"}

    return {"clear_fault_injection": clear_fault_injection, "notify_incident": notify_incident}


def observe(prometheus, window_s=300, step_s=5, now=None):
    end = now or time()
    return {name: prometheus.range(query, end - window_s, end, step_s) for name, query in QUERIES.items()}


def detect(signals):
    findings = {}
    for name, limit in (("error_ratio", ERROR_SLO), ("p95_latency_s", LATENCY_SLO_S)):
        points = signals.get(name, [])
        values = [value for _, value in points]
        if len(values) < 5:
            findings[name] = {"state": "insufficient_data", "points": len(values)}
            continue
        flags = {"static_slo": detectors.static_threshold(values, limit), "ewma": detectors.ewma(values, warmup=5),
                 "mad": detectors.mad(values, warmup=5)}
        tail = slice(-6, None)
        firing = {method: any(series[tail]) for method, series in flags.items()}
        onset = next((points[index][0] for index, flag in enumerate(flags["static_slo"]) if flag), None)
        findings[name] = {"state": "anomalous" if firing["static_slo"] or (firing["ewma"] and firing["mad"])
                          else "normal", "latest": round(values[-1], 5), "slo": limit,
                          "methods": firing, "onset": onset}
    return findings


def plan(findings, signals):
    errors = findings.get("error_ratio", {}).get("state") == "anomalous"
    latency = findings.get("p95_latency_s", {}).get("state") == "anomalous"
    chaos = any(value for _, value in signals.get("chaos_errors", [])[-3:]) or \
        any(value for _, value in signals.get("chaos_latency", [])[-3:])
    if not (errors or latency):
        return None, []
    onsets = {"credit-workload": min(onset for onset in (findings.get("error_ratio", {}).get("onset"),
                                                          findings.get("p95_latency_s", {}).get("onset"))
                                     if onset is not None)} if any(
        findings.get(name, {}).get("onset") for name in ("error_ratio", "p95_latency_s")) else {}
    changes = [{"service": "credit-workload", "at": onsets["credit-workload"] - 5, "kind": "fault_injection"}] \
        if chaos and onsets else []
    diagnosis = rca.rank(TOPOLOGY, onsets, changes)
    confidence = diagnosis["hypotheses"][0]["confidence"] if diagnosis["hypotheses"] else 0.0
    proposals = [{"action": "notify_incident", "target": "credit-workload", "params": {}}]
    if chaos:
        proposals.insert(0, {"action": "clear_fault_injection", "target": "credit-workload", "params": {}})
    else:
        proposals.insert(0, {"action": "set_concurrency_limit", "target": "credit-workload", "params": {"limit": 8}})
    incident = {"id": f"inc-{int(onsets.get('credit-workload', time()))}", "confidence": confidence,
                "symptoms": [name for name in ("error_ratio", "p95_latency_s")
                             if findings.get(name, {}).get("state") == "anomalous"],
                "probable_cause": "active fault injection" if chaos else "saturation or unknown",
                "diagnosis": diagnosis}
    return incident, proposals


def predict(signals, capacity_rps=None):
    rps = [value for _, value in signals.get("rps", [])]
    if len(rps) < 12:
        return {"state": "insufficient_data"}
    result = {"state": "ok", "naive_next": forecast.naive(rps, 6), "holt_next": [round(v, 3)
                                                                             for v in forecast.holt(rps, 6)]}
    if capacity_rps:
        result["replicas"] = forecast.replicas_needed(result["holt_next"], capacity_rps)
    return result


def run_pipeline(prometheus_url, workload_url, mode="recommend_only", approved_by=None, audit_path=None,
                 verify_wait_s=75, window_s=300, capacity_rps=None):
    prometheus = Prometheus(prometheus_url)
    loopback(workload_url)
    timeline = []
    signals = observe(prometheus, window_s)
    timeline.append({"stage": "observe", "series": {name: len(points) for name, points in signals.items()}})
    findings = detect(signals)
    timeline.append({"stage": "detect", "findings": findings})
    alerts = prometheus.alerts()
    timeline.append({"stage": "correlate", "alerts": alerts})
    timeline.append({"stage": "predict", "forecast": predict(signals, capacity_rps)})
    incident, proposals = plan(findings, signals)
    if incident is None:
        timeline.append({"stage": "diagnose", "result": "no incident"})
        return {"incident": None, "timeline": timeline}
    timeline.append({"stage": "diagnose", "incident": incident})
    remediator = Remediator(mode, executors_for(workload_url), audit_path)
    decisions = [remediator.apply(proposal, incident, approved_by) for proposal in proposals]
    timeline.append({"stage": "plan_validate_approve_remediate", "decisions": decisions})
    executed = any(entry["outcome"] == "executed" and entry["action"] != "notify_incident" for entry in decisions)
    verification = None
    if executed:
        sleep(verify_wait_s)
        after = detect(observe(prometheus, 60))
        recovered = all(after.get(name, {}).get("state") != "anomalous" for name in incident["symptoms"])
        verification = {"recovered": recovered, "findings": after}
        timeline.append({"stage": "verify", **verification})
        if not recovered:
            timeline.append({"stage": "rollback", "result": "escalate to human; automatic actions stopped"})
    timeline.append({"stage": "record", "audit_entries": len(remediator.audit)})
    return {"incident": incident, "decisions": decisions, "verification": verification, "timeline": timeline,
            "audit": remediator.audit}
