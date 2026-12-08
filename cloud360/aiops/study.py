"""AIOps consolidation study (REAUDITORIA section 5), reproducible and offline.

Parts:
  A. EFFECT_FLOOR: the watch rule used on the real VPS (``vps_watch.alarm_at``) against fixed, per-metric,
     adaptive, robust, change-detection and ML detectors on 13 kinds of saturation signal and 5 kinds of
     resource (CPU, memory, disk, connections, queue depth).
  B. Incident catalogue: 22 synthetic multi-service incidents (and quiet cases) through the same rule,
     incident declaration by persistence, RCA hypotheses (``rca.rank``) and governed remediation
     (``remediation.Remediator``) with a stub executor; a static-threshold, first-onset baseline beside it.
  C. Forecasting: rolling-origin evaluation with a calibration segment before a test segment (no leakage),
     MAE/RMSE/MASE, empirical interval coverage, time-to-threshold lead and replica sizing.
  D. RCA calibration: top-1 hit rate by confidence and by the "hypotheses are close" flag.
  E. Evidence: the two Oracle outage drills and the local remediation, rollback and failover proofs, read
     from the evidence index and accepted only when the artifact SHA-256 matches.

Everything in A to D is SYNTHETIC: results describe these generators, not production. Nothing here opens a
socket, starts a container or reaches the VPS; E only reads files that earlier runs wrote.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from math import exp, pi, sin
from pathlib import Path
import random
import re
from statistics import median
import subprocess
from time import perf_counter
from uuid import uuid4

from cloud360.aiops import detectors, forecast, rca, vps_watch
from cloud360.aiops.remediation import Remediator, verify_chain

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "docs/evidence/cloud360/index.json"
EVIDENCE = ROOT / "_private/cloud360/evidence/aiops_study"
RULES = ROOT / "deploy/oracle/observability/cloud360-rules.yml"
TAIL = 5

# --------------------------------------------------------------------------- A. EFFECT_FLOOR

RESOURCES = {"cpu": 0.85, "memory": 0.90, "disk": 0.85, "connections": 100.0, "queue_depth": 1000.0}
INTEGER = {"connections", "queue_depth"}
LENGTH_A = 360           # one point per minute: six hours
WARMUP_A = 10
HORIZON = 240            # ground truth "actionable": the injected deviation crosses the limit within 4 h
WARN = 0.8               # the per-metric warning threshold compared as a baseline (not part of any label)
FLOORS = (0.0, 0.3, 0.4, 0.5, 0.6, 0.7)
FLOOR_KINDS = {
    "constant_low": "plano em ~20-32 % com oscilação mínima (o caso real do disco em 26 %)",
    "low_variance": "estável em 35-60 % com variância muito baixa",
    "noisy": "ruidoso em 25-45 % sem incidente",
    "seasonal": "sazonal (ciclo de 2 h) sem incidente",
    "gradual_trend": "tendência gradual que cruza o limite em 1,8-3,8 h",
    "spike_high": "pico abrupto acima do limite por 15 min",
    "spike_low": "pico abrupto em baixa utilização (4-8 % para ~20 %)",
    "regime_low": "mudança de regime em baixa utilização (+6-10 pontos)",
    "regime_high": "mudança de regime para 82-90 % do limite, sem cruzá-lo (notável, não acionável)",
    "progressive_saturation": "saturação progressiva até o limite em 1,7-2,5 h",
    "leak_low_slow": "vazamento lento em baixa utilização que não cruza o limite no horizonte",
    "leak_low_fast": "vazamento a partir de 4-8 % que cruza o limite em 2,7-3,0 h",
    "failure_no_saturation": "falha sem saturação: o recurso cai para ~2 %",
    "seasonal_growth": "sazonal com crescimento até os picos cruzarem o limite",
}
EFFECTS = (0.05, 0.10)  # effect-size floors: rise over the recent median, as a fraction of the limit
DEPLOYED = "watch_floor_0.5_effect_0.05"   # vps_watch.alarm_at defaults: EFFECT_FLOOR and MIN_EFFECT
PREVIOUS = "watch_floor_0.5"               # the rule before this study (level floor only)
SIMPLICITY = ["static", "static_warn_80", *[f"watch_floor_{f}" for f in FLOORS],
              *[f"watch_effect_{e}" for e in EFFECTS], "watch_floor_0.5_effect_0.05", "ewma", "mad", "zscore",
              "dynamic_threshold", "ewma_and_mad", "page_hinkley", "adwin", "forecast_breach_4h",
              "watch_floor_0.5_or_forecast", "watch_effect_0.05_or_forecast", "isolation_forest"]


def floor_case(kind, resource, seed):
    """One saturation signal: values in the resource's units, and the injected windows with their labels."""
    rng = random.Random(f"floor/{kind}/{resource}/{seed}")
    limit = RESOURCES[resource]
    onset = rng.randint(150, 220)
    u, windows = [], []

    def ramp_to_one(base, start, cross_after):
        slope = (1.0 - base) / cross_after
        return [base + slope * max(0, t - start) for t in range(LENGTH_A)]

    def cross_after(low, high):
        """Steps until the crossing, capped so that it happens inside the series (the label must be observable)."""
        cap = LENGTH_A - 10 - onset
        return rng.randint(min(low, cap), min(high, cap))

    if kind == "constant_low":
        base = rng.uniform(0.20, 0.32)
        u = [round(base + 0.0008 * rng.random(), 4) for _ in range(LENGTH_A)]
    elif kind == "low_variance":
        base = rng.uniform(0.35, 0.60)
        u = [base + rng.gauss(0, 0.003) for _ in range(LENGTH_A)]
    elif kind == "noisy":
        base = rng.uniform(0.25, 0.45)
        u = [base + rng.gauss(0, 0.06) for _ in range(LENGTH_A)]
    elif kind == "seasonal":
        base, phase = rng.uniform(0.30, 0.45), rng.uniform(0, 2 * pi)
        u = [base + 0.2 * sin(2 * pi * t / 120 + phase) + rng.gauss(0, 0.02) for t in range(LENGTH_A)]
    elif kind == "gradual_trend":
        trend = ramp_to_one(rng.uniform(0.35, 0.45), onset, cross_after(110, 230))
        u = [value + rng.gauss(0, 0.015) for value in trend]
        windows.append((onset, LENGTH_A, True))
    elif kind == "spike_high":
        base = rng.uniform(0.25, 0.40)
        peak = rng.uniform(1.0, 1.08)
        u = [peak if onset <= t < onset + 15 else base + rng.gauss(0, 0.03) for t in range(LENGTH_A)]
        windows.append((onset, onset + 15, True))
    elif kind == "spike_low":
        base = rng.uniform(0.04, 0.08)
        jump = rng.uniform(0.12, 0.18)
        u = [base + (jump if onset <= t < onset + 15 else 0) + rng.gauss(0, 0.005) for t in range(LENGTH_A)]
        windows.append((onset, onset + 15, False))
    elif kind == "regime_low":
        base, step = rng.uniform(0.20, 0.30), rng.uniform(0.06, 0.10)
        u = [base + (step if t >= onset else 0) + rng.gauss(0, 0.004) for t in range(LENGTH_A)]
        windows.append((onset, onset + 30, False))
    elif kind == "regime_high":
        base, high = rng.uniform(0.40, 0.50), rng.uniform(0.82, 0.90)
        u = [(high if t >= onset else base) + rng.gauss(0, 0.01) for t in range(LENGTH_A)]
        windows.append((onset, onset + 30, False))
    elif kind == "progressive_saturation":
        trend = ramp_to_one(rng.uniform(0.25, 0.35), onset, cross_after(100, 150))
        u = [min(1.05, value) + rng.gauss(0, 0.01) for value in trend]
        windows.append((onset, LENGTH_A, True))
    elif kind == "leak_low_slow":
        base, slope = rng.uniform(0.05, 0.10), rng.uniform(0.0003, 0.0005)
        u = [base + slope * max(0, t - onset) + rng.gauss(0, 0.002) for t in range(LENGTH_A)]
        windows.append((onset, LENGTH_A, False))
    elif kind == "leak_low_fast":
        onset = rng.randint(150, 170)
        trend = ramp_to_one(rng.uniform(0.04, 0.08), onset, cross_after(160, 200))
        u = [min(1.05, value) + rng.gauss(0, 0.004) for value in trend]
        windows.append((onset, LENGTH_A, True))
    elif kind == "failure_no_saturation":
        base = rng.uniform(0.30, 0.45)
        u = [(0.02 if t >= onset else base) + rng.gauss(0, 0.01 if t >= onset else 0.03) for t in range(LENGTH_A)]
        windows.append((onset, onset + 30, False))
    elif kind == "seasonal_growth":
        base, phase = rng.uniform(0.30, 0.40), rng.uniform(0, 2 * pi)
        steps = cross_after(110, 220)
        growth = (1.0 - base - 0.1) / steps  # the trend reaches 0.9 at ``steps``: the seasonal peaks cross before
        u = [base + 0.2 * sin(2 * pi * t / 120 + phase) + growth * max(0, t - onset) + rng.gauss(0, 0.02)
             for t in range(LENGTH_A)]
        windows.append((onset, LENGTH_A, True))
    else:
        raise ValueError(f"unknown scenario kind: {kind}")
    values = [max(0.0, value) * limit for value in u]
    if resource in INTEGER:
        values = [float(round(value)) for value in values]
    # The label is checked on the generated series itself: a window meant to be actionable whose seasonal peaks do
    # not reach the limit inside the horizon (possible in seasonal_growth) is relabelled, never the other way round.
    windows = [(s, e, a and max(values[s:s + HORIZON]) >= limit) for s, e, a in windows]
    return {"kind": kind, "resource": resource, "seed": seed, "limit": limit, "values": values,
            "windows": [{"start": s, "end": e, "actionable": a} for s, e, a in windows]}


