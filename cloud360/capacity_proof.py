"""Capacity proof: breakpoint curve with the stdlib load generator and the k6 profile, on loopback.

  py -3.10 -B -m cloud360.capacity_proof [--scale 0.5] [--skip-k6]

Measures load vs latency/error per step, the empirical saturation knee, capacity per
replica and Little's Law agreement. Results describe this machine and this synthetic
workload only (one process, bounded to 16 in-flight requests); they are not a
production capacity claim.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from http.client import HTTPConnection
import subprocess
import sys
from time import sleep
from uuid import uuid4

from cloud360 import loadgen
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr15"
PORT = 8780


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def k6_summary(output):
    """Parse the k6 end-of-test summary lines we rely on."""
    result = {}
    for name in ("http_req_duration", "http_req_failed", "http_reqs", "iterations"):
        match = re.search(rf"{name}\.*:\s*(.+)", output)
        if match:
            result[name] = re.sub(r"\s+", " ", match.group(1)).strip()[:200]
    return result


def run(scale, skip_k6, max_inflight=16):
    run_id = f"cloud360-pr15-cap-{uuid4().hex[:12]}"
    started = utc()
    # The workload runs in its own process so client threads do not share its GIL.
    server = subprocess.Popen([sys.executable, "-B", "-m", "cloud360.workload", "--port", str(PORT),
                               "--max-inflight", str(max_inflight), "--allow-host", f"host.docker.internal:{PORT}"],
                              cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    checks, facts = [], {}
    try:
        for _ in range(50):
            try:
                probe = HTTPConnection("127.0.0.1", PORT, timeout=1)
                probe.request("GET", "/healthz")
                if probe.getresponse().status == 200:
                    break
            except OSError:
                sleep(0.2)
        else:
            raise RuntimeError("workload process did not become healthy")
        steps = [(vus, max(1, round(seconds * scale))) for vus, seconds in loadgen.PROFILES["breakpoint"]]
        result = loadgen.Run("127.0.0.1", PORT, steps, stop_error_rate=0.5, stop_p95_s=3.0).execute()
        knee = result["saturation"]
        healthy = knee["last_healthy"] or {}
        facts["breakpoint"] = {"steps_plan": steps, "overall": result["overall"], "steps": result["steps"],
                               "little_law": result["little_law"], "saturation": knee,
                               "stopped_early": result["stopped_early"], "stop_reason": result["stop_reason"]}
        facts["capacity_per_replica"] = {"max_sustainable_rps": healthy.get("rps"), "at_vus": healthy.get("vus"),
                                         "p95_ms_at_capacity": healthy.get("p95_ms"),
                                         "replica_definition": f"one Python process, max {max_inflight} in-flight"}
        checks.append({"name": "breakpoint_curve_measured", "status": "PASS" if len(result["steps"]) >= 3 else "FAIL",
                       "steps": len(result["steps"])})
        little = result["little_law"]
        checks.append({"name": "littles_law_consistent",
                       "status": "PASS" if little["steps_consistent"] >= 3 else "FAIL",
                       "steps_consistent": little["steps_consistent"], "steps_total": little["steps_total"],
                       "max_relative_gap": little["max_relative_gap"]})
        checks.append({"name": "saturation_knee_identified", "status": "PASS" if knee and knee["last_healthy"] else
                       "FAIL", "knee": knee})
        if not skip_k6:
            lab.require_local_docker()
            lab.stage()
            completed = subprocess.run(
                ["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT, "--profile", "loadtest",
                 "run", "--rm", "k6"], cwd=ROOT, env=lab.environment(), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=300)
            summary = k6_summary(completed.stdout + completed.stderr)
            summary["thresholds_crossed"] = completed.returncode == 99  # k6 exit code for failed thresholds
            facts["k6"] = {"exit_code": completed.returncode, **summary}
            checks.append({"name": "k6_profile_executed", "status": "PASS" if summary.get("http_reqs") else "FAIL",
                           "exit_code": completed.returncode})
            checks.append({"name": "k6_slo_thresholds_met",
                           "status": "PASS" if completed.returncode == 0 and not summary["thresholds_crossed"]
                           else "FAIL"})
            leftovers = lab.status()
            checks.append({"name": "k6_container_removed", "status": "PASS" if not leftovers else "FAIL",
                           "remaining": [row["name"] for row in leftovers]})
    finally:
        server.terminate()
        server.wait(timeout=20)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    status = "PASS" if all(row["status"] == "PASS" for row in checks) else "FAIL"
    record = {"run_id": run_id, "status": status, "max_inflight": max_inflight, "started_utc": started, "finished_utc": utc(),
              "source_commit": commit, "scope": "loopback; single-process synthetic workload; this machine only",
              "real_cloud_spend_brl": 0, "checks": checks, "facts": facts}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    data = json.dumps(record, indent=2, sort_keys=True).encode()
    path = EVIDENCE / f"{run_id}.json"
    path.write_bytes(data)
    print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                      "sha256": sha256(data).hexdigest(), "checks": checks,
                      "capacity": facts["capacity_per_replica"], "k6": facts.get("k6")}, indent=2))
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scale", type=float, default=0.5)
    parser.add_argument("--skip-k6", action="store_true")
    parser.add_argument("--max-inflight", type=int, default=16, help="workload bulkhead (compare 16 vs 32)")
    args = parser.parse_args()
    if not 0.1 <= args.scale <= 2 or not 1 <= args.max_inflight <= 256:
        parser.error("scale must be within 0.1..2 and max-inflight within 1..256")
    raise SystemExit(0 if run(args.scale, args.skip_k6, args.max_inflight)["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
