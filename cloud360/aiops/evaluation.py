"""Reproducible AIOps evaluation on synthetic incidents with known ground truth.

Compares traditional monitoring (static threshold) with statistical, online and ML
detectors; temporal-only RCA with graph+temporal RCA; and forecasting models with the
naive baseline. Results describe synthetic scenarios only and are not production claims.
"""

import argparse
import json
from math import pi, sin
import random

from cloud360.aiops import detectors, forecast, rca

GRAPH = {"gateway": ["credit-workload"], "credit-workload": ["feature-store", "postgres"],
         "feature-store": [], "postgres": []}
CALLERS = {"credit-workload": ["gateway"], "feature-store": ["credit-workload", "gateway"],
           "postgres": ["credit-workload", "gateway"], "gateway": []}
BASE_LATENCY = {"gateway": 0.040, "credit-workload": 0.030, "feature-store": 0.008, "postgres": 0.006}
STEP_S = 10
LENGTH = 720
SEASON = 144


def scenario(seed):
    rng = random.Random(seed)
    root = rng.choice(sorted(GRAPH))
    onset = rng.randint(LENGTH // 3, LENGTH - 120)
    duration = rng.randint(20, 60)
    severity = rng.uniform(3.0, 6.0)
    series, windows = {}, {}
    affected = [root, *CALLERS[root]]
    for service, base in BASE_LATENCY.items():
        values = []
        for t in range(LENGTH):
            seasonal = 1 + 0.25 * sin(2 * pi * t / SEASON)
            values.append(max(0.001, base * seasonal * rng.lognormvariate(0, 0.08)))
        for _ in range(3):  # benign one-point spikes that should not page anyone
            values[rng.randrange(LENGTH)] *= rng.uniform(1.6, 2.2)
        if service in affected:
            lag = 0 if service == root else rng.randint(0, 2)  # synchronous calls surface in the same scrape
            start = onset + lag
            for t in range(start, min(LENGTH, onset + duration)):
                values[t] += BASE_LATENCY[root] * severity
            windows[service] = (start, onset + duration)
        series[service] = values
    changes = []
    if rng.random() < 0.6:
        changes.append({"service": root, "at": (onset - rng.randint(3, 30)) * STEP_S, "kind": "deployment"})
    if rng.random() < 0.3:
        decoy = rng.choice([name for name in GRAPH if name != root])
        changes.append({"service": decoy, "at": (onset - rng.randint(3, 50)) * STEP_S, "kind": "config_change"})
    return {"seed": seed, "root": root, "onset": onset, "duration": duration, "series": series,
            "windows": windows, "changes": changes}


def confusion(flags, window):
    truth = [window is not None and window[0] <= t < window[1] for t in range(len(flags))]
    tp = sum(f and y for f, y in zip(flags, truth))
    fp = sum(f and not y for f, y in zip(flags, truth))
    fn = sum((not f) and y for f, y in zip(flags, truth))
    tn = len(flags) - tp - fp - fn
    first = next((t for t in range(*window) if flags[t]), None) if window else None
    return tp, fp, fn, tn, (first - window[0]) if first is not None else None


def detection_scores(cases):
    totals = {}
    for case in cases:
        for service, values in case["series"].items():
            limit = BASE_LATENCY[service] * 2.5
            for name, flags in detectors.run_all(values, limit).items():
                row = totals.setdefault(name, {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "delays": [],
                                               "incidents": 0, "detected": 0})
                tp, fp, fn, tn, delay = confusion(flags, case["windows"].get(service))
                row["tp"] += tp
                row["fp"] += fp
                row["fn"] += fn
                row["tn"] += tn
                if service in case["windows"]:
                    row["incidents"] += 1
                    if delay is not None:
                        row["detected"] += 1
                        row["delays"].append(delay)
    report = {}
    for name, row in totals.items():
        precision = row["tp"] / (row["tp"] + row["fp"]) if row["tp"] + row["fp"] else 0.0
        recall = row["tp"] / (row["tp"] + row["fn"]) if row["tp"] + row["fn"] else 0.0
        report[name] = {
            "family": detectors.DETECTORS[name],
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
            "false_positive_rate": round(row["fp"] / (row["fp"] + row["tn"]), 5) if row["fp"] + row["tn"] else 0.0,
            "incident_detection_rate": round(row["detected"] / row["incidents"], 4) if row["incidents"] else None,
            "mttd_s": round(STEP_S * sum(row["delays"]) / len(row["delays"]), 1) if row["delays"] else None,
        }
    return report


def onsets_from(case, detector="mad"):
    result = {}
    for service, values in case["series"].items():
        flags = getattr(detectors, detector)(values)
        hits = [t for t in range(case["onset"] - 5, LENGTH) if flags[t]]
        if hits:
            result[service] = hits[0] * STEP_S
    return result


def rca_scores(cases, detector="mad"):
    graph_hits = {1: 0, 3: 0}
    temporal_hits = {1: 0, 3: 0}
    evaluated = 0
    for case in cases:
        onsets = onsets_from(case, detector)
        if not onsets:
            continue
        evaluated += 1
        result = rca.rank(GRAPH, onsets, case["changes"])
        temporal = sorted(onsets, key=lambda service: (onsets[service], service))
        for k in (1, 3):
            graph_hits[k] += rca.top_k_hit(result, case["root"], k)
            temporal_hits[k] += case["root"] in temporal[:k]
    return {"evaluated": evaluated, "onset_detector": detector,
            "graph_temporal": {f"top{k}": round(v / evaluated, 4) for k, v in graph_hits.items()} if evaluated else {},
            "temporal_only_baseline": {f"top{k}": round(v / evaluated, 4) for k, v in temporal_hits.items()}
            if evaluated else {}}


def capacity_series(seed, length=480, season=48):
    rng = random.Random(seed)
    return [min(1.0, 0.35 + 0.0012 * t + 0.08 * sin(2 * pi * t / season) + rng.gauss(0, 0.02))
            for t in range(length)]


def forecast_scores(seeds, season=48, limit=0.85):
    rows, leads = {}, []
    for seed in seeds:
        series = capacity_series(seed, season=season)
        comparison = forecast.compare(series[:360], horizon=6, season=season)
        for name, metrics in comparison["models"].items():
            rows.setdefault(name, []).append(metrics["mase"])
        crossing = next((t for t, value in enumerate(series) if value >= limit), None)
        origin = 300
        if crossing is None or crossing <= origin:
            continue
        for model in ("linear_trend", "holt"):
            prediction = forecast.time_to_threshold(series[:origin], limit, horizon=180, model=model,
                                                    residuals=comparison["residuals"], season=season)
            upper = prediction["steps_upper_bound"]
            leads.append({"model": model, "actual_steps": crossing - origin, "predicted_upper_steps": upper,
                          "predicted_point_steps": prediction["steps_point"],
                          "warning_in_time": upper is not None and upper <= crossing - origin})
    mean_mase = {name: round(sum(values) / len(values), 4) for name, values in rows.items()}
    in_time = {model: [row["warning_in_time"] for row in leads if row["model"] == model]
               for model in ("linear_trend", "holt")}
    return {"mean_mase": mean_mase, "best": min(mean_mase, key=mean_mase.get),
            "beats_naive": min(mean_mase.values()) < mean_mase["naive"],
            "saturation_warning_in_time_rate": {model: round(sum(rows_) / len(rows_), 3) if rows_ else None
                                                for model, rows_ in in_time.items()},
            "saturation_lead": leads}


def evaluate(seeds=range(1, 41)):
    cases = [scenario(seed) for seed in seeds]
    detection = detection_scores(cases)
    best = max(detection, key=lambda name: detection[name]["f1"])
    traditional = detection["static_threshold"]
    return {
        "scope": "synthetic scenarios; no production data",
        "scenarios": len(cases), "step_s": STEP_S, "points_per_series": LENGTH,
        "detection": detection,
        "best_detector": best,
        "improves_on_traditional": detection[best]["f1"] > traditional["f1"],
        "rca": rca_scores(cases),
        "forecast": forecast_scores(list(seeds)[:10]),
        "ml_available": "isolation_forest" in detection,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=40)
    args = parser.parse_args()
    if not 5 <= args.scenarios <= 500:
        parser.error("scenarios must be within 5..500")
    print(json.dumps(evaluate(range(1, args.scenarios + 1)), indent=2))


if __name__ == "__main__":
    main()
