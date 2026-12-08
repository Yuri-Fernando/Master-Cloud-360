"""PR-22 · load-balancer lab: HAProxy in front of three credit-workload replicas.

Measures distribution, single replica versus three behind the balancer, failover when a replica
dies, rejoin, drain through the runtime API and the HAProxy Prometheus exporter. Everything binds
127.0.0.1; HAProxy and k6 run in the cloud360-lab Compose project and are removed at the end.

py -3.10 -B -m cloud360.lb_proof [--duration 20] [--vus 30]
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import http.client
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from uuid import uuid4

from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr22"
REPLICAS = {"r1": 8791, "r2": 8792, "r3": 8793}
VHOST = "host.docker.internal:8790"
LB_PORT, STATS_PORT, RUNTIME_PORT, TENANT_PORT = 18090, 18404, 19999, 18091
PORTS = (*REPLICAS.values(), LB_PORT, TENANT_PORT, STATS_PORT, RUNTIME_PORT)
IMAGE = "haproxy:3.0.32-alpine"
BODY = json.dumps({"records": [{"debt_ratio": 0.4, "delinquencies": 1, "utilization": 0.3,
                                "income_k": 80, "tenure_years": 4}]}).encode()
PREDICT_OK = re.compile(r'^cloud360_http_requests_total\{(?=[^}]*route="/v1/predict")(?=[^}]*code="200")[^}]*\} '
                        r'([0-9.e+]+)$', re.M)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def request(port, method, path, body=None, host=None, timeout=5, tenant="tenant-small"):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(method, path, body=body, headers={
            "Host": host or f"127.0.0.1:{port}", "Content-Type": "application/json", **({"X-Tenant-Id": tenant} if tenant else {})})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def runtime(command):
    """One HAProxy runtime API command over the loopback-published admin socket."""
    with socket.create_connection(("127.0.0.1", RUNTIME_PORT), timeout=5) as stream:
        stream.sendall(command.encode() + b"\n")
        chunks = []
        while chunk := stream.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks).decode()


def server_states():
    lines = runtime("show stat").lstrip("# ").splitlines()
    if not lines:  # the runtime API can answer empty right after HAProxy starts; wait_state retries
        return {}
    header = lines[0].split(",")
    rows = [dict(zip(header, line.split(","))) for line in lines[1:] if line]
    return {row["svname"]: row["status"] for row in rows if row["pxname"] == "workload" and row["svname"] in REPLICAS}


class Proof:
    evidence = EVIDENCE
    prefix = "cloud360-pr22-lb"
    scope = ("loopback; HAProxy 3.0.32 container in front of three single-process workload replicas "
             "on this machine; k6 in a container; synthetic requests")

    def __init__(self, duration, vus):
        self.run_id = f"{self.prefix}-{uuid4().hex[:12]}"
        self.duration, self.vus = duration, vus
        self.checks, self.facts, self.processes = [], {}, {}

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return status == "PASS"

    # replicas ----------------------------------------------------------------------------
    def start(self, name, attempts=3):
        """Start one replica; a process that exits early (for example, port still held) is retried."""
        port = REPLICAS[name]
        for _ in range(attempts):
            process = self.processes[name] = subprocess.Popen(
                [sys.executable, "-B", "-m", "cloud360.workload", "--port", str(port), "--max-inflight", "16",
                 "--allow-host", VHOST, "--allow-host", f"host.docker.internal:{port}"],
                cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = monotonic() + 30
            while monotonic() < deadline and process.poll() is None:
                try:
                    if request(port, "GET", "/healthz", timeout=1)[0] == 200:
                        return
                except OSError:
                    pass
                sleep(0.2)
            self.stop(name)
            sleep(1)
        raise RuntimeError(f"replica {name} did not become healthy")

    def stop(self, name):
        process = self.processes.pop(name, None)
        if process and process.poll() is None:
            process.kill()
            process.wait(10)

    def served(self):
        counts = {}
        for name, port in REPLICAS.items():
            try:
                text = request(port, "GET", "/metrics", timeout=2)[1].decode()
                counts[name] = sum(float(value) for value in PREDICT_OK.findall(text))
            except OSError:
                counts[name] = None
        return counts

    def burst(self, count, port=LB_PORT, tenant="tenant-small"):
        before = self.served()
        codes = {}
        for _ in range(count):
            status = request(port, "POST", "/v1/predict", BODY, tenant=tenant)[0]
            codes[status] = codes.get(status, 0) + 1
        after = self.served()
        return codes, {name: (after[name] or 0) - (before[name] or 0) for name in REPLICAS}

    def wait_state(self, name, wanted, timeout=20):
        started = monotonic()
        while monotonic() - started < timeout:
            if server_states().get(name, "").startswith(wanted):
                return round(monotonic() - started, 2)
            sleep(0.2)
        return None

    # k6 ------------------------------------------------------------------------------------
    def k6(self, target, host, vus, duration, tenant=None, rate=None):
        completed = subprocess.run(
            ["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT, "--profile", "loadtest",
             "--profile", "loadbalancer", "run", "--rm", "--no-deps", "-e", f"TARGET={target}",
             "-e", f"HOST_HEADER={host}", "-e", f"VUS={vus}", "-e", f"DURATION={duration}s",
             *(["-e", f"TENANT={tenant}"] if tenant else []), *(["-e", f"RATE={rate}"] if rate else []), "k6",
             "run", "--quiet", "/scripts/lb.js"],
            cwd=ROOT, env=lab.environment(), capture_output=True, text=True, timeout=duration + 180)
        line = next((row for row in (completed.stdout + completed.stderr).splitlines()
                     if row.startswith("K6_SUMMARY ")), None)
        if line is None:
            raise RuntimeError(f"k6 produced no summary (exit {completed.returncode}): {completed.stderr[-300:]}")
        summary = json.loads(line.removeprefix("K6_SUMMARY "))
        return {key: round(value, 4) if isinstance(value, float) else value for key, value in summary.items()}

    # flow ----------------------------------------------------------------------------------
    def execute(self):
        started, lb_up = utc(), False
        try:
            lab.require_local_docker()
            busy = [port for port in PORTS if not lab.port_free(port)]
            if not self.check("preflight_ports_free", not busy, busy=busy):
                return self.finish(started)
            for name in REPLICAS:
                self.start(name)
            self.check("replicas_healthy", True, replicas=REPLICAS)
            lab.up(["loadbalancer"])
            lb_up = True
            self.facts["image"] = lab.docker("image", "inspect", "--format", "{{index .RepoDigests 0}}", IMAGE,
                                             timeout=60).strip()
            waits = {name: self.wait_state(name, "UP") for name in REPLICAS}
            self.check("haproxy_health_checks_up", all(value is not None for value in waits.values()), waits=waits)
            self.check("front_end_refuses_foreign_host",
                       request(LB_PORT, "GET", "/healthz", host="evil.example:80")[0] == 403)
            self.scenarios()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            for name in list(self.processes):
                self.stop(name)
            left = []
            for attempt in range(3):  # Docker Desktop can fail a listing while a k6 container is removed
                try:
                    remaining = lab.down(["loadbalancer"]) if lb_up else []
                    left = [row["name"] for row in remaining if row["service"] in ("haproxy", "k6")]
                    break
                except RuntimeError as error:
                    left = [f"teardown error: {str(error)[-200:]}"]
                    sleep(3)
            ports = [port for port in PORTS if not lab.port_free(port)]
            self.check("teardown_verified", not left and not ports, containers=left, ports=ports)
        return self.finish(started)

    def scenarios(self):
        self.distribution()
        self.compare()
        self.failover()
        self.drain()
        metrics = request(STATS_PORT, "GET", "/metrics")[1].decode()
        names = sorted({line.split("{")[0] for line in metrics.splitlines()
                        if line.startswith(("haproxy_backend_http_responses_total", "haproxy_server_status",
                                            "haproxy_backend_active_servers"))})
        self.check("prometheus_exporter_exposes_backend", len(names) == 3, metrics=names)

    def distribution(self):
        codes, shares = self.burst(600)
        total = sum(shares.values())
        fractions = {name: round(value / total, 3) if total else 0 for name, value in shares.items()}
        self.facts["distribution"] = {"codes": codes, "per_replica": shares}
        self.check("round_robin_spreads_evenly", codes == {200: 600} and total == 600 and
                   all(0.30 <= value <= 0.37 for value in fractions.values()), fractions=fractions, codes=codes)

    def compare(self):
        single = self.k6("http://host.docker.internal:8791", "host.docker.internal:8791", self.vus, self.duration)
        balanced = self.k6("http://haproxy:8090", "haproxy:8090", self.vus, self.duration)
        self.facts["comparison"] = {"vus": self.vus, "duration_s": self.duration, "single_replica": single,
                                    "three_replicas_haproxy": balanced,
                                    "goodput_ratio": round(balanced["ok"] / max(single["ok"], 1), 3)}
        self.check("single_replica_sheds_under_load", single["shed_503"] > 0,
                   shed_503=single["shed_503"], failed_rate=single["failed_rate"], rps=single["rps"])
        self.check("balancer_serves_same_load_without_shedding",
                   balanced["failed_rate"] < 0.01 and balanced["failed_rate"] < single["failed_rate"],
                   failed_rate=balanced["failed_rate"], rps=balanced["rps"], p95_ms=balanced["p95_ms"])

    def failover(self):
        result, samples, sampling = {}, [], {"on": True}

        def sample():  # real per-replica state from the HAProxy runtime API, every 0.5 s, for AIOps
            while sampling["on"]:
                try:
                    states = server_states()
                except OSError:
                    states = {}
                if states:
                    samples.append((monotonic(), {name: 0.0 if states.get(name, "").startswith("UP") else 1.0
                                                  for name in REPLICAS}))
                sleep(0.5)

        sampler = Thread(target=sample, daemon=True)
        sampler.start()
        load = Thread(target=lambda: result.update(self.k6("http://haproxy:8090", "haproxy:8090", 12, 45)))
        load.start()
        sleep(18)  # k6 container start-up plus a steady phase
        self.stop("r2")
        down = self.wait_state("r2", "DOWN")
        self.check("dead_replica_marked_down", down is not None, seconds=down)
        sleep(6)
        self.start("r2")
        rejoin = self.wait_state("r2", "UP")
        self.check("restarted_replica_rejoins", rejoin is not None, seconds=rejoin)
        load.join(240)
        sampling["on"] = False
        sampler.join(5)
        self.aiops_on_failover(samples)
        during = self.served()["r2"]
        codes, shares = self.burst(90)
        self.facts["failover"] = {"k6": result, "down_detection_s": down, "rejoin_s": rejoin,
                                  "r2_requests_during_load_after_restart": during, "burst_after_rejoin": shares}
        self.check("failover_keeps_errors_low", bool(result) and result["failed_rate"] < 0.01,
                   failed_rate=result.get("failed_rate"), requests=result.get("requests"))
        self.check("traffic_returns_to_rejoined_replica", codes == {200: 90} and shares["r2"] >= 25,
                   burst_after_rejoin=shares, r2_during_load=during)

    def aiops_on_failover(self, samples):
        """Run the AIOps detectors and RCA on the real replica states HAProxy reported during the failover."""
        from cloud360.aiops import detectors, rca
        from cloud360.aiops.remediation import Remediator

        series = {name: [row[name] for _, row in samples] for name in REPLICAS}
        times = [t for t, _ in samples]
        flagged, onsets = {}, {}
        for name, values in series.items():
            flags = detectors.static_threshold(values, 0.5)
            flagged[name] = sum(flags)
            first = next((i for i, flag in enumerate(flags) if flag), None)
            if first is not None:
                onsets[name] = times[first]
        graph = {"haproxy": list(REPLICAS), **{name: [] for name in REPLICAS}}
        diagnosis = rca.rank(graph, onsets)
        top = diagnosis["hypotheses"][0]["service"] if diagnosis["hypotheses"] else None
        incident = {"id": "lb-failover", "confidence": diagnosis["hypotheses"][0]["confidence"] if top else 0.0}
        decision = Remediator("recommend_only").apply({"action": "restart_replica", "target": top or "none",
                                                       "params": {}}, incident)
        self.facts["aiops_failover"] = {"samples": len(samples), "flagged_points": flagged, "top_hypothesis": top,
                                        "hypotheses": [{k: h[k] for k in ("service", "score", "confidence")}
                                                       for h in diagnosis["hypotheses"]],
                                        "remediation": {k: decision.get(k) for k in ("action", "target", "outcome",
                                                                                      "reason")}}
        self.check("aiops_flags_only_the_dead_replica", flagged.get("r2", 0) > 0 and
                   flagged.get("r1", 0) == 0 and flagged.get("r3", 0) == 0, flagged=flagged, samples=len(samples))
        self.check("aiops_rca_points_to_dead_replica", top == "r2", top=top)
        self.check("aiops_does_not_act_without_approval", decision.get("outcome") != "executed",
                   outcome=decision.get("outcome"))

    def drain(self):
        reply = runtime("set server workload/r3 state drain")
        _, drained = self.burst(300)
        runtime("set server workload/r3 state ready")
        _, ready = self.burst(300)
        self.facts["drain"] = {"while_draining": drained, "after_ready": ready}
        self.check("drained_replica_gets_no_new_requests", reply.strip() == "" and drained["r3"] == 0 and
                   drained["r1"] + drained["r2"] == 300, while_draining=drained)
        self.check("ready_replica_gets_traffic_again", ready["r3"] > 0, after_ready=ready)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] == "PASS" for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": self.scope,
                  "checks": self.checks, "facts": self.facts}
        self.evidence.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True, default=str).encode()
        path = self.evidence / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=int, default=20)
    parser.add_argument("--vus", type=int, default=30)
    args = parser.parse_args()
    if not 5 <= args.duration <= 120 or not 1 <= args.vus <= 200:
        parser.error("duration 5-120 s, vus 1-200")
    return 0 if Proof(args.duration, args.vus).execute()["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
