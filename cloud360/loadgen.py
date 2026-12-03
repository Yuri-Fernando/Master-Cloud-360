"""Closed-model load generator for loopback Cloud 360 workloads, with safety stops.

Virtual users (VUs) loop request -> response -> think time. Results are summarised per
step (load vs latency/error curves). Each step is checked with Little's Law in its
interactive form, N = X * (R + Z): if the effective concurrency X*(R+Z) drifts from the
configured VUs, the generator itself (not the target) limited the step and that step must
not be read as server capacity. Python threads share a GIL, so at high VU counts the
measured R includes client scheduling; use the k6 profile for high-concurrency latency.
"""

import argparse
from http.client import HTTPConnection, HTTPException
import json
import random
from statistics import mean
from threading import Event, Lock, Thread
from time import perf_counter, sleep

TARGET_HOSTS = ("127.0.0.1", "localhost")
TENANT_MIX = (("tenant-small", 0.6), ("tenant-medium", 0.3), ("tenant-large", 0.1))
LOCAL_VU_CAP = 200
PROFILES = {
    "smoke": [(1, 10)],
    "baseline": [(5, 30)],
    "average": [(10, 60)],
    "stress": [(10, 20), (25, 20), (50, 20), (25, 20)],
    "spike": [(5, 15), (60, 15), (5, 15)],
    "breakpoint": [(5, 15), (10, 15), (20, 15), (40, 15), (80, 15), (120, 15), (160, 15), (200, 15)],
    "soak": [(10, 300)],
}


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    rank = q / 100 * (len(ordered) - 1)
    low, high = int(rank), min(int(rank) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def synthetic_record(rng):
    return {"debt_ratio": round(rng.uniform(0.05, 1.2), 3), "delinquencies": rng.choice((0, 0, 0, 1, 2, 4)),
            "utilization": round(rng.uniform(0.0, 1.0), 3), "income_k": round(rng.uniform(15, 400), 1),
            "tenure_years": round(rng.uniform(0, 30), 1)}


def pick_tenant(rng):
    roll, total = rng.random(), 0.0
    for tenant, weight in TENANT_MIX:
        total += weight
        if roll < total:
            return tenant
    return TENANT_MIX[-1][0]


class Run:
    def __init__(self, host, port, steps, think_s=0.0, timeout_s=5.0, seed=7,
                 stop_error_rate=0.25, stop_p95_s=3.0, window_s=5.0):
        if host not in TARGET_HOSTS:
            raise ValueError("load tests are limited to loopback targets")
        if not steps or any(not (1 <= vus <= LOCAL_VU_CAP and 1 <= seconds <= 3600) for vus, seconds in steps):
            raise ValueError(f"steps need 1..{LOCAL_VU_CAP} VUs and 1..3600 s")
        self.host, self.port, self.steps = host, port, list(steps)
        self.think_s, self.timeout_s, self.seed = think_s, timeout_s, seed
        self.stop_error_rate, self.stop_p95_s, self.window_s = stop_error_rate, stop_p95_s, window_s
        self.samples, self.lock, self.stop = [], Lock(), Event()
        self.started = None
        self.stop_reason = None

    def boundaries(self):
        edges, elapsed = [], 0.0
        for vus, seconds in self.steps:
            edges.append((elapsed, elapsed + seconds, vus))
            elapsed += seconds
        return edges

    def target_vus(self, t):
        for start, end, vus in self.boundaries():
            if start <= t < end:
                return vus
        return 0

    def user(self, index):
        rng = random.Random(self.seed * 1000 + index)
        connection = None
        while not self.stop.is_set():
            t = perf_counter() - self.started
            if index >= self.target_vus(t):
                if t >= self.boundaries()[-1][1]:
                    break
                sleep(0.05)
                continue
            body = json.dumps({"records": [synthetic_record(rng)]})
            headers = {"Content-Type": "application/json", "X-Tenant-Id": pick_tenant(rng),
                       "X-Correlation-Id": f"load-{index:04d}-{rng.getrandbits(32):08x}"}
            began = perf_counter()
            try:
                if connection is None:
                    connection = HTTPConnection(self.host, self.port, timeout=self.timeout_s)
                connection.request("POST", "/v1/predict", body, headers)
                response = connection.getresponse()
                response.read()
                status = response.status
            except (OSError, HTTPException):
                status = 0
                if connection is not None:
                    connection.close()
                connection = None
            ended = perf_counter()
            with self.lock:
                self.samples.append((ended - self.started, ended - began, status))
            if self.think_s:
                sleep(self.think_s)
        if connection is not None:
            connection.close()

    def guard(self):
        """Stop the run when recent windows exceed the local safety limits."""
        total = self.boundaries()[-1][1]
        while not self.stop.wait(1.0):
            now = perf_counter() - self.started
            if now >= total + self.timeout_s:
                return
            with self.lock:
                recent = [row for row in self.samples if row[0] >= now - self.window_s]
            if len(recent) < 20:
                continue
            errors = sum(1 for row in recent if row[2] == 0 or row[2] >= 500) / len(recent)
            p95 = percentile([row[1] for row in recent], 95)
            if errors > self.stop_error_rate:
                self.stop_reason = f"error_rate {errors:.2%} > {self.stop_error_rate:.0%}"
            elif p95 > self.stop_p95_s:
                self.stop_reason = f"p95 {p95:.3f}s > {self.stop_p95_s}s"
            if self.stop_reason:
                self.stop.set()

    def execute(self):
        self.started = perf_counter()
        threads = [Thread(target=self.user, args=(index,), daemon=True)
                   for index in range(max(vus for vus, _ in self.steps))]
        guard = Thread(target=self.guard, daemon=True)
        for thread in threads:
            thread.start()
        guard.start()
        for thread in threads:
            thread.join()
        self.stop.set()
        guard.join()
        duration = perf_counter() - self.started
        return summarise(self.samples, self.boundaries(), duration, self.stop_reason, self.think_s)


def stats(rows, seconds):
    latencies = [row[1] for row in rows]
    codes = {}
    for row in rows:
        codes[str(row[2])] = codes.get(str(row[2]), 0) + 1
    failures = sum(count for code, count in codes.items() if code == "0" or code >= "500")
    return {
        "requests": len(rows), "rps": round(len(rows) / seconds, 2) if seconds else None,
        "error_rate": round(failures / len(rows), 4) if rows else None,
        "p50_ms": _ms(percentile(latencies, 50)), "p90_ms": _ms(percentile(latencies, 90)),
        "p95_ms": _ms(percentile(latencies, 95)), "p99_ms": _ms(percentile(latencies, 99)),
        "mean_ms": _ms(mean(latencies)) if latencies else None, "codes": dict(sorted(codes.items())),
    }


def _ms(value):
    return None if value is None else round(value * 1000, 2)


def summarise(samples, boundaries, duration, stop_reason, think_s=0.0, tolerance=0.10):
    overall = stats(samples, duration)
    steps = []
    for start, end, vus in boundaries:
        rows = [row for row in samples if start <= row[0] < end]
        if rows:
            row = {"vus": vus, "start_s": start, "end_s": end, **stats(rows, end - start)}
            effective = row["rps"] * (row["mean_ms"] / 1000 + think_s)
            row["little_n_effective"] = round(effective, 3)
            row["little_ratio"] = round(effective / vus, 4)
            row["generator_bound"] = abs(effective / vus - 1) > tolerance
            steps.append(row)
    valid = [row for row in steps if not row["generator_bound"]]
    return {"duration_s": round(duration, 2), "overall": overall, "steps": steps,
            "little_law": {"form": "N = X * (R + Z)", "tolerance": tolerance, "think_s": think_s,
                           "steps_consistent": len(valid), "steps_total": len(steps),
                           "max_relative_gap": round(max((abs(row["little_ratio"] - 1) for row in steps),
                                                         default=0.0), 4)},
            "stopped_early": stop_reason is not None, "stop_reason": stop_reason,
            "saturation": saturation_point(valid)}


def saturation_point(steps, error_limit=0.01, latency_factor=3.0):
    """First step where errors pass 1% or p95 exceeds 3x the first step's p95 (empirical knee)."""
    if not steps or steps[0]["p95_ms"] is None:
        return None
    reference = steps[0]["p95_ms"]
    best = None
    for step in steps:
        if step["error_rate"] > error_limit or (step["p95_ms"] or 0) > latency_factor * max(reference, 1.0):
            return {"vus": step["vus"], "reason": "errors" if step["error_rate"] > error_limit else "latency",
                    "last_healthy": best}
        best = {"vus": step["vus"], "rps": step["rps"], "p95_ms": step["p95_ms"]}
    return {"vus": None, "reason": "not_reached", "last_healthy": best}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--host", default="127.0.0.1", choices=TARGET_HOSTS)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="smoke")
    parser.add_argument("--scale", type=float, default=1.0, help="multiply step durations (e.g. 0.5 for CI)")
    parser.add_argument("--think", type=float, default=0.0)
    args = parser.parse_args()
    if not 0.05 <= args.scale <= 4:
        parser.error("scale must be within 0.05..4")
    steps = [(vus, max(1, round(seconds * args.scale))) for vus, seconds in PROFILES[args.profile]]
    result = Run(args.host, args.port, steps, think_s=args.think).execute()
    print(json.dumps({"profile": args.profile, "steps_plan": steps, **result}, indent=2))


if __name__ == "__main__":
    main()