def tail_any(flags, warmup=WARMUP_A):
    return [t >= warmup and any(flags[max(0, t - TAIL + 1):t + 1]) for t in range(len(flags))]


def forecast_breach(values, limit, warmup=30):
    """Predictive baseline: linear trend on the recent past says the limit is crossed within HORIZON steps."""
    flags = []
    for t in range(len(values)):
        if t < warmup:
            flags.append(False)
            continue
        if values[t] > limit:
            flags.append(True)
            continue
        flags.append(forecast.time_to_threshold(values[:t + 1], limit, horizon=HORIZON)["steps_point"] is not None)
    return flags


def policies(values, limit, with_ml=True):
    """Every compared policy as a per-point alarm list (alarm at t uses values[:t+1] only)."""
    base = vps_watch.signal_flags(values, limit)
    timing, out = {}, {}

    def timed(name, build):
        started = perf_counter()
        result = build()
        if result is not None:
            out[name] = result
            timing[name] = perf_counter() - started

    timed("static", lambda: tail_any(base["static"]))
    timed("static_warn_80", lambda: tail_any(detectors.static_threshold(values, WARN * limit)))

    def watch(floor, effect):
        return [t >= WARMUP_A and vps_watch.alarm_at(values, base, limit, t + 1, True, floor=floor,
                                                     min_effect=effect)[0] for t in range(len(values))]
    for floor in FLOORS:
        timed(f"watch_floor_{floor}", lambda floor=floor: watch(floor, None))
    for effect in EFFECTS:
        timed(f"watch_effect_{effect}", lambda effect=effect: watch(0.0, effect))
    timed("watch_floor_0.5_effect_0.05", lambda: watch(0.5, 0.05))
    timed("ewma", lambda: tail_any(base["ewma"]))
    timed("mad", lambda: tail_any(base["mad"]))
    timed("zscore", lambda: tail_any(detectors.zscore(values)))
    timed("dynamic_threshold", lambda: tail_any(detectors.dynamic_threshold(values)))
    timed("ewma_and_mad", lambda: [a and b for a, b in zip(tail_any(base["ewma"]), tail_any(base["mad"]))])
    timed("page_hinkley", lambda: tail_any(detectors.page_hinkley(
        values, threshold=max(0.5, 3 * (median(values) or 1.0)))))
    timed("adwin", lambda: tail_any(detectors.adwin(values, max_window=128)))
    timed("forecast_breach_4h", lambda: forecast_breach(values, limit))
    timed("watch_floor_0.5_or_forecast", lambda: [a or b for a, b in zip(out["watch_floor_0.5"], out["forecast_breach_4h"])])
    timed("watch_effect_0.05_or_forecast", lambda: [a or b for a, b in zip(out["watch_effect_0.05"],
                                                                            out["forecast_breach_4h"])])
    if with_ml:
        timed("isolation_forest", lambda: (lambda flags: tail_any(flags) if flags is not None else None)(
            detectors.isolation_forest(values)))
    return out, timing


def episodes(flags):
    return [t for t, flag in enumerate(flags) if flag and (t == 0 or not flags[t - 1])]


def score_case(flags, windows, label):
    positives = [w for w in windows if label == "anomaly" or w["actionable"]]
    starts = episodes(flags)
    inside = [t for t in starts if any(w["start"] <= t < w["end"] + TAIL for w in positives)]
    detected, delays = 0, []
    for window in positives:
        hits = [t for t in range(window["start"], min(len(flags), window["end"] + TAIL)) if flags[t]]
        if hits:
            detected += 1
            delays.append(hits[0] - window["start"])
    return {"positives": len(positives), "detected": detected, "delays": delays,
            "tp_episodes": len(inside), "fp_episodes": len(starts) - len(inside), "quiet": not positives,
            "points": len(flags)}


def summarise(rows):
    positives = sum(r["positives"] for r in rows)
    detected = sum(r["detected"] for r in rows)
    tp = sum(r["tp_episodes"] for r in rows)
    fp = sum(r["fp_episodes"] for r in rows)
    delays = [d for r in rows for d in r["delays"]]
    quiet = [r for r in rows if r["quiet"]]
    recall = detected / positives if positives else None
    precision = tp / (tp + fp) if tp + fp else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else 0.0
    return {"recall": _r(recall), "precision": _r(precision), "f1": _r(f1),
            "false_alarms_per_1000_points": _r(1000 * fp / sum(r["points"] for r in rows)),
            "quiet_series_with_false_alarm": _r(sum(r["fp_episodes"] > 0 for r in quiet) / len(quiet))
            if quiet else None,
            "mttd_steps_mean": _r(sum(delays) / len(delays)) if delays else None,
            "mttd_steps_median": median(delays) if delays else None,
            "events": positives, "detected": detected}


def _r(value, digits=4):
    return round(value, digits) if isinstance(value, float) else value


INTENDED_ACTIONABLE = {"gradual_trend", "spike_high", "progressive_saturation", "leak_low_fast", "seasonal_growth"}
KIND_VIEW = ("static", "static_warn_80", "watch_floor_0.0", "watch_floor_0.5", "watch_floor_0.5_effect_0.05",
             "watch_effect_0.05",
             "watch_floor_0.5_or_forecast", "forecast_breach_4h")


def floor_study(seeds=10, with_ml=True, offset=0):
    started = perf_counter()
    per_policy = {}
    per_kind = {}
    per_resource = {}
    relabelled = 0
    cost = {}
    points = 0
    for kind in FLOOR_KINDS:
        for resource in RESOURCES:
            for seed in range(offset, offset + seeds):
                case = floor_case(kind, resource, seed)
                relabelled += kind in INTENDED_ACTIONABLE and not all(w["actionable"] for w in case["windows"])
                alarms, timing = policies(case["values"], case["limit"], with_ml)
                points += len(case["values"])
                for name, flags in alarms.items():
                    cost[name] = cost.get(name, 0.0) + timing[name]
                    for label in ("anomaly", "actionable"):
                        row = score_case(flags, case["windows"], label)
                        per_policy.setdefault(name, {}).setdefault(label, []).append(row)
                        if label == "anomaly":
                            per_kind.setdefault(name, {}).setdefault(kind, []).append(row)
                        else:
                            per_resource.setdefault(name, {}).setdefault(resource, []).append(row)
    report = {name: {label: summarise(rows) for label, rows in labels.items()} for name, labels in per_policy.items()}
    for name in report:
        report[name]["cost_ms_per_1000_points"] = round(1000 * 1000 * cost[name] / points, 3)
        report[name]["family"] = ("watch_rule" if name.startswith("watch_floor_") else
                                  "traditional" if name.startswith("static") else
                                  "predictive" if name.startswith("forecast") else
                                  detectors.DETECTORS.get(name, "statistical"))
    by_kind = {}
    for name in KIND_VIEW:
        if name not in per_kind:
            continue
        by_kind[name] = {}
        for kind, rows in per_kind[name].items():
            summary = summarise(rows)
            by_kind[name][kind] = {"detected": f"{summary['detected']}/{summary['events']}",
                                   "mttd_steps_mean": summary["mttd_steps_mean"],
                                   "false_episodes": sum(r["fp_episodes"] for r in rows)}

    by_resource = {name: {resource: summarise(rows)["f1"] for resource, rows in per_resource[name].items()}
                   for name in KIND_VIEW if name in per_resource}

    def key(name):
        row = report[name]["actionable"]
        return (round(row["f1"] or 0.0, 2), -round(row["false_alarms_per_1000_points"], 2),
                -SIMPLICITY.index(name) if name in SIMPLICITY else -99)

    ranked = sorted(report, key=key, reverse=True)
    watch = report[DEPLOYED]["actionable"]
    best = report[ranked[0]]["actionable"]
    return {"scope": "SYNTHETIC saturation signals; 1 point/min; not production data",
            "kinds": FLOOR_KINDS, "resources": RESOURCES, "seeds": seeds, "seed_offset": offset,
            "series": len(FLOOR_KINDS) * len(RESOURCES) * seeds,
            "relabelled_not_crossing": relabelled,
            "labels": {"anomaly": "every injected deviation is an event",
                       "actionable": f"only deviations that cross the limit within {HORIZON} min; alarms on "
                                     "the other deviations are false pages"},
            "policies": report, "by_kind": by_kind, "f1_actionable_by_resource": by_resource,
            "ranking_actionable": ranked,
            "best_actionable": ranked[0], "deployed_rule": DEPLOYED, "previous_rule": PREVIOUS,
            "watch_rule_vs_best_f1_gap": round((best["f1"] or 0) - (watch["f1"] or 0), 4),
            "deployed_vs_previous_f1": round((watch["f1"] or 0) - (report[PREVIOUS]["actionable"]["f1"] or 0), 4),
            "elapsed_s": round(perf_counter() - started, 1)}


# --------------------------------------------------------------------------- B. incident catalogue

LENGTH_B = 240
WARMUP_B = 30
STEP_S = 60
API = ("api-1", "api-2", "api-3")
GRAPH = {"gateway": [*API], **{api: ["postgres", "redis", "queue", "model"] for api in API},
         "worker": ["queue", "postgres"], "queue": [], "postgres": [], "redis": [], "model": ["feature-store"],
         "feature-store": []}
