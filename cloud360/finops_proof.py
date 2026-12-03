"""PR-26 · FinOps: measured local usage priced at hypothetical public list prices.

Reuses the PR-22/PR-23 runtime (three workload replicas, HAProxy with per-tenant quotas, k6).

1. idle phase: the replicas run with no traffic; their CPU is measured (what an always-on layout
   pays for doing nothing);
2. load phase: three tenants send fixed request rates, under their quotas, at the same time; CPU
   seconds and peak memory of every replica are read with psutil, requests per tenant from the
   replicas' own metrics, latency from k6;
3. the usage record goes through ``cloud360.finops``: Lambda, Fargate at a default size and
   Fargate right-sized, cost per tenant and per 1,000 inferences, unused capacity and the request
   rate at which Lambda stops being cheaper. Rows follow FOCUS column names, with BilledCost = 0.

py -3.10 -B -m cloud360.finops_proof
"""

from datetime import datetime, timezone
import sys
from threading import Event, Thread
from time import monotonic, sleep

import psutil

from cloud360 import finops, lb_proof as lb, tenant_proof

EVIDENCE = lb.ROOT / "_private/cloud360/evidence/pr26"
RATES = {"tenant-small": 30, "tenant-medium": 90, "tenant-large": 240}  # all under the PR-23 quotas
LOAD_S, IDLE_S = 30, 20


class FinOpsProof(lb.Proof):
    evidence = EVIDENCE
    prefix = "cloud360-pr26-finops"
    scope = ("loopback; three workload replicas behind HAProxy with per-tenant quotas, k6 in containers, "
             "synthetic tenants; usage priced at hypothetical public list prices, billed cost 0")

    def __init__(self):
        super().__init__(duration=LOAD_S, vus=20)

    def usage(self):
        return {name: psutil.Process(process.pid) for name, process in self.processes.items()}

    @staticmethod
    def cpu(processes):
        return {name: sum(proc.cpu_times()[:2]) for name, proc in processes.items()}

    def scenarios(self):
        card = finops.load_ratecard()
        self.check("ratecard_labelled_hypothetical_with_sources", finops.validate_ratecard(card),
                   items=sorted(card["items"]), retrieved=card["retrieved"])
        processes = self.usage()

        sleep(3)
        before = self.cpu(processes)
        sleep(IDLE_S)
        after = self.cpu(processes)
        idle = {name: round(after[name] - before[name], 3) for name in processes}

        metered_before = tenant_proof.TenantProof.metering(self)
        peaks, stop = {name: 0.0 for name in processes}, Event()

        def sample():
            while not stop.is_set():
                for name, proc in processes.items():
                    peaks[name] = max(peaks[name], proc.memory_info().rss / 2 ** 20)
                stop.wait(0.5)

        sampler = Thread(target=sample, daemon=True)
        results, threads = {}, []
        cpu_before, started = self.cpu(processes), monotonic()
        sampler.start()
        for tenant, rate in RATES.items():
            thread = Thread(target=lambda t=tenant, r=rate: results.__setitem__(
                t, self.k6(*tenant_proof.TENANTS_FE, 40, LOAD_S, tenant=t, rate=r)))
            thread.start()
            threads.append(thread)
        for thread in threads:
            thread.join(LOAD_S + 240)
        stop.set()
        sampler.join(5)
        cpu_after, wall = self.cpu(processes), monotonic() - started
        metered_after = tenant_proof.TenantProof.metering(self)
        served = {t: int(metered_after.get(t, 0) - metered_before.get(t, 0)) for t in RATES}
        cpu_load = {name: round(cpu_after[name] - cpu_before[name], 3) for name in processes}

        self.facts["k6"] = results
        self.check("tenants_served_at_their_rates",
                   all(served[t] >= 0.9 * RATES[t] * LOAD_S and results.get(t, {}).get("failed_rate", 1) < 0.01
                       for t in RATES), served=served, rates_rps=RATES)
        usage = {"load": {"seconds": LOAD_S, "wall_seconds": round(wall, 1), "requests_by_tenant": served,
                          "cpu_seconds_by_replica": cpu_load, "peak_rss_mb_by_replica": {k: round(v, 1) for k, v in
                                                                                         peaks.items()},
                          "billed_ms": max(results[t]["p50_ms"] for t in RATES)},
                 "idle": {"seconds": IDLE_S, "cpu_seconds_by_replica": idle}}
        self.facts["usage"] = usage
        cores, idle_cores = sum(cpu_load.values()) / LOAD_S, sum(idle.values()) / IDLE_S
        self.check("cpu_and_memory_measured", cores > 0 and all(v > 0 for v in peaks.values()) and idle_cores < cores,
                   cores_under_load=round(cores, 4), cores_idle=round(idle_cores, 4),
                   peak_rss_mb=usage["load"]["peak_rss_mb_by_replica"])

        report = finops.estimate(card, usage)
        start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        rows = finops.focus_rows(card, report, start.isoformat(), "projection: 730 h")
        self.facts["report"], self.facts["focus_rows"] = report, rows
        arch = report["architectures"]
        self.check("every_row_billed_zero_and_priced_hypothetically",
                   bool(rows) and all(r["BilledCost"] == 0 and r["EffectiveCost"] == 0 and r["ListCost"] > 0
                                      and r["Tags"]["x_cost_basis"] == "hypothetical_list_price" for r in rows),
                   rows=len(rows))
        self.check("tenant_allocation_adds_up",
                   all(abs(sum(t[name] for t in report["tenants"].values()) - arch[name]["cost"]) < 0.01
                       for name in arch), tenants={t: v["share"] for t, v in report["tenants"].items()})
        self.check("right_sizing_never_costs_more",
                   arch["fargate_right_sized"]["cost"] <= arch["fargate_baseline"]["cost"]
                   and report["waste"]["baseline_cpu_utilisation"] < 1,
                   baseline=arch["fargate_baseline"]["cost"], right_sized=arch["fargate_right_sized"]["cost"],
                   layout={k: arch["fargate_right_sized"][k] for k in ("tasks", "vcpu", "gb")},
                   waste=report["waste"])
        breakeven = report["breakeven_rps_vs_right_sized"]
        at_breakeven = finops.lambda_month(card, breakeven * finops.SECONDS_PER_MONTH, report["measured"]["billed_ms"],
                                           arch["lambda"]["memory_mb"])["cost"]
        self.check("breakeven_rate_is_consistent",
                   abs(at_breakeven - arch["fargate_right_sized"]["cost"]) <= 0.01 * arch["fargate_right_sized"]["cost"],
                   breakeven_rps=breakeven, measured_rps=report["measured"]["rps"])
        self.check("cost_per_inference_reported", all(arch[n]["cost_per_million_inferences"] > 0 for n in arch),
                   per_million={n: arch[n]["cost_per_million_inferences"] for n in arch})
        sdks = sorted(name for name in sys.modules
                      if name.split(".")[0] in ("boto3", "botocore", "azure", "oci") or name.startswith("google.cloud"))
        self.check("no_cloud_sdk_loaded", not sdks, loaded=sdks)


if __name__ == "__main__":
    raise SystemExit(0 if FinOpsProof().execute()["status"] == "PASS" else 1)
