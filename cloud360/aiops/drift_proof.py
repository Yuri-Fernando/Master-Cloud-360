"""PR-34 · ADWIN against Page-Hinkley on synthetic drift, plus the 40-scenario incident evaluation.

  py -3.10 -B -m cloud360.aiops.drift_proof

The incident scenarios of ``evaluation`` are short latency bumps. Drift is different: a level
that moves and stays, a slow ramp, or a change in noise only. This proof builds those series
with fixed seeds, runs both online change detectors and records:

  detection rate and delay for persistent level shifts and ramps (upward changes);
  false alarms per 1,000 points on stationary series, flat and seasonal;
  that a variance-only change (same mean) does not raise an upward alarm;
  that ADWIN uses no future value (prefix property);
  the same incident evaluation as PR-15, now with ADWIN in it.

The thresholds of the checks are fixed below, before the run. Synthetic data only.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from math import pi, sin
from pathlib import Path
import random
import subprocess
from statistics import mean
from uuid import uuid4

from cloud360.aiops import detectors, evaluation

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr34"
LENGTH, CHANGE_AT, SEEDS = 600, 300, range(1, 41)
KINDS = ("flat", "seasonal", "shift", "seasonal_shift", "ramp", "variance")
DETECTION_FLOOR = 0.9          # ADWIN must catch at least 90 % of upward shifts and ramps
FALSE_ALARMS_CEILING = 0.5     # per 1,000 stationary points
VARIANCE_ALARM_CEILING = 0.1   # share of variance-only series with an upward alarm after the change


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def series(kind, seed):
    """One synthetic series; the seed and the kind fix it (no process-dependent hashing)."""
    rng = random.Random(seed * 1000 + KINDS.index(kind))
    base, noise, jump = rng.uniform(0.05, 0.4), rng.uniform(0.04, 0.1), rng.uniform(0.6, 1.0)
    values = []
    for t in range(LENGTH):
        seasonal = 1 + (0.2 * sin(2 * pi * t / 144) if kind in ("seasonal", "seasonal_shift") else 0)
        sigma = noise * (3 if kind == "variance" and t >= CHANGE_AT else 1)
        values.append(base * seasonal * rng.lognormvariate(0, sigma))
    if kind in ("shift", "seasonal_shift"):  # the level moves up by 60-100 % of the base and stays
        values = values[:CHANGE_AT] + [v + base * jump for v in values[CHANGE_AT:]]
    if kind == "ramp":
        values = [v + (base * 0.8 * min(1.0, (t - CHANGE_AT) / 120) if t >= CHANGE_AT else 0)
                  for t, v in enumerate(values)]
    return values


def run_detector(name, values):
    if name == "adwin":
        return detectors.adwin(values)
    return detectors.page_hinkley(values, threshold=max(0.5, 3 * (sorted(values)[len(values) // 2] or 1.0)))


def change_scores(name, kinds):
    detected, delays, early = 0, [], 0
    total = 0
    for kind in kinds:
        for seed in SEEDS:
            flags = run_detector(name, series(kind, seed))
            total += 1
            early += any(flags[:CHANGE_AT])
            first = next((t for t in range(CHANGE_AT, LENGTH) if flags[t]), None)
            if first is not None:
                detected += 1
                delays.append(first - CHANGE_AT)
    return {"series": total, "detection_rate": round(detected / total, 4),
            "mean_delay_points": round(mean(delays), 1) if delays else None,
            "max_delay_points": max(delays) if delays else None,
            "series_with_alarm_before_change": early}


def false_alarms(name, kinds):
    alarms = points = 0
    for kind in kinds:
        for seed in SEEDS:
            flags = run_detector(name, series(kind, seed))
            alarms += sum(flags)
            points += len(flags)
    return {"points": points, "alarms": alarms, "per_1000_points": round(1000 * alarms / points, 3)}


def variance_only(name):
    hits = sum(any(run_detector(name, series("variance", seed))[CHANGE_AT:]) for seed in SEEDS)
    return {"series": len(SEEDS), "upward_alarm_share": round(hits / len(SEEDS), 4)}


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr34-drift-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, ok, **detail):
        status = "PASS" if ok else "FAIL"
        self.checks.append({**detail, "name": name, "status": status})
        print(f"[{status}] {name} {json.dumps(detail, ensure_ascii=False)[:240]}", flush=True)

    def execute(self):
        started = utc()
        sample = series("shift", 7)
        self.check("adwin_uses_no_future_value",
                   all(detectors.adwin(sample[:cut]) == detectors.adwin(sample)[:cut] for cut in (150, 305, 420)))
        report = {}
        for name in ("adwin", "page_hinkley"):
            report[name] = {"level_shift_and_ramp": change_scores(name, ("shift", "seasonal_shift", "ramp")),
                            "stationary": false_alarms(name, ("flat", "seasonal")),
                            "variance_only": variance_only(name)}
        self.facts["drift"] = report
        adwin = report["adwin"]
        self.check("adwin_detects_upward_drift", adwin["level_shift_and_ramp"]["detection_rate"] >= DETECTION_FLOOR,
                   floor=DETECTION_FLOOR, **adwin["level_shift_and_ramp"])
        self.check("adwin_false_alarms_on_stationary_series",
                   adwin["stationary"]["per_1000_points"] <= FALSE_ALARMS_CEILING, ceiling=FALSE_ALARMS_CEILING,
                   **adwin["stationary"])
        self.check("adwin_ignores_variance_only_change",
                   adwin["variance_only"]["upward_alarm_share"] <= VARIANCE_ALARM_CEILING,
                   ceiling=VARIANCE_ALARM_CEILING, **adwin["variance_only"])
        incidents = evaluation.evaluate(SEEDS)
        detection = incidents["detection"]
        self.facts["incident_evaluation"] = {
            "scenarios": incidents["scenarios"], "best_detector": incidents["best_detector"],
            "detection": {name: detection[name] for name in sorted(detection)}}
        self.check("incident_evaluation_includes_adwin", "adwin" in detection,
                   adwin=detection.get("adwin"), page_hinkley=detection.get("page_hinkley"))
        ph = report["page_hinkley"]
        self.facts["comparison"] = {
            "detection_rate": {"adwin": adwin["level_shift_and_ramp"]["detection_rate"],
                               "page_hinkley": ph["level_shift_and_ramp"]["detection_rate"]},
            "mean_delay_points": {"adwin": adwin["level_shift_and_ramp"]["mean_delay_points"],
                                  "page_hinkley": ph["level_shift_and_ramp"]["mean_delay_points"]},
            "false_alarms_per_1000": {"adwin": adwin["stationary"]["per_1000_points"],
                                      "page_hinkley": ph["stationary"]["per_1000_points"]},
            "incident_mttd_s": {"adwin": (detection.get("adwin") or {}).get("mttd_s"),
                                "page_hinkley": detection["page_hinkley"]["mttd_s"]}}
        return self.finish(started)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(r["status"] == "PASS" for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "synthetic series with fixed seeds; ADWIN and Page-Hinkley from cloud360.aiops.detectors; "
                           "no production data",
                  "thresholds": {"detection_floor": DETECTION_FLOOR, "false_alarms_per_1000": FALSE_ALARMS_CEILING,
                                 "variance_alarm_share": VARIANCE_ALARM_CEILING},
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(), "comparison": self.facts.get("comparison"),
                          "passed": sum(r["status"] == "PASS" for r in self.checks), "total": len(self.checks)},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
