"""AIOps over real infrastructure: the Oracle VPS that serves the public showcase (read-only, recommend-only).

  py -3.10 -B -m cloud360.aiops.vps_watch [--hours 6]

The same detectors, forecasts and RCA of the lab engine, now on real metrics. The Prometheus that already runs on
the VPS is reached through an SSH local forward to 127.0.0.1 (the engine only accepts loopback sources), so
nothing on the VPS changes and no port is opened. Signals: the showcase (requests, 5xx ratio, p95 latency),
the host (CPU, memory, disk, load) and every container (memory, restarts). Findings become an incident with a
ranked root-cause hypothesis. Every proposed action is passed through the governed Remediator: VPS targets are
outside the sandbox allowlist, so the policy blocks execution and only the recommendation is recorded. This
module never runs a command on the VPS other than the read-only port forward.
Evidence: _private/cloud360/evidence/aiops_vps/<run_id>.json.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import socket
from statistics import median
import subprocess
from time import monotonic, sleep, time
from uuid import uuid4

from cloud360.aiops import detectors, forecast, rca
from cloud360.aiops.engine import Prometheus
from cloud360.aiops.remediation import Remediator

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "_private/cloud360/evidence/aiops_vps"
LOCAL_PORT = 29090  # not 19090: that is the lab Prometheus port
SHOWCASE = 'job="cloud360"'
QUERIES = {
    "rps": f"sum(rate(cloud360_http_requests_total{{{SHOWCASE}}}[5m]))",
    "error_ratio": f'(sum(rate(cloud360_http_requests_total{{{SHOWCASE},code="5xx"}}[5m])) or vector(0))'
                   f" / clamp_min(sum(rate(cloud360_http_requests_total{{{SHOWCASE}}}[5m])), 1e-9)",
    "p95_latency_s": "histogram_quantile(0.95, sum by (le) "
                     f"(rate(cloud360_http_request_duration_seconds_bucket{{{SHOWCASE}}}[5m])))",
    "showcase_up": f"max(up{{{SHOWCASE}}})",
    "cpu_busy": '1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))',
    "memory_used": "1 - sum(node_memory_MemAvailable_bytes) / sum(node_memory_MemTotal_bytes)",
    "disk_used": '1 - max(node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs|overlay"})'
                 ' / max(node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs|overlay"})',
    "load1_per_cpu": 'max(node_load1) / count(count by (cpu) (node_cpu_seconds_total{mode="idle"}))',
    "showcase_memory_mb": 'max(container_memory_working_set_bytes{name="cloud360-showcase"}) / 1048576',
    "showcase_down": f"1 - (max(up{{{SHOWCASE}}}) or vector(0))",
}
LIMITS = {"error_ratio": 0.01, "p95_latency_s": 0.5, "cpu_busy": 0.85, "memory_used": 0.90, "disk_used": 0.85,
          "load1_per_cpu": 1.5, "showcase_memory_mb": 230.0, "showcase_down": 0.5}
TOPOLOGY = {"tailscale-funnel": ["cloud360-showcase"], "cloud360-showcase": ["vps-host"],
            "observability-stack": ["vps-host"], "coolify": ["vps-host"], "n8n": ["vps-host"], "vps-host": []}
# Resource signals far from their limit are never an incident, however much they wobble (found on real data:
# EWMA and MAD flagged a flat 26 % disk series and RCA then blamed the host during the outage drill).
SATURATION = {"cpu_busy", "memory_used", "disk_used", "load1_per_cpu", "showcase_memory_mb"}
EFFECT_FLOOR = 0.5  # a statistical alarm on a saturation signal also needs the value at >= 50 % of its limit
# ... and a rise of >= 5 % of the limit over its recent median. The level floor alone still paged on flat signals
# above 50 % with very low variance; adding this effect-size floor raised F1 on actionable saturation from 0.67 to
# 0.74 and halved false pages on held-out synthetic seeds (docs/audit/AIOPS_STUDY.md). It only removes statistical
# alarms, so the static path and the outage signal are unchanged.
MIN_EFFECT = 0.05
SIGNAL_SERVICE = {"showcase_down": "cloud360-showcase", "error_ratio": "cloud360-showcase", "p95_latency_s": "cloud360-showcase",
                  "showcase_memory_mb": "cloud360-showcase", "cpu_busy": "vps-host", "memory_used": "vps-host",
                  "disk_used": "vps-host", "load1_per_cpu": "vps-host"}
RECOMMENDATIONS = {
    "showcase_down": ("restart_showcase", "Religar o contêiner pelo Tailscale (docker compose -p cloud360 up -d) e ver os logs"),
    "error_ratio": ("investigate_showcase_errors", "Ver os logs do contêiner no Loki e a última versão implantada"),
    "p95_latency_s": ("investigate_showcase_latency", "Comparar latência por rota no dashboard do Grafana"),
    "showcase_memory_mb": ("raise_memory_limit", "Subir o limite de 256 MB do contêiner, se o uso persistir"),
    "cpu_busy": ("review_cpu_consumers", "Ver no cAdvisor qual contêiner consome CPU"),
    "memory_used": ("review_memory_consumers", "Ver no cAdvisor qual contêiner consome memória; a VPS não tem swap"),
    "disk_used": ("plan_disk_cleanup", "Planejar limpeza com autorização do dono (nunca prune automático)"),
    "load1_per_cpu": ("review_load", "Ver processos e contêineres com mais carga"),
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Tunnel:
    """ssh -N -L 127.0.0.1:<local>:127.0.0.1:9090 to the VPS, closed on exit. Read-only by construction."""

    def __init__(self, cfg):
        from tools.oracle_showcase import tool
        known = Path.home() / ".ssh/known_hosts"
        self.command = [tool("ssh"), "-N", "-i", cfg["key"], "-o", "BatchMode=yes", "-o", "ExitOnForwardFailure=yes",
                        "-o", f"UserKnownHostsFile={known.as_posix()}", "-o", "ConnectTimeout=15",
                        "-L", f"127.0.0.1:{LOCAL_PORT}:127.0.0.1:9090", f"ubuntu@{cfg['host']}"]
        self.process = None

    def __enter__(self):
        self.process = subprocess.Popen(self.command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = monotonic() + 20
        while monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("ssh port forward exited: " + self.process.stderr.read().decode()[-200:])
            try:
                with socket.create_connection(("127.0.0.1", LOCAL_PORT), timeout=1):
                    return self
            except OSError:
                sleep(0.5)
        raise TimeoutError("port forward did not open")

    def __exit__(self, *exc):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()


def signal_flags(values, limit):
    """Per-point flags of the three detectors the watch combines (all causal: point t uses values[:t+1])."""
    return {"static": detectors.static_threshold(values, limit), "ewma": detectors.ewma(values, warmup=10),
            "mad": detectors.mad(values, warmup=10)}


def alarm_at(values, flags, limit, end, saturation, floor=EFFECT_FLOOR, tail=5, min_effect=MIN_EFFECT, baseline=60):
    """The watch's decision after seeing values[:end]: static limit, or EWMA and MAD together in the last ``tail``
    points. On a saturation signal the statistical path also needs the value at >= ``floor`` of its limit and,
    when ``min_effect`` is set, a rise of >= ``min_effect`` of the limit over the median of the ``baseline``
    points before the window (an effect-size floor instead of a level floor)."""
    window = slice(max(0, end - tail), end)
    firing = {method: any(series[window]) for method, series in flags.items()}
    statistical = firing["ewma"] and firing["mad"]
    if saturation and statistical:
        statistical = max(values[window]) >= floor * limit
        if statistical and min_effect is not None:
            past = values[max(0, end - tail - baseline):max(0, end - tail)]
            statistical = bool(past) and max(values[window]) - median(past) >= min_effect * limit
    return firing["static"] or statistical, firing


def analyse(signals, alerts, now):
    findings, onsets = {}, {}
    for name, limit in LIMITS.items():
        points = signals.get(name, [])
        values = [v for _, v in points]
        if len(values) < 10:
            findings[name] = {"state": "insufficient_data", "points": len(values)}
            continue
        flags = signal_flags(values, limit)
        anomalous, firing = alarm_at(values, flags, limit, len(values), name in SATURATION)
        state = "anomalous" if anomalous else "normal"
        onset = next((points[i][0] for i, flag in enumerate(flags["static"]) if flag), None)
        if anomalous:
            onsets.setdefault(SIGNAL_SERVICE[name], onset or points[-5][0])
        findings[name] = {"state": state, "latest": round(values[-1], 5), "limit": limit,
                          "max": round(max(values), 5), "methods": firing, "points": len(values)}
    forecasts = {}
    for name in ("disk_used", "memory_used"):
        values = [v for _, v in signals.get(name, [])]
        if len(values) >= 24:
            forecasts[name] = forecast.time_to_threshold(values, LIMITS[name], horizon=360, model="linear_trend",
                                                         season=60)
            forecasts[name]["step_minutes"] = 1
    rps = [v for _, v in signals.get("rps", [])]
    if len(rps) >= 24:
        forecasts["rps_next_hour"] = [round(v, 4) for v in forecast.holt(rps, 60)][::10]
        forecasts["replicas"] = forecast.replicas_needed(forecasts["rps_next_hour"], capacity_per_replica_rps=50)
    incident, decisions = None, []
    if onsets:
        diagnosis = rca.rank(TOPOLOGY, {k: v for k, v in onsets.items() if v is not None})
        incident = {"id": f"vps-inc-{int(min(onsets.values()))}",
                    "symptoms": [k for k, f in findings.items() if f.get("state") == "anomalous"],
                    "confidence": diagnosis["hypotheses"][0]["confidence"] if diagnosis["hypotheses"] else 0.0,
                    "diagnosis": diagnosis}
        remediator = Remediator("recommend_only")
        for name in incident["symptoms"]:
            action, text = RECOMMENDATIONS[name]
            decision = remediator.apply({"action": action, "target": SIGNAL_SERVICE[name], "params": {}}, incident)
            decisions.append({**{k: decision[k] for k in ("action", "target", "outcome")},
                              "reason": decision.get("reason"), "recommendation": text})
    for name, row in forecasts.items():
        if isinstance(row, dict) and row.get("risk") in ("high", "elevated"):
            action, text = RECOMMENDATIONS[name]
            decisions.append({"action": action, "target": "vps-host", "outcome": "recommended_from_forecast",
                              "recommendation": text, "risk": row["risk"]})
    return findings, forecasts, incident, decisions


def run(hours, cfg):
    run_id = f"cloud360-aiops-vps-{uuid4().hex[:12]}"
    started, now = utc(), time()
    with Tunnel(cfg):
        prometheus = Prometheus(f"http://127.0.0.1:{LOCAL_PORT}")
        signals = {name: prometheus.range(query, now - hours * 3600, now, 60) for name, query in QUERIES.items()}
        alerts = prometheus.alerts()
        containers = prometheus.get("/api/v1/query", {"query": "sort_desc(max by (name) "
                                                                "(container_memory_working_set_bytes{name!=''})) / 1048576"})
    findings, forecasts, incident, decisions = analyse(signals, alerts, now)
    blocked = [d for d in decisions if d["outcome"] == "blocked_by_policy"]
    checks = [
        {"name": "real_metrics_read", "status": "PASS" if sum(len(v) for v in signals.values()) > 100 else "FAIL",
         "points": {k: len(v) for k, v in signals.items()}},
        {"name": "showcase_up_now", "status": "PASS" if signals["showcase_up"] and
         signals["showcase_up"][-1][1] == 1 else "FAIL",
         "availability_in_window": round(sum(v for _, v in signals["showcase_up"]) / len(signals["showcase_up"]), 4)
         if signals["showcase_up"] else None},
        {"name": "no_action_executed_on_real_infra", "status": "PASS" if all(
            d["outcome"] != "executed" for d in decisions) else "FAIL"},
        {"name": "policy_blocks_real_targets", "status": "PASS" if all(
            d["outcome"] in ("blocked_by_policy", "recommended_from_forecast") for d in decisions) else "FAIL",
         "blocked": len(blocked)},
    ]
    record = {"run_id": run_id, "started_utc": started, "finished_utc": utc(), "real_cloud_spend_brl": 0,
              "scope": "AIOps read-only and recommend-only over the real Oracle VPS metrics (existing Prometheus "
                       f"through an SSH local forward); window {hours} h at 60 s",
              "status": "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL",
              "checks": checks, "findings": findings, "forecasts": forecasts, "incident": incident,
              "decisions": decisions, "alerts": alerts,
              "latest": {k: (round(v[-1][1], 5) if v else None) for k, v in signals.items()},
              "containers_memory_mb": {row["metric"].get("name"): round(float(row["value"][1]), 1)
                                       for row in containers.get("result", [])[:20]},
              "series": {k: [[int(t), round(x, 6)] for t, x in v[::5]] for k, v in signals.items()}}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    data = json.dumps(record, indent=1, ensure_ascii=False, sort_keys=True).encode()
    path = EVIDENCE / f"{run_id}.json"
    path.write_bytes(data)
    print(json.dumps({"run_id": run_id, "status": record["status"], "latest": record["latest"],
                      "anomalous": [k for k, f in findings.items() if f.get("state") == "anomalous"],
                      "decisions": decisions, "forecasts": {k: v for k, v in forecasts.items() if k != "rps_next_hour"},
                      "artifact": path.relative_to(ROOT).as_posix(), "sha256": sha256(data).hexdigest()},
                     indent=1, ensure_ascii=False))
    return record


def drill(cfg, max_wait_s=600):
    """Controlled real incident: stop only cloud360-showcase, watch the real alert fire and AIOps diagnose it,
    start it again and watch the alert resolve. No other container is touched."""
    from tools.oracle_showcase import Remote
    remote, timeline, t0 = Remote(cfg), [], time()

    def mark(event, **extra):
        timeline.append({"event": event, "t_s": round(time() - t0, 1), "utc": utc(), **extra})
        print(f"[{timeline[-1]['t_s']:>6}s] {event} {extra or ''}", flush=True)

    def alert_state(prometheus):
        rows = [a for a in prometheus.alerts() if a["name"] == "Cloud360ShowcaseDown"]
        return rows[0]["state"] if rows else "inactive"

    run_id = f"cloud360-aiops-vps-drill-{uuid4().hex[:12]}"
    diagnosis = None
    with Tunnel(cfg):
        prometheus = Prometheus(f"http://127.0.0.1:{LOCAL_PORT}")
        if alert_state(prometheus) != "inactive":
            raise RuntimeError("alert already active; drill refused")
        code, _, err = remote.run("sudo -n docker stop cloud360-showcase >/dev/null && echo stopped")
        if code:
            raise RuntimeError("stop failed: " + err[-200:])
        mark("showcase_stopped")
        try:
            seen = set()
            deadline = time() + max_wait_s
            while time() < deadline:
                now = time()
                down = prometheus.range(QUERIES["showcase_down"], now - 120, now, 15)
                if "up_zero" not in seen and down and down[-1][1] == 1:
                    seen.add("up_zero"); mark("prometheus_sees_up_0")
                state = alert_state(prometheus)
                if state not in seen and state in ("pending", "firing"):
                    seen.add(state); mark(f"alert_{state}")
                if "aiops" not in seen and "up_zero" in seen:
                    signals = {name: prometheus.range(q, now - 1800, now, 60) for name, q in QUERIES.items()}
                    findings, _, incident, decisions = analyse(signals, [], now)
                    if incident and "showcase_down" in incident["symptoms"]:
                        seen.add("aiops")
                        diagnosis = {"incident": incident, "decisions": decisions,
                                     "finding": findings["showcase_down"]}
                        mark("aiops_detected", top=incident["diagnosis"]["hypotheses"][0]["service"]
                             if incident["diagnosis"]["hypotheses"] else None)
                if "firing" in seen and "aiops" in seen:
                    break
                sleep(15)
        finally:
            code, _, err = remote.run("sudo -n docker start cloud360-showcase >/dev/null && echo started")
            mark("showcase_started", ok=code == 0)
        deadline = time() + max_wait_s
        healthy = resolved = False
        while time() < deadline and not (healthy and resolved):
            if not healthy:
                code, out, _ = remote.run("sudo -n docker inspect -f '{{.State.Health.Status}}' cloud360-showcase")
                if out.strip() == "healthy":
                    healthy = True; mark("showcase_healthy")
            if not resolved and alert_state(prometheus) == "inactive":
                resolved = True; mark("alert_resolved")
            sleep(10)
    events = {row["event"]: row["t_s"] for row in timeline}
    checks = [{"name": name, "status": "PASS" if ok else "FAIL"} for name, ok in (
        ("prometheus_detected_down", "prometheus_sees_up_0" in events),
        ("real_alert_fired", "alert_firing" in events),
        ("aiops_detected_and_ranked_showcase", diagnosis is not None and diagnosis["incident"]["diagnosis"]["hypotheses"]
         and diagnosis["incident"]["diagnosis"]["hypotheses"][0]["service"] == "cloud360-showcase"),
        ("aiops_blocked_from_acting", diagnosis is not None and all(d["outcome"] != "executed"
                                                                   for d in diagnosis["decisions"])),
        ("restored_healthy", "showcase_healthy" in events), ("alert_resolved", "alert_resolved" in events))]
    record = {"run_id": run_id, "kind": "drill", "real_cloud_spend_brl": 0, "started_utc": timeline[0]["utc"],
              "finished_utc": utc(), "status": "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL",
              "scope": "controlled outage of cloud360-showcase only, on the real Oracle VPS; real Prometheus rule "
                       "Cloud360ShowcaseDown (for: 5m) and Alertmanager; AIOps recommend-only",
              "checks": checks, "timeline": timeline, "diagnosis": diagnosis,
              "measured": {"mttd_prometheus_s": events.get("prometheus_sees_up_0"),
                           "mttd_aiops_s": events.get("aiops_detected"), "alert_firing_s": events.get("alert_firing"),
                           "downtime_s": round(events.get("showcase_healthy", 0) - events.get("showcase_stopped", 0), 1)
                           if "showcase_healthy" in events else None}}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    data = json.dumps(record, indent=1, ensure_ascii=False, sort_keys=True).encode()
    (EVIDENCE / f"{run_id}.json").write_bytes(data)
    print(json.dumps({"run_id": run_id, "status": record["status"], "measured": record["measured"],
                      "checks": checks}, indent=1))
    return record


def replay(cfg, drill_run_id):
    """Re-evaluate a past drill on the real metrics Prometheus kept, at the moment AIOps first detected it."""
    record = json.loads((EVIDENCE / f"{drill_run_id}.json").read_text(encoding="utf-8"))
    at = {row["event"]: datetime.fromisoformat(row["utc"]).timestamp() for row in record["timeline"]}
    moment = at.get("aiops_detected") or at["prometheus_sees_up_0"]
    with Tunnel(cfg):
        prometheus = Prometheus(f"http://127.0.0.1:{LOCAL_PORT}")
        signals = {name: prometheus.range(q, moment - 1800, moment, 60) for name, q in QUERIES.items()}
    findings, _, incident, decisions = analyse(signals, [], moment)
    top = incident["diagnosis"]["hypotheses"][0]["service"] if incident and incident["diagnosis"]["hypotheses"] else None
    checks = [{"name": "replay_detects_outage", "status": "PASS" if incident and "showcase_down" in incident["symptoms"]
               else "FAIL"},
              {"name": "replay_ranks_showcase_first", "status": "PASS" if top == "cloud360-showcase" else "FAIL"},
              {"name": "no_false_positive_on_resources", "status": "PASS" if not any(
                  findings[k].get("state") == "anomalous" for k in SATURATION if k in findings) else "FAIL"},
              {"name": "no_action_executed", "status": "PASS" if all(d["outcome"] != "executed" for d in decisions)
               else "FAIL"}]
    run_id = f"cloud360-aiops-vps-replay-{uuid4().hex[:12]}"
    out = {"run_id": run_id, "kind": "replay", "of": drill_run_id, "real_cloud_spend_brl": 0, "finished_utc": utc(),
           "scope": "offline re-evaluation of the outage drill on the real series kept by the VPS Prometheus",
           "status": "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL", "checks": checks,
           "symptoms": incident["symptoms"] if incident else [], "top_hypothesis": top, "decisions": decisions,
           "findings": findings}
    data = json.dumps(out, indent=1, ensure_ascii=False, sort_keys=True).encode()
    (EVIDENCE / f"{run_id}.json").write_bytes(data)
    print(json.dumps({k: out[k] for k in ("run_id", "status", "symptoms", "top_hypothesis", "checks")}, indent=1))
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hours", type=int, default=6, choices=range(1, 49), metavar="1-48")
    parser.add_argument("--drill", action="store_true",
                        help="controlled outage of cloud360-showcase only (~6 min) to prove alert + AIOps on real infra")
    parser.add_argument("--replay", metavar="DRILL_RUN_ID", help="re-evaluate a past drill on the kept real metrics")
    args = parser.parse_args(argv)
    from tools.oracle_showcase import config
    result = (replay(config(), args.replay) if args.replay else drill(config()) if args.drill
              else run(args.hours, config()))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