GRAPH = {service: [*deps, "host"] for service, deps in GRAPH.items()}
GRAPH["host"] = []
LATENCY = {"gateway": 0.060, **{api: 0.045 for api in API}, "postgres": 0.006, "redis": 0.002, "model": 0.020,
           "worker": 0.030}
SIGNALS = {}
for _service, _base in LATENCY.items():
    SIGNALS[(_service, "latency")] = {"base": _base, "noise": 0.08 * _base, "limit": 3 * _base, "saturation": False}
    SIGNALS[(_service, "errors")] = {"base": 0.002, "noise": 0.001, "limit": 0.05, "saturation": False}
for _api in API:
    SIGNALS[(_api, "memory")] = {"base": 0.40, "noise": 0.01, "limit": 0.90, "saturation": True}
SIGNALS.update({
    ("host", "cpu"): {"base": 0.35, "noise": 0.04, "limit": 0.85, "saturation": True},
    ("host", "memory"): {"base": 0.55, "noise": 0.01, "limit": 0.90, "saturation": True},
    ("host", "disk"): {"base": 0.40, "noise": 0.002, "limit": 0.85, "saturation": True},
    ("postgres", "connections"): {"base": 30.0, "noise": 3.0, "limit": 100.0, "saturation": True, "integer": True},
    ("queue", "depth"): {"base": 50.0, "noise": 8.0, "limit": 1000.0, "saturation": True, "integer": True},
    ("worker", "cpu"): {"base": 0.30, "noise": 0.04, "limit": 0.85, "saturation": True},
    ("model", "quality_drop"): {"base": 0.005, "noise": 0.003, "limit": 0.05, "saturation": False},
    ("feature-store", "psi"): {"base": 0.03, "noise": 0.008, "limit": 0.20, "saturation": False},
})
UTILISATION = {"host": [("host", "cpu"), ("host", "memory"), ("host", "disk")], "worker": [("worker", "cpu")],
               "postgres": [("postgres", "connections")], **{api: [(api, "memory")] for api in API}}


def _e(service, signal, shape, magnitude, at=0, duration=None):
    return {"service": service, "signal": signal, "shape": shape, "magnitude": magnitude, "at": at,
            "duration": duration}


def _all(signal, shape, magnitude, at=0, duration=None):
    return [_e(api, signal, shape, magnitude, at, duration) for api in API]


INCIDENTS = {
    "cpu_saturation": {"roots": ["host"], "effects": [
        _e("host", "cpu", "set", 0.97), *_all("latency", "mult", 1.8, 2), _e("gateway", "latency", "mult", 1.6, 3)]},
    "memory_pressure": {"roots": ["host"], "effects": [
        _e("host", "memory", "set", 0.96), _e("api-1", "errors", "step", 0.08, 6)]},
    "memory_leak": {"roots": ["api-1"], "effects": [
        _e("api-1", "memory", "ramp", 0.55, 0, 90), _e("host", "memory", "ramp", 0.10, 0, 90),
        _e("api-1", "errors", "step", 0.2, 85)]},
    "disk_saturation": {"roots": ["host"], "effects": [
        _e("host", "disk", "ramp", 0.55, 0, 90), _e("postgres", "errors", "step", 0.1, 95),
        *_all("errors", "step", 0.05, 96)]},
    "latency_increase": {"roots": ["postgres"], "effects": [
        _e("postgres", "latency", "mult", 5.0), *_all("latency", "step", 0.03, 1), _e("gateway", "latency", "step", 0.03, 2)]},
    "http_errors_after_deploy": {"roots": list(API), "changes": [(api, -10 + i, "deployment") for i, api in enumerate(API)],
                                 "effects": [*_all("errors", "step", 0.15), _e("gateway", "errors", "step", 0.14, 1)]},
    "database_failure": {"roots": ["postgres"], "effects": [
        _e("postgres", "errors", "set", 1.0), *_all("errors", "step", 0.5, 1), _e("worker", "errors", "step", 0.6, 1),
        _e("gateway", "errors", "step", 0.5, 2)]},
    "connection_exhaustion": {"roots": ["postgres"], "effects": [
        _e("postgres", "connections", "ramp", 75.0, 0, 40), *_all("latency", "step", 0.05, 35),
        *_all("errors", "step", 0.05, 40)]},
    "container_crash": {"roots": ["worker"], "effects": [
        _e("worker", "errors", "set", 1.0), _e("worker", "cpu", "set", 0.0), _e("queue", "depth", "ramp", 1200.0, 0, 100)]},
    "replica_down": {"roots": ["api-2"], "healthy": ["api-1", "api-3", "host"], "effects": [
        _e("api-2", "errors", "set", 1.0), _e("gateway", "errors", "step", 0.02, 1)]},
    "deployment_failure": {"roots": ["api-3"], "changes": [("api-3", -6, "deployment")], "effects": [
        _e("api-3", "errors", "step", 0.3), _e("api-3", "latency", "mult", 2.0), _e("gateway", "errors", "step", 0.1, 1)]},
    "cache_failure": {"roots": ["redis"], "effects": [
        _e("redis", "errors", "set", 1.0), *_all("latency", "step", 0.02, 1), _e("postgres", "latency", "mult", 2.0, 2),
        _e("postgres", "connections", "step", 25.0, 2)]},
    "queue_backlog": {"roots": ["worker"], "effects": [
        _e("queue", "depth", "ramp", 1500.0, 0, 80), _e("worker", "cpu", "set", 0.97)]},
    "consumer_failure": {"roots": ["worker"], "effects": [
        _e("worker", "errors", "step", 0.4), _e("queue", "depth", "ramp", 900.0, 5, 100)]},
    "dependency_failure": {"roots": ["model"], "effects": [
        _e("model", "latency", "mult", 8.0), _e("model", "errors", "step", 0.2), *_all("latency", "step", 0.1, 1),
        _e("gateway", "latency", "step", 0.1, 2)]},
    "model_degradation": {"roots": ["model"], "effects": [_e("model", "quality_drop", "ramp", 0.12, 0, 60)]},
    "data_drift": {"roots": ["feature-store"], "effects": [
        _e("feature-store", "psi", "ramp", 0.40, 0, 50), _e("model", "quality_drop", "ramp", 0.08, 20, 60)]},
    "simultaneous_failures": {"roots": ["redis", "worker"], "effects": [
        _e("redis", "errors", "set", 1.0), _e("worker", "errors", "set", 1.0, 1),
        _e("queue", "depth", "ramp", 1200.0, 3, 100), *_all("latency", "step", 0.02, 1)]},
    "incident_propagation": {"roots": ["postgres"], "effects": [
        _e("postgres", "latency", "mult", 4.0), *_all("latency", "step", 0.03, 4), _e("gateway", "latency", "step", 0.03, 8),
        _e("gateway", "errors", "step", 0.06, 12)]},
    "stable_no_incident": {"roots": [], "effects": []},
    "spontaneous_recovery": {"roots": ["api-1"], "recovery": "spontaneous", "effects": [
        _e("api-1", "latency", "mult", 3.0, 0, 25)]},
    "recovery_after_remediation": {"roots": ["worker"], "recovery": "remediation", "effects": [
        _e("worker", "errors", "step", 0.5, 0, "remediation"), _e("queue", "depth", "ramp", 600.0, 0, 80)]},
}


def incident_series(name, seed, end_override=None):
    """Signals of one incident. ``end_override`` ends the 'remediation' effects at that step (after the fix)."""
    spec = INCIDENTS[name]
    rng = random.Random(f"incident/{name}/{seed}")
    onset = rng.randint(120, 150)
    series = {}
    for key, signal in SIGNALS.items():
        values = []
        for _ in range(LENGTH_B):
            value = signal["base"] + rng.gauss(0, signal["noise"])
            values.append(max(0.0, value))
        for _ in range(2):  # benign one-point spikes that should not open an incident
            values[rng.randrange(LENGTH_B)] *= rng.uniform(1.5, 2.0)
        series[key] = values
    # All random draws happen before the effects are applied, so a rerun with ``end_override`` sees the same series
    # up to the fix: severity varies 0.6-1.4x and downstream effects get 0-3 extra steps of lag.
    draws = [(rng.uniform(0.6, 1.4), rng.randint(0, 3) if effect["at"] > 0 else 0) for effect in spec["effects"]]
    decoys = []
    if rng.random() < 0.3:
        others = sorted(service for service in GRAPH if service not in spec["roots"])
        decoys.append({"service": rng.choice(others), "at": (onset - rng.randint(3, 40)) * STEP_S, "kind": "config_change"})
    noise = random.Random(f"incident/{name}/{seed}/set")
    for effect, (severity, lag) in zip(spec["effects"], draws):
        key = (effect["service"], effect["signal"])
        start = onset + effect["at"] + lag
        duration = effect["duration"]
        magnitude = (1 + (effect["magnitude"] - 1) * severity if effect["shape"] == "mult" else
                     effect["magnitude"] if effect["shape"] == "set" else effect["magnitude"] * severity)
        if duration == "remediation":
            stop = end_override if end_override is not None else LENGTH_B
        elif duration is not None and effect["shape"] != "ramp":
            stop = start + duration
        else:
            stop = LENGTH_B
        if effect["service"] == "queue" and end_override is not None and spec.get("recovery") == "remediation":
            stop = end_override
        values = series[key]
        for t in range(max(0, start), min(LENGTH_B, stop)):
            if effect["shape"] == "set":
                values[t] = magnitude + noise.gauss(0, SIGNALS[key]["noise"] * 0.2)
            elif effect["shape"] == "step":
                values[t] += magnitude
            elif effect["shape"] == "mult":
                values[t] *= magnitude
            elif effect["shape"] == "ramp":
                values[t] += magnitude * min(1.0, (t - start) / effect["duration"])
    for key, signal in SIGNALS.items():
        if signal.get("integer"):
            series[key] = [float(round(value)) for value in series[key]]
    return {"name": name, "seed": seed, "onset": onset, "series": series,
            "changes": [{"service": s, "at": (onset + offset) * STEP_S, "kind": kind}
                        for s, offset, kind in spec.get("changes", [])] + decoys}


