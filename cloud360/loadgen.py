"""Closed-model load generator for loopback Cloud 360 workloads, with safety stops.

Virtual users (VUs) loop request -> response -> think time. Results are summarised per
step (load vs latency/error curves) and checked against Little's Law (L = lambda * W),
where L is the mean number of in-flight requests measured by the generator.
"""

import argparse
from http.client import HTTPConnection, HTTPException
import json
import random
from statistics import mean
from threading import Event, Lock, Thread
from time import monotonic, sleep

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
        self.inflight, self.inflight_area, self.last_change = 0, 0.0, None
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

    def track(self, delta):
        now = monotonic()
        with self.lock:
            self.inflight_area += self.inflight * (now - self.last_change)
            self.inflight += delta
            self.last_change = now

    def user(self, index):
        rng = random.Random(self.seed * 1000 + index)
        connection = None
        while not self.stop.is_set():
            t = monotonic() - self.started
            if index >= self.target_vus(t):
                if t >= self.boundaries()[-1][1]:
                    break
                sleep(0.05)
                continue
            body = json.dumps({"records": [synthetic_record(rng)]})
            headers = {"Content-Type": "application/json", "X-Tenant-Id": pick_tenant(rng),
                       "X-Correlation-Id": f"load-{index:04d}-{rng.getrandbits(32):08x}"}
            began = monotonic()
            self.track(+1)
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
            finally:
                self.track(-1)
            ended = monotonic()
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
            now = monotonic() - self.started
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
        self.started = self.last_change = monotonic()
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
        duration = monotonic() - self.started
        self.track(0)
        return summarise(self.samples, self.boundaries(), duration, self.inflight_area / duration, self.stop_reason)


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


def summarise(samples, boundaries, duration, mean_inflight, stop_reason):
    overall = stats(samples, duration)
    steps = []
    for start, end, vus in boundaries:
        rows = [row for row in samples if start <= row[0] < end]
        if rows:
            steps.append({"vus": vus, "start_s": start, "end_s": end, **stats(rows, end - start)})
    throughput = overall["requests"] / duration if duration else 0.0
    mean_w = overall["mean_ms"] / 1000 if overall["mean_ms"] is not None else 0.0
    little = throughput * mean_w
    return {"duration_s": round(duration, 2), "overall": overall, "steps": steps,
            "little_law": {"lambda_rps": round(throughput, 3), "w_mean_s": round(mean_w, 5),
                           "l_predicted": round(little, 3), "l_measured": round(mean_inflight, 3),
                           "relative_gap": round(abs(little - mean_inflight) / mean_inflight, 4)
                           if mean_inflight else None},
            "stopped_early": stop_reason is not None, "stop_reason": stop_reason,
            "saturation": saturation_point(steps)}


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