METHODS = ("watch", "watch_effect", "static_baseline")
EFFECT_ALL = 0.2  # watch_effect: every statistical alarm needs a rise of >= 20 % of the limit over the recent median


def alarms_for(case, method="watch"):
    """Per-signal alarm lists: the VPS watch rule as deployed, the rule with an effect-size floor on every signal,
    or the static-threshold baseline."""
    out = {}
    for key, values in case["series"].items():
        signal = SIGNALS[key]
        flags = vps_watch.signal_flags(values, signal["limit"])
        if method == "watch":
            out[key] = [t >= WARMUP_B and vps_watch.alarm_at(values, flags, signal["limit"], t + 1,
                                                             signal["saturation"])[0] for t in range(LENGTH_B)]
        elif method == "watch_effect":
            floor = vps_watch.EFFECT_FLOOR if signal["saturation"] else 0.0
            out[key] = [t >= WARMUP_B and vps_watch.alarm_at(values, flags, signal["limit"], t + 1, True, floor=floor,
                                                             min_effect=EFFECT_ALL)[0] for t in range(LENGTH_B)]
        else:
            out[key] = tail_any(flags["static"], WARMUP_B)
    return out


PERSISTENCE = TAIL + 2   # the watch holds an alarm for TAIL points after the last anomalous one, so this asks the
                         # underlying condition to last 3 points; PERSISTENCE = TAIL is the watch's raw behaviour


def declare(alarms, persistence=PERSISTENCE, not_before=0):
    """Incident declaration: the first service alarm from ``not_before`` on that persists ``persistence`` points.

    Also returns every earlier persistent start (merged when closer than 10 points): the false declarations.
    ``not_before`` only matches declarations to the injected window (event-based scoring); the rule itself never
    sees it.
    """
    service_alarm = {}
    for (service, _), flags in alarms.items():
        current = service_alarm.setdefault(service, [False] * LENGTH_B)
        service_alarm[service] = [a or b for a, b in zip(current, flags)]
    runs = {}
    for service, flags in service_alarm.items():
        runs[service] = []
        t = 0
        while t < LENGTH_B:
            if flags[t]:
                start = t
                while t < LENGTH_B and flags[t]:
                    t += 1
                runs[service].append((start, t))
            else:
                t += 1
    persistent = sorted(start for rows in runs.values() for start, end in rows if end - start >= persistence)
    early = []
    for start in persistent:
        if start < not_before and (not early or start - early[-1] >= 10):
            early.append(start)
    later = [start for start in persistent if start >= not_before]
    if not later:
        return None, {}, service_alarm, early
    declared = later[0]
    onsets = {}
    for service, rows in runs.items():
        starts = [start for start, end in rows if end - start >= persistence and declared - 10 <= start <= declared + 30]
        if starts:
            onsets[service] = min(starts)
    return declared, onsets, service_alarm, early


def utilisation_at(case, t):
    out = {}
    for service, keys in UTILISATION.items():
        out[service] = max(case["series"][key][min(t, LENGTH_B - 1)] / SIGNALS[key]["limit"] for key in keys)
    return out


def diagnose(case, alarms, not_before=0):
    declared, onsets, service_alarm, early = declare(alarms, not_before=not_before)
    if declared is None:
        return {"declared": None, "false_declarations": len(early), "service_alarm": service_alarm}
    t_onsets = {service: step * STEP_S for service, step in onsets.items()}
    result = rca.rank(GRAPH, t_onsets, case["changes"], utilisation_at(case, declared))
    temporal = sorted(onsets, key=lambda service: (onsets[service], service))
    return {"declared": declared, "onsets": onsets, "rca": result, "temporal": temporal,
            "service_alarm": service_alarm, "false_declarations": len(early)}


def run_incident(name, seed):
    spec = INCIDENTS[name]
    case = incident_series(name, seed)
    roots = set(spec["roots"])
    row = {"scenario": name, "seed": seed, "onset": case["onset"], "roots": sorted(roots)}
    for method in METHODS:
        alarms = alarms_for(case, method)
        not_before = case["onset"] - 5 if roots else LENGTH_B
        found = diagnose(case, alarms, not_before)
        declared = found["declared"]
        entry = {"declared": declared, "false_declarations": found["false_declarations"],
                 "false_incident": found["false_declarations"] > 0,
                 "detected": bool(roots) and declared is not None,
                 "mttd_s": (declared - case["onset"]) * STEP_S if roots and declared is not None else None}
        if entry["detected"]:
            hypotheses = [h["service"] for h in found["rca"]["hypotheses"]]
            entry.update({
                "top1": hypotheses[:1] and hypotheses[0] in roots, "top3": bool(roots & set(hypotheses[:3])),
                "temporal_top1": bool(found["temporal"]) and found["temporal"][0] in roots,
                "temporal_top3": bool(roots & set(found["temporal"][:3])),
                "top_hypothesis": hypotheses[0] if hypotheses else None,
                "confidence": found["rca"]["hypotheses"][0]["confidence"] if hypotheses else None,
                "close": any("close" in item for item in found["rca"]["missing"]),
                "all_roots_in_top_n": roots <= set(hypotheses[:len(roots) + 1])})
            if spec.get("healthy"):
                entry["healthy_blamed_top1"] = hypotheses[0] in spec["healthy"] if hypotheses else False
        if method != "static_baseline":
            entry.update(recovery(name, case, found, roots, method))
        row[method] = entry
    return row


def recovery(name, case, found, roots, method="watch"):
    spec = INCIDENTS[name]
    if spec.get("recovery") == "spontaneous":
        end = case["onset"] + max(e["duration"] for e in spec["effects"])
        return {"recovery": _cleared(found.get("service_alarm", {}), roots, end)}
    if spec.get("recovery") != "remediation" or found["declared"] is None:
        return {}
    declared = found["declared"]
    hypotheses = found["rca"]["hypotheses"]
    incident = {"id": f"study-{name}-{case['seed']}", "confidence": hypotheses[0]["confidence"] if hypotheses else 0.0}
    executed = []
    def stub(target):
        executed.append(target)
        return {"simulated": True, "target": target}
    remediator = Remediator("approved", executors={"restart_workload": stub, "clear_fault_injection": stub})
    blocked = [remediator.apply({"action": "restart_workload", "target": "postgres", "params": {}}, incident,
                                approved_by="study-policy"),
               remediator.apply({"action": "shell", "target": "lab-worker", "params": {}}, incident,
                                approved_by="study-policy")]
    top = hypotheses[0]["service"] if hypotheses else None
    proposal = {"action": "restart_workload", "target": "lab-worker" if top == "worker" else str(top), "params": {}}
    decision = remediator.apply(proposal, incident, approved_by="study-policy")
    first = decision
    if decision["outcome"] == "blocked_by_policy" and proposal["target"] == "lab-worker":
        # the policy allows only low-risk actions below its confidence threshold: clearing the lab's own fault
        decision = remediator.apply({"action": "clear_fault_injection", "target": "lab-worker", "params": {}},
                                    incident, approved_by="study-policy")
    fix_at = declared + 3
    if decision["outcome"] == "executed":
        after = incident_series(name, case["seed"], end_override=fix_at)
        cleared = _cleared(diagnose(after, alarms_for(after, method), case["onset"] - 5)["service_alarm"], roots, fix_at)
    else:
        cleared = False
    return {"recovery": cleared, "remediation": {
        "first_proposal": {"action": first["action"], "outcome": first["outcome"], "reason": first.get("reason")},
        "decision": f"{decision['action']}:{decision['outcome']}", "reason": decision.get("reason"), "rca_top": top,
        "confidence": incident["confidence"], "fix_at_step": fix_at, "executed_targets": executed,
        "policy_blocks": [entry["outcome"] for entry in blocked],
        "audit_chain_verified": verify_chain(remediator.audit), "audit_entries": len(remediator.audit)}}


def _cleared(service_alarm, roots, end, grace=15):
    """Recovery observed: no persistent root alarm (the declaration rule) from ``end + grace`` to the end."""
    if not roots:
        return None

    def persistent(flags):
        run = 0
        for flag in flags:
            run = run + 1 if flag else 0
            if run >= PERSISTENCE:
                return True
        return False
    return all(not persistent(service_alarm.get(root, [False] * LENGTH_B)[end + grace:]) for root in roots)


def incident_study(seeds=10, offset=0):
    started = perf_counter()
    rows = [run_incident(name, seed) for name in INCIDENTS for seed in range(offset, offset + seeds)]
    per = {}
    for name in INCIDENTS:
        subset = [r for r in rows if r["scenario"] == name]
        per[name] = {method: _incident_summary([r[method] for r in subset], bool(INCIDENTS[name]["roots"]))
                     for method in METHODS}
        for method in METHODS:
            extra = [r[method] for r in subset]
            if INCIDENTS[name].get("healthy"):
                judged = [e for e in extra if "healthy_blamed_top1" in e]
                per[name][method]["healthy_blamed_top1_rate"] = _rate([e["healthy_blamed_top1"] for e in judged])
            if method == "static_baseline":
                continue
            if INCIDENTS[name].get("recovery"):
                per[name][method]["recovery_observed_rate"] = _rate([e.get("recovery") for e in extra
                                                                      if e.get("recovery") is not None])
            if INCIDENTS[name].get("recovery") != "remediation":
                continue
            remediations = [e["remediation"] for e in extra if "remediation" in e]
            per[name][method]["remediation"] = {
                    "decisions": _count(r["decision"] for r in remediations),
                    "policy_blocks_out_of_sandbox_and_shell": all(r["policy_blocks"] == ["blocked_by_policy"] * 2
                                                                  for r in remediations),
                    "audit_chain_verified": all(r["audit_chain_verified"] for r in remediations),
                    "first_proposal_restart": _count(r["first_proposal"]["outcome"] for r in remediations),
                    "first_proposal_reasons": _count(r["first_proposal"]["reason"] for r in remediations
                                                     if r["first_proposal"]["reason"])}
    totals = {method: _incident_summary([r[method] for r in rows if INCIDENTS[r["scenario"]]["roots"]], True)
              for method in METHODS}
    for method in totals:
        quiet = [r[method] for r in rows if not INCIDENTS[r["scenario"]]["roots"]]
        totals[method]["quiet_false_incident_rate"] = _rate([e["false_incident"] for e in quiet])
    raw = []
    for seed in range(offset, offset + seeds):
        case = incident_series("stable_no_incident", seed)
        raw.append(bool(declare(alarms_for(case), persistence=TAIL, not_before=LENGTH_B)[3]))
    totals["watch"]["quiet_false_incident_rate_raw_tail"] = _rate(raw)
    calibration = {method: rca_calibration([r[method] for r in rows]) for method in METHODS}
    return {"scope": "SYNTHETIC multi-service incidents (11 services, 1 point/min); not production data",
            "scenarios": len(INCIDENTS), "seeds": seeds, "seed_offset": offset, "runs": len(rows), "graph": GRAPH,
            "methods": {"watch": "vps_watch.alarm_at as deployed (static, or EWMA and MAD; level and effect floors "
                                 "on saturation signals)",
                        "watch_effect": f"the same rule plus an effect-size floor of {EFFECT_ALL:.0%} of the limit on "
                                        "every signal (saturation signals keep the level floor)",
                        "static_baseline": "static thresholds only; first-onset ordering as the RCA baseline"},
            "per_scenario": per, "totals": totals, "rca_calibration": calibration,
            "elapsed_s": round(perf_counter() - started, 1)}


def _rate(values):
    values = [bool(v) for v in values if v is not None]
    return round(sum(values) / len(values), 4) if values else None


def _count(values):
    out = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return out


def _incident_summary(entries, expects_incident):
    detected = [e for e in entries if e["detected"]]
    mttd = [e["mttd_s"] for e in detected if e["mttd_s"] is not None]
    out = {"runs": len(entries), "false_incident_rate": _rate([e["false_incident"] for e in entries]),
           "false_declarations": sum(e["false_declarations"] for e in entries)}
    if expects_incident:
        out.update({"detection_rate": _rate([e["detected"] for e in entries]),
                    "mttd_s_mean": round(sum(mttd) / len(mttd), 1) if mttd else None,
                    "mttd_s_median": median(mttd) if mttd else None,
                    "rca_top1": _rate([e.get("top1") for e in detected]),
                    "rca_top3": _rate([e.get("top3") for e in detected]),
                    "temporal_baseline_top1": _rate([e.get("temporal_top1") for e in detected]),
                    "temporal_baseline_top3": _rate([e.get("temporal_top3") for e in detected])})
        tops = _count(e.get("top_hypothesis") for e in detected)
        out["top_hypotheses"] = dict(sorted(tops.items(), key=lambda item: -item[1])[:3])
    return out


# --------------------------------------------------------------------------- D. RCA calibration

def rca_calibration(entries):
    judged = [e for e in entries if e.get("detected") and e.get("confidence") is not None]
    buckets = {"<0.30": [], "0.30-0.50": [], ">=0.50": []}
    for entry in judged:
        confidence = entry["confidence"]
        bucket = "<0.30" if confidence < 0.30 else "0.30-0.50" if confidence < 0.50 else ">=0.50"
        buckets[bucket].append(entry["top1"])
    close = [e["top1"] for e in judged if e["close"]]
    apart = [e["top1"] for e in judged if not e["close"]]
    return {"judged": len(judged),
            "top1_by_confidence": {k: {"n": len(v), "top1": _rate(v)} for k, v in buckets.items()},
            "top1_when_flagged_close": {"n": len(close), "top1": _rate(close)},
            "top1_when_not_close": {"n": len(apart), "top1": _rate(apart)}}


# --------------------------------------------------------------------------- C. forecasting

LENGTH_C = 600
SEASON_C = 120
CAL_START, TEST_START = 300, 450
HORIZON_C = 15
LEAD_HORIZON = 180
REPLICA_RPS = 50.0


def family(name, seed):
    rng = random.Random(f"forecast/{name}/{seed}")
    t_range = range(LENGTH_C)
    if name == "cpu_seasonal_trend":
        return [0.30 + 0.0009 * t + 0.12 * sin(2 * pi * t / SEASON_C) + rng.gauss(0, 0.02) for t in t_range], 0.85
    if name == "memory_leak":
        return [0.35 + 0.0011 * t + rng.gauss(0, 0.008) for t in t_range], 0.90
    if name == "queue_growth":
        return [float(max(0, round(50 + 0.004 * t * t + rng.gauss(0, 15)))) for t in t_range], 1000.0
    if name == "traffic_growth":
        return [max(0.0, 40 * (1 + 0.003 * t) * (1 + 0.3 * sin(2 * pi * t / SEASON_C)) + rng.gauss(0, 3))
                for t in t_range], None
    if name == "latency_creep":
        return [0.08 * exp(0.003 * t) + rng.gauss(0, 0.005) for t in t_range], 0.30
    if name == "connection_exhaustion":
        return [float(round(30 + 10 * (t // 90) + 0.05 * t + rng.gauss(0, 2))) for t in t_range], 100.0
    if name == "flat_noise":
        return [0.45 + rng.gauss(0, 0.03) for t in t_range], 0.85
    raise ValueError(f"unknown family: {name}")


FAMILIES = ("cpu_seasonal_trend", "memory_leak", "queue_growth", "traffic_growth", "latency_creep",
            "connection_exhaustion", "flat_noise")


def rolling(series, model, origins, horizon=HORIZON_C):
    actual, predicted = [], []
    for origin in origins:
        actual += series[origin:origin + horizon]
        predicted += forecast.MODELS[model](series[:origin], horizon, SEASON_C)
    return actual, predicted


def calibration_origins(end, horizon=HORIZON_C, span=150, step=5):
    """Origins whose whole forecast window ends before ``end``: residuals never see data at or after ``end``."""
    return list(range(max(SEASON_C, end - span), end - horizon + 1, step))


def forecast_study(seeds=10, offset=0):
    started = perf_counter()
    models = list(forecast.MODELS)
    accuracy = {f: {m: [] for m in models} for f in FAMILIES}
    leak_check = True
    lead = {m: [] for m in ("linear_trend", "holt")}
    false_warning = {m: [] for m in ("linear_trend", "holt")}
    replicas = {m: [] for m in models}
    for name in FAMILIES:
        for seed in range(offset, offset + seeds):
            series, limit = family(name, seed)
            cal = calibration_origins(TEST_START)
            test = list(range(TEST_START, LENGTH_C - HORIZON_C + 1, 5))
            leak_check &= max(cal) + HORIZON_C <= TEST_START
            scale = sum(abs(series[i] - series[i - 1]) for i in range(1, TEST_START)) / (TEST_START - 1)
            for model in models:
                cal_actual, cal_pred = rolling(series, model, cal)
                residuals = [a - p for a, p in zip(cal_actual, cal_pred)]
                actual, predicted = rolling(series, model, test)
                bounds = forecast.interval(predicted, residuals)
                covered = sum(low <= a <= high for a, (low, high) in zip(actual, bounds)) / len(actual)
                width = sum(high - low for low, high in bounds) / len(bounds)
                accuracy[name][model].append({
                    "mae": forecast.mae(actual, predicted), "rmse": forecast.rmse(actual, predicted),
                    "mase": forecast.mae(actual, predicted) / scale if scale else None,
                    "coverage90": covered, "width": width / (abs(sum(actual) / len(actual)) or 1.0)})
            if limit is not None:
                crossing = next((t for t, value in enumerate(series) if value >= limit), None)
                for origin in range(CAL_START, LENGTH_C - LEAD_HORIZON, 10):
                    if crossing is not None and crossing <= origin:
                        continue
                    steps_left = crossing - origin if crossing is not None else None
                    for model in lead:
                        cal_actual, cal_pred = rolling(series[:origin], model, calibration_origins(origin))
                        residuals = [a - p for a, p in zip(cal_actual, cal_pred)]
                        prediction = forecast.time_to_threshold(series[:origin], limit, horizon=LEAD_HORIZON,
                                                                model=model, residuals=residuals, season=SEASON_C)
                        if steps_left is not None and steps_left <= LEAD_HORIZON:
                            upper, point = prediction["steps_upper_bound"], prediction["steps_point"]
                            lead[model].append({"family": name, "actual": steps_left, "upper": upper, "point": point,
                                                "in_time": upper is not None and upper <= steps_left})
                        else:
                            false_warning[model].append(prediction["steps_upper_bound"] is not None)
            if name == "traffic_growth":
                for origin in range(CAL_START, LENGTH_C - 60 + 1, 20):
                    needed = forecast.replicas_needed(series[origin:origin + 60], REPLICA_RPS)["replicas"]
                    for model in models:
                        plan = forecast.replicas_needed(forecast.MODELS[model](series[:origin], 60, SEASON_C),
                                                        REPLICA_RPS)["replicas"]
                        replicas[model].append(plan - needed)
    table = {}
    for name in FAMILIES:
        table[name] = {}
        for model in models:
            rows = accuracy[name][model]
            table[name][model] = {key: round(sum(r[key] for r in rows) / len(rows), 4)
                                  for key in ("mae", "rmse", "mase", "coverage90", "width")}
        table[name]["best_by_mase"] = min(models, key=lambda m: table[name][m]["mase"])
        table[name]["beats_naive"] = table[name][table[name]["best_by_mase"]]["mase"] < table[name]["naive"]["mase"]
    lead_summary = {}
    for model, rows in lead.items():
        errors = [abs(r["point"] - r["actual"]) for r in rows if r["point"] is not None]
        lead_summary[model] = {
            "origins_with_crossing_in_horizon": len(rows),
            "warned_in_time_rate": _rate([r["in_time"] for r in rows]),
            "point_forecast_found_rate": _rate([r["point"] is not None for r in rows]),
            "median_abs_error_steps": median(errors) if errors else None,
            "false_warning_rate": _rate(false_warning[model]), "false_warning_origins": len(false_warning[model]),
            "by_family": {f: _rate([r["in_time"] for r in rows if r["family"] == f])
                          for f in sorted({r["family"] for r in rows})}}
    replica_summary = {model: {"origins": len(diffs), "exact": _rate([d == 0 for d in diffs]),
                               "under_provisioned": _rate([d < 0 for d in diffs]),
                               "over_provisioned": _rate([d > 0 for d in diffs])}
                       for model, diffs in replicas.items()}
    return {"scope": "SYNTHETIC series; rolling-origin (retrospective walk-forward), not a prospective forecast",
            "families": FAMILIES, "seeds": seeds, "seed_offset": offset, "models": models, "horizon_steps": HORIZON_C,
            "split": {"calibration_origins": [CAL_START, TEST_START - HORIZON_C], "test_origins": [TEST_START,
                                                                                                 LENGTH_C - HORIZON_C],
                      "no_leakage": leak_check},
            "accuracy": table, "saturation_lead": lead_summary, "replicas_next_hour": replica_summary,
            "elapsed_s": round(perf_counter() - started, 1)}


# --------------------------------------------------------------------------- E. evidence

def _verified(row):
    path = ROOT / row.get("artifact", "")
    if not row.get("artifact") or not path.is_file():
        return None
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != row.get("sha256"):
        return None
    return json.loads(raw)


def _checks(artifact):
    checks = artifact.get("checks") or []
    if isinstance(checks, dict):
        return {name: (value if isinstance(value, str) else value.get("status")) for name, value in checks.items()}
    return {row["name"]: row["status"] for row in checks}


def rule_for_seconds(text, alert="Cloud360ShowcaseDown"):
    match = re.search(rf"alert:\s*{alert}\s*\n(?:.*\n)*?\s*for:\s*(\d+)([smh])", text)
    if not match:
        return None
    return int(match.group(1)) * {"s": 1, "m": 60, "h": 3600}[match.group(2)]


def drill_analysis(index):
    entry = index.get("aiops_vps_2026_12_08", {})
    rule_for = rule_for_seconds(RULES.read_text(encoding="utf-8")) if RULES.is_file() else None
    drills = []
    for row in entry.get("runs", []):
        if row.get("kind") != "drill":
            continue
        artifact = _verified(row)
        if artifact is None:
            drills.append({"run_id": row.get("run_id"), "verified": False})
            continue
        events = {item["event"]: item["t_s"] for item in artifact.get("timeline", [])}
        stop = events.get("showcase_stopped")

        def since(event):
            return round(events[event] - stop, 1) if event in events and stop is not None else None
        drill = {"run_id": row["run_id"], "status": artifact["status"], "verified": True,
                 "measured_as_recorded": artifact.get("measured"),
                 "reference": "t=0 is the start of the drill command; the container stops at showcase_stopped",
                 "after_stop_s": {name: since(name) for name in ("prometheus_sees_up_0", "alert_pending",
                                                                  "aiops_detected", "alert_firing", "showcase_healthy",
                                                                  "alert_resolved")}}
        if artifact["status"] == "PASS" and rule_for:
            firing, aiops = events.get("alert_firing"), events.get("aiops_detected")
            prom = events.get("prometheus_sees_up_0")
            drill["decomposition"] = {
                "rule_for_s": rule_for, "drill_poll_interval_s": 15,
                "gap_aiops_to_firing_s": round(firing - aiops, 1),
                "prometheus_before_aiops_s": round(aiops - prom, 1),
                "pending_observed_to_firing_s": round(firing - events["alert_pending"], 1),
                "implied_pending_start_after_stop_s": round(firing - rule_for - stop, 1),
                "share_of_gap_explained_by_for": round(min(1.0, rule_for / (firing - aiops)), 3),
                "reading": ("the alert went pending as soon as Prometheus saw up==0 and fired only after the rule's "
                            f"'for: {rule_for // 60}m' hold; the AIOps check runs after Prometheus reports up==0, so "
                            "it cannot be faster than the scrape: its 1.2 s is analysis time, and its lead over the "
                            "alert comes from the hold, not from faster collection")}
        drills.append(drill)
    return {"drills": drills, "preserved_measured_drill": entry.get("measured_drill"),
            "failed_then_fixed": entry.get("failed_then_fixed"), "rule_file": RULES.relative_to(ROOT).as_posix()}


EVIDENCE_GROUPS = {
    "remediation": ["aiops_governed_remediation", "alert_resolves_after_remediation",
                    "aiops_does_not_act_without_approval"],
    "self_healing": ["restarted_replica_rejoins", "traffic_returns_to_rejoined_replica",
                     "deleted_pod_replaced_without_failed_requests", "drift_detected_and_reconciled_from_desired_state",
                     "recovers_within_3s_of_unpause", "dependency_loss_bounded_and_recovered",
                     "memory_pressure_bounded_and_recovered", "restart_policy_gives_up_after_two"],
    "rollback": ["bad_rollout_held_by_readiness_and_rolled_back", "live_state_matches_desired_after_undo",
                 "drill_single_restored_and_accepting_writes", "drill_periodic_restored_and_accepting_writes"],
    "failover": ["dead_replica_marked_down", "aiops_flags_only_the_dead_replica", "aiops_rca_points_to_dead_replica",
                 "failover_keeps_errors_low", "drained_replica_gets_no_new_requests"],
    "autoscaling": ["hpa_scaled_out_under_cpu_load"],
}
EVIDENCE_SOURCES = (("pr15", "observability_runs"), ("pr22", "runs"), ("pr25", "runs"), ("pr29", "runs"))


def local_evidence(index):
    groups = {name: {"pass": 0, "total": 0, "checks": {}} for name in EVIDENCE_GROUPS}
    runs, rejected = [], []
    for key, field in EVIDENCE_SOURCES:
        rows = index.get(key, {}).get(field, [])
        rows = rows if isinstance(rows, list) else [rows]
        for row in rows:
            artifact = _verified(row)
            if artifact is None:
                rejected.append(row.get("run_id"))
                continue
            checks = _checks(artifact)
            runs.append({"key": key, "run_id": row["run_id"], "status": artifact.get("status")})
            for group, names in EVIDENCE_GROUPS.items():
                for name in names:
                    if name in checks:
                        groups[group]["total"] += 1
                        groups[group]["pass"] += checks[name] == "PASS"
                        tally = groups[group]["checks"].setdefault(name, [0, 0])
                        tally[0] += checks[name] == "PASS"
                        tally[1] += 1
    for group in groups.values():
        group["success_rate"] = round(group["pass"] / group["total"], 4) if group["total"] else None
        group["checks"] = {name: f"{p}/{t}" for name, (p, t) in group["checks"].items()}
    return {"scope": "LOCAL real workloads (Docker, HAProxy, k3s, PostgreSQL) on loopback; verified artifacts only",
            "runs": runs, "rejected_unverified": rejected, "groups": groups}


def vps_watch_is_recommend_only():
    """Feed the real watch rule a synthetic outage and check that nothing is ever executed."""
    now = 1_000_000.0
    signals = {name: [(now - 60 * (40 - i), 0.0) for i in range(40)] for name in vps_watch.LIMITS}
    signals["showcase_down"] = [(t, 1.0 if i >= 34 else 0.0) for i, (t, _) in enumerate(signals["showcase_down"])]
    signals["disk_used"] = [(t, 0.26 + 0.0005 * (i % 2)) for i, (t, _) in enumerate(signals["disk_used"])]
    findings, _, incident, decisions = vps_watch.analyse(signals, [], now)
    outcomes = sorted({d["outcome"] for d in decisions})
    return {"incident_symptoms": incident["symptoms"] if incident else [],
            "rca_top": incident["diagnosis"]["hypotheses"][0]["service"] if incident else None,
            "decision_outcomes": outcomes, "executed": "executed" in outcomes,
            "flat_disk_state": findings["disk_used"]["state"]}


NOT_MEASURED = {
    "mtta": "sem registro de reconhecimento humano: nenhum plantão real foi simulado",
    "mttr_real": "o único incidente real (simulado da vitrine) foi restaurado por comando do operador após o disparo; "
                 "o AIOps na VPS só recomenda, então não há MTTR de remediação automática a medir",
    "recurrence": "não há histórico de produção; reincidência exige meses de incidentes reais",
    "slo_impact_real": "a vitrine não tem tráfego de usuários; o impacto em SLO só existe nos cenários sintéticos e locais",
}


# --------------------------------------------------------------------------- run

def git_state():
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip())
    return commit, dirty


def findings_from(result):
    found = []
    floor = result["floor"]
    best = floor["best_actionable"]
    if best != DEPLOYED:
        policies_ = floor["policies"]
        why = {"static": "o caminho estatístico não acrescentou detecção acionável nem antecedência em sinais de "
                         f"saturação (MTTD {policies_['static']['actionable']['mttd_steps_mean']} contra "
                         f"{policies_[DEPLOYED]['actionable']['mttd_steps_mean']} min), só alarmes falsos; a "
                         "recomendação é tratá-lo como informativo nesses sinais, sem mudança automática",
               "static_warn_80": "não adotada sem dado real: na VPS o load1 chega a 88-92 % do limite em picos"}
        found.append(f"EFFECT_FLOOR: a melhor política no rótulo acionável foi {best} (diferença de F1 "
                     f"{floor['watch_rule_vs_best_f1_gap']} para a regra adotada {DEPLOYED}); "
                     + why.get(best, "não adotada: ver a tabela da parte A"))
    low = floor["by_kind"].get(DEPLOYED, {})
    for kind in ("spike_low", "regime_low", "leak_low_slow", "leak_low_fast"):
        if kind not in low:
            continue
        hit, total = (int(x) for x in low[kind]["detected"].split("/"))
        if hit < total:
            found.append(f"EFFECT_FLOOR: anomalia em baixa utilização detectada em {hit}/{total} ({kind}); "
                         "é o custo de não paginar sinais longe do limite")
    for name, row in result["incidents"]["per_scenario"].items():
        watch = row["watch"]
        if INCIDENTS[name]["roots"]:
            if (watch.get("detection_rate") or 0) < 1.0:
                found.append(f"incidente {name}: detecção {watch.get('detection_rate')}")
            if watch.get("rca_top1") is not None and watch["rca_top1"] < 0.8:
                found.append(f"RCA {name}: top-1 {watch['rca_top1']} (top-3 {watch.get('rca_top3')}); "
                             f"hipótese mais citada {list(watch.get('top_hypotheses', {}))[:1]}")
        elif (watch.get("false_incident_rate") or 0) > 0:
            found.append(f"cenário estável {name}: incidente falso em {watch['false_incident_rate']} das execuções")
    totals = result["incidents"]["totals"]
    if (totals["watch"]["false_incident_rate"] or 0) > (totals["static_baseline"]["false_incident_rate"] or 0):
        found.append(f"regra da VPS no catálogo multisserviço: declaração falsa em {_pct(totals['watch']['false_incident_rate'])} "
                     f"das execuções contra {_pct(totals['static_baseline']['false_incident_rate'])} da base estática "
                     f"(detecção {_pct(totals['watch']['detection_rate'])} contra {_pct(totals['static_baseline']['detection_rate'])})")
    for name, row in result["forecast"]["accuracy"].items():
        best = row["best_by_mase"]
        if row[best]["coverage90"] < 0.8:
            found.append(f"previsão {name}: intervalo de 90 % cobriu {row[best]['coverage90']} no teste ({best})")
    return found


HOLDOUT = 100  # evaluation seeds start here; seeds below were used while designing the study


def run(floor_seeds=10, incident_seeds=10, forecast_seeds=10, with_ml=True, write=True, markdown=None, offset=HOLDOUT):
    run_id = f"cloud360-aiops-study-{uuid4().hex[:12]}"
    started_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    commit, dirty = git_state()
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    result = {"floor": floor_study(floor_seeds, with_ml, offset), "incidents": incident_study(incident_seeds, offset),
              "forecast": forecast_study(forecast_seeds, offset), "drills": drill_analysis(index),
              "local_evidence": local_evidence(index), "vps_watch_check": vps_watch_is_recommend_only(),
              "not_measured": NOT_MEASURED}
    remediation = result["incidents"]["per_scenario"]["recovery_after_remediation"]["watch"].get("remediation", {})
    drills = result["drills"]["drills"]
    passed = [d for d in drills if d.get("status") == "PASS" and d.get("decomposition")]
    checks = {
        "floor_study_covers_kinds_and_resources": result["floor"]["series"] == len(FLOOR_KINDS) * len(RESOURCES) * floor_seeds,
        "flat_low_signal_is_silent_with_floor": result["floor"]["by_kind"][DEPLOYED]["constant_low"]["false_episodes"] == 0,
        "deployed_rule_not_worse_than_previous": result["floor"]["deployed_vs_previous_f1"] >= 0,
        "incident_catalogue_has_22_scenarios": len(INCIDENTS) == 22,
        "forecast_split_has_no_leakage": result["forecast"]["split"]["no_leakage"],
        "vps_watch_never_executes": not result["vps_watch_check"]["executed"],
        "vps_watch_ignores_flat_disk": result["vps_watch_check"]["flat_disk_state"] == "normal",
        "remediation_policy_blocks_out_of_sandbox_and_shell": remediation.get("policy_blocks_out_of_sandbox_and_shell") is True,
        "remediation_audit_chain_verified": remediation.get("audit_chain_verified") is True,
        "both_oracle_drills_preserved_and_verified": len(drills) >= 2 and all(d["verified"] for d in drills),
        "drill_numbers_match_preserved_record": bool(passed) and passed[0]["measured_as_recorded"] == result["drills"]["preserved_measured_drill"],
        "local_evidence_verified": not result["local_evidence"]["rejected_unverified"] and bool(result["local_evidence"]["runs"]),
    }
    findings = findings_from(result)
    status = "FAIL" if not all(checks.values()) else "PASS_WITH_FINDINGS" if findings else "PASS"
    artifact = {"run_id": run_id, "status": status, "started_utc": started_utc,
                "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                "scope": "offline: synthetic generators plus verified evidence files; no network, container or VPS",
                "checks": [{"name": k, "status": "PASS" if v else "FAIL"} for k, v in checks.items()],
                "findings": findings, "result": result}
    if write:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        path = EVIDENCE / f"{run_id}.json"
        path.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        artifact["artifact"] = path.relative_to(ROOT).as_posix()
        artifact["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if markdown:
        Path(markdown).write_text(render(artifact), encoding="utf-8")
    return artifact


def _pct(value):
    return "n/d" if value is None else f"{100 * value:.1f} %"


def render(artifact):
    r = artifact["result"]
    floor, inc, fc = r["floor"], r["incidents"], r["forecast"]
    lines = ["# Estudo experimental do AIOps (REAUDITORIA §5)", "",
             f"Execução `{artifact['run_id']}` · status **{artifact['status']}** · commit `{artifact['source_commit'][:7]}`"
             f"{' (árvore com alterações)' if artifact['worktree_dirty'] else ''} · {artifact['finished_utc']}", "",
             "Gerado por `py -3.10 -B -m cloud360.aiops.study`. As partes A a D usam **dados sintéticos**: descrevem "
             "estes geradores e não são desempenho em produção. A parte E lê só artefatos de execuções anteriores cujo "
             "SHA-256 confere. Nada aqui acessa a VPS, uma nuvem ou um contêiner.", "",
             "## Verificações", "", "| Verificação | Resultado |", "|---|---|"]
    lines += [f"| `{c['name']}` | {c['status']} |" for c in artifact["checks"]]
    lines += ["", "## A. EFFECT_FLOOR", "",
              f"{floor['series']} séries ({len(floor['kinds'])} tipos × {len(floor['resources'])} recursos × "
              f"{floor['seeds']} sementes), 1 ponto por minuto, 6 h cada. Dois rótulos: **anomalia** (todo desvio "
              f"injetado) e **acionável** ({floor['labels']['actionable']}). O rótulo é conferido na própria série: "
              f"{floor['relabelled_not_crossing']} janelas desenhadas para cruzar o limite não o cruzaram no horizonte e "
              "contam como não acionáveis.", "",
              "| Política | Família | F1 acionável | Recall acionável | Precisão acionável | Alarmes falsos/1000 pts | "
              "Séries estáveis com alarme | MTTD médio (min) | Recall anomalia | Custo ms/1000 pts |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for name in floor["ranking_actionable"]:
        p = floor["policies"][name]
        a, n = p["actionable"], p["anomaly"]
        lines.append(f"| `{name}` | {p['family']} | {a['f1']} | {_pct(a['recall'])} | {_pct(a['precision'])} | "
                     f"{a['false_alarms_per_1000_points']} | {_pct(a['quiet_series_with_false_alarm'])} | "
                     f"{a['mttd_steps_mean']} | {_pct(n['recall'])} | {p['cost_ms_per_1000_points']} |")
    lines += ["", f"Melhor no rótulo acionável: `{floor['best_actionable']}`. Regra adotada na VPS: `{floor['deployed_rule']}` "
              f"(antes: `{floor['previous_rule']}`; ganho de F1 {floor['deployed_vs_previous_f1']}); diferença para a melhor: "
              f"{floor['watch_rule_vs_best_f1_gap']}. O desempate usa menos alarmes falsos e depois a regra mais simples.", "",
              "F1 acionável por tipo de recurso:", "", "| Política | " + " | ".join(floor["resources"]) + " |",
              "|---|" + "---|" * len(floor["resources"])]
    for name, row in floor["f1_actionable_by_resource"].items():
        lines.append(f"| `{name}` | " + " | ".join(str(row.get(resource)) for resource in floor["resources"]) + " |")
    lines += ["", "Detecção por tipo de sinal (rótulo anomalia):", "",
              "| Tipo | " + " | ".join(f"`{n}`" for n in floor["by_kind"]) + " |",
              "|---|" + "---|" * len(floor["by_kind"])]
    for kind in floor["kinds"]:
        cells = []
        for name in floor["by_kind"]:
            row = floor["by_kind"][name].get(kind, {})
            cells.append(f"{row.get('detected', '-')} · falsos {row.get('false_episodes', '-')}")
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    lines += ["", "## B. Catálogo de incidentes", "",
              f"{inc['scenarios']} cenários × {inc['seeds']} sementes = {inc['runs']} execuções sobre 11 serviços "
              "(gateway, três réplicas de API, PostgreSQL, Redis, fila, worker, modelo, feature store e host). "
              f"Incidente declarado quando a condição de alarme persiste 3 pontos (alarme por {PERSISTENCE} pontos "
              "com a cauda de 5 da regra), sem usar o gabarito. A linha de base sem IA "
              "usa só limites estáticos e culpa o primeiro serviço a alarmar.", "",
              "| Cenário | Detecção | MTTD médio (s) | RCA top-1 | RCA top-3 | RCA top-1 com piso de efeito | "
              "Base estática: detecção / top-1 | 1ª anomalia top-1 | Declarações falsas (regra / efeito / base) | Extra |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for name, row in inc["per_scenario"].items():
        w, e, b = row["watch"], row["watch_effect"], row["static_baseline"]
        extra = []
        if "healthy_blamed_top1_rate" in w:
            extra.append(f"réplica saudável ou host culpado: {_pct(w['healthy_blamed_top1_rate'])}")
        if "recovery_observed_rate" in w:
            extra.append(f"recuperação observada: {_pct(w['recovery_observed_rate'])} (efeito: "
                         f"{_pct(e.get('recovery_observed_rate'))})")
        if "remediation" in w:
            extra.append(f"remediação: {w['remediation']['decisions']}")
        lines.append(f"| {name} | {_pct(w.get('detection_rate'))} | {w.get('mttd_s_mean', '-')} | "
                     f"{_pct(w.get('rca_top1'))} | {_pct(w.get('rca_top3'))} | {_pct(e.get('rca_top1'))} | "
                     f"{_pct(b.get('detection_rate'))} / {_pct(b.get('rca_top1'))} | {_pct(w.get('temporal_baseline_top1'))} | "
                     f"{w['false_declarations']} / {e['false_declarations']} / {b['false_declarations']} | {'; '.join(extra)} |")
    t, te, tb = inc["totals"]["watch"], inc["totals"]["watch_effect"], inc["totals"]["static_baseline"]
    lines += ["", "| Totais (cenários com incidente) | Regra da VPS | Regra + piso de efeito | Base estática |", "|---|---|---|---|"]
    for label, key in (("Detecção", "detection_rate"), ("RCA top-1", "rca_top1"), ("RCA top-3", "rca_top3"),
                       ("1ª anomalia top-1", "temporal_baseline_top1"), ("Execuções com declaração falsa", "false_incident_rate"),
                       ("Incidente falso no cenário estável", "quiet_false_incident_rate")):
        lines.append(f"| {label} | {_pct(t.get(key))} | {_pct(te.get(key))} | {_pct(tb.get(key))} |")
    lines.append(f"| MTTD médio (s) | {t['mttd_s_mean']} | {te['mttd_s_mean']} | {tb['mttd_s_mean']} |")
    lines.append(f"| Declarações falsas | {t['false_declarations']} | {te['false_declarations']} | {tb['false_declarations']} |")
    lines += ["", f"Com a semântica crua da regra (qualquer alarme mantido por {TAIL} pontos abre incidente), o cenário "
              f"estável abriu incidente falso em {_pct(t['quiet_false_incident_rate_raw_tail'])} das execuções: um pico "
              "benigno de um ponto em latência ou erros dispara EWMA e MAD juntos, e a cauda de 5 pontos o mantém. "
              "`vps_watch.analyse` passa ao RCA todo sinal anômalo na cauda, sem persistência; neste catálogo isso "
              "contaminava os inícios e derrubava o RCA, por isso o estudo exige a persistência também para os inícios.", "",
              "## D. Calibração do RCA", ""]
    cal = inc["rca_calibration"]["watch"]
    lines += ["Regra da VPS:", "", "| Faixa de confiança da 1ª hipótese | n | top-1 |", "|---|---|---|"]
    lines += [f"| {k} | {v['n']} | {_pct(v['top1'])} |" for k, v in cal["top1_by_confidence"].items()]
    lines += [f"| marcadas \"hipóteses próximas\" | {cal['top1_when_flagged_close']['n']} | "
              f"{_pct(cal['top1_when_flagged_close']['top1'])} |",
              f"| sem a marca | {cal['top1_when_not_close']['n']} | {_pct(cal['top1_when_not_close']['top1'])} |", "",
              "## C. Previsão de saturação e capacidade", "",
              f"{len(fc['families'])} famílias × {fc['seeds']} sementes, horizonte de {fc['horizon_steps']} passos. "
              f"Resíduos do intervalo vêm só das origens {fc['split']['calibration_origins']}; o teste usa as origens "
              f"{fc['split']['test_origins']} (sem vazamento: {fc['split']['no_leakage']}). É avaliação retrospectiva "
              "com origem móvel, não previsão prospectiva.", "",
              "| Família | " + " | ".join(f"MASE {m}" for m in fc["models"]) + " | Melhor | Cobertura 90 % do melhor |",
              "|---|" + "---|" * (len(fc["models"]) + 2)]
    for name, row in fc["accuracy"].items():
        best = row["best_by_mase"]
        lines.append(f"| {name} | " + " | ".join(str(row[m]["mase"]) for m in fc["models"]) +
                     f" | `{best}` | {_pct(row[best]['coverage90'])} |")
    lines += ["", "| Antecedência da saturação | Origens com cruzamento no horizonte | Aviso a tempo | Erro mediano (passos) | "
              "Aviso falso |", "|---|---|---|---|---|"]
    for model, row in fc["saturation_lead"].items():
        lines.append(f"| `{model}` | {row['origins_with_crossing_in_horizon']} | {_pct(row['warned_in_time_rate'])} | "
                     f"{row['median_abs_error_steps']} | {_pct(row['false_warning_rate'])} de {row['false_warning_origins']} |")
    lines += ["", "| Réplicas para a próxima hora | Exato | Abaixo do necessário | Acima |", "|---|---|---|---|"]
    for model, row in fc["replicas_next_hour"].items():
        lines.append(f"| `{model}` | {_pct(row['exact'])} | {_pct(row['under_provisioned'])} | {_pct(row['over_provisioned'])} |")
    lines += ["", "## E. Evidências reais e locais", "", "### Simulados de indisponibilidade na VPS Oracle", ""]
    for drill in r["drills"]["drills"]:
        lines.append(f"- `{drill['run_id']}` · {drill.get('status')} · artefato verificado: {drill['verified']} · "
                     f"tempos após o `docker stop` (s): {drill.get('after_stop_s')}")
    for drill in r["drills"]["drills"]:
        if drill.get("decomposition"):
            d = drill["decomposition"]
            lines += ["", f"Valores preservados do registro: {r['drills']['preserved_measured_drill']} (t=0 no início do "
                      "comando, 11,6 s antes da parada). O Prometheus viu a queda "
                      f"{d['prometheus_before_aiops_s']} s antes do AIOps. A regra `Cloud360ShowcaseDown` tem "
                      f"`for: {d['rule_for_s'] // 60}m`; o intervalo de {d['gap_aiops_to_firing_s']} s entre o AIOps e o "
                      f"disparo é explicado em {_pct(d['share_of_gap_explained_by_for'])} pela persistência da regra "
                      f"(pendente observado {d['pending_observed_to_firing_s']} s antes do disparo; amostragem do simulado "
                      f"a cada {d['drill_poll_interval_s']} s). {d['reading']}."]
    le = r["local_evidence"]
    lines += ["", "### Remediação, autocorreção, rollback e failover locais", "",
              "| Grupo | Verificações aprovadas | Taxa |", "|---|---|---|"]
    for name, group in le["groups"].items():
        lines.append(f"| {name} | {group['pass']}/{group['total']} | {_pct(group['success_rate'])} |")
    lines += ["", f"Execuções lidas: {len(le['runs'])}; rejeitadas por hash: {len(le['rejected_unverified'])}.", "",
              "### Regra da VPS", "", f"Queda sintética passada por `vps_watch.analyse`: decisões {r['vps_watch_check']['decision_outcomes']}, "
              f"nenhuma execução ({not r['vps_watch_check']['executed']}); disco plano em 26 %: "
              f"{r['vps_watch_check']['flat_disk_state']}.", "", "## Métricas não medidas", ""]
    lines += [f"- **{k}**: {v}" for k, v in r["not_measured"].items()]
    lines += ["", "## Achados", ""]
    lines += [f"- {item}" for item in artifact["findings"]] or ["- nenhum"]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--floor-seeds", type=int, default=10)
    parser.add_argument("--incident-seeds", type=int, default=10)
    parser.add_argument("--forecast-seeds", type=int, default=10)
    parser.add_argument("--no-ml", action="store_true")
    parser.add_argument("--markdown")
    args = parser.parse_args()
    for value in (args.floor_seeds, args.incident_seeds, args.forecast_seeds):
        if not 1 <= value <= 50:
            parser.error("seeds must be within 1..50")
    artifact = run(args.floor_seeds, args.incident_seeds, args.forecast_seeds, not args.no_ml, True, args.markdown)
    print(json.dumps({k: artifact.get(k) for k in ("run_id", "status", "artifact", "sha256", "checks", "findings")},
                     indent=2, ensure_ascii=False))
    return 0 if artifact["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
