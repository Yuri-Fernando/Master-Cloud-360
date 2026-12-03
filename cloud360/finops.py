"""FinOps model for the Cloud 360 lab (PR-26): measured local usage -> hypothetical commercial cost.

Two numbers are always kept apart:

* **billed cost**: what was actually charged. The lab runs on this machine, so it is 0, in every row.
* **hypothetical list cost**: what the same measured usage would cost at the public list prices in
  ``cloud360/labs/finops/ratecard.json``. It is an estimate for comparing architectures, never a bill.

The model is pure arithmetic over a usage record; it makes no network call and reads no account.
"""

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RATECARD = ROOT / "cloud360/labs/finops/ratecard.json"
HOURS_PER_MONTH = 730
SECONDS_PER_MONTH = HOURS_PER_MONTH * 3600
TARGET_UTILISATION = 0.6  # right-sizing headroom: size so the measured load uses 60 % of the vCPU
MEMORY_HEADROOM = 1.25
MIN_TASKS = 2  # two tasks so one can fail or be replaced without an outage
BASELINE = {"tasks": 3, "vcpu": 1.0, "gb": 2.0}  # one task per lab replica, a common default size
# Fargate task sizes (vCPU, memory GB) up to 2 vCPU
FARGATE_SIZES = ([(0.25, gb) for gb in (0.5, 1, 2)] + [(0.5, gb) for gb in (1, 2, 3, 4)]
                 + [(1.0, gb) for gb in range(2, 9)] + [(2.0, gb) for gb in range(4, 17)])
REQUIRED_ITEMS = ("lambda_request", "lambda_gb_second", "fargate_vcpu_hour", "fargate_gb_hour")


def load_ratecard(path=RATECARD):
    card = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_ratecard(card)
    return card


def validate_ratecard(card):
    if card.get("status") != "HYPOTHETICAL_PUBLIC_LIST_PRICE" or card.get("currency") != "USD":
        raise ValueError("ratecard must be labelled as hypothetical public list prices in USD")
    for name in REQUIRED_ITEMS:
        item = card["items"].get(name) or {}
        if not (isinstance(item.get("unit_price"), (int, float)) and item["unit_price"] > 0
                and str(item.get("source_url", "")).startswith("https://aws.amazon.com/")):
            raise ValueError(f"ratecard item {name} needs a positive price and an official source URL")
    return True


def price(card, name):
    return card["items"][name]["unit_price"]


def lambda_memory_mb(peak_rss_mb):
    return max(128, math.ceil(peak_rss_mb * MEMORY_HEADROOM / 64) * 64)


def lambda_month(card, requests, billed_ms, memory_mb):
    gb_seconds = requests * math.ceil(billed_ms) / 1000 * memory_mb / 1024
    lines = {"lambda_request": requests, "lambda_gb_second": gb_seconds}
    return {"cost": sum(price(card, k) * v for k, v in lines.items()), "quantities": lines,
            "billed_ms": math.ceil(billed_ms), "memory_mb": memory_mb}


def fargate_month(card, tasks, vcpu, gb, hours=HOURS_PER_MONTH):
    lines = {"fargate_vcpu_hour": tasks * vcpu * hours, "fargate_gb_hour": tasks * gb * hours}
    return {"cost": sum(price(card, k) * v for k, v in lines.items()), "quantities": lines,
            "tasks": tasks, "vcpu": vcpu, "gb": gb}


def right_size(card, cores, peak_rss_mb):
    """Cheapest Fargate layout that keeps the measured cores at or under the target utilisation."""
    need_gb = peak_rss_mb * MEMORY_HEADROOM / 1024
    options = []
    for vcpu, gb in FARGATE_SIZES:
        if gb < need_gb:
            continue
        tasks = max(MIN_TASKS, math.ceil(cores / (vcpu * TARGET_UTILISATION)))
        options.append((fargate_month(card, tasks, vcpu, gb)["cost"], tasks, vcpu, gb))
    cost, tasks, vcpu, gb = min(options)
    return fargate_month(card, tasks, vcpu, gb)


def breakeven_rps(card, billed_ms, memory_mb, monthly_fixed):
    """Steady request rate at which Lambda costs the same as an always-on layout of ``monthly_fixed``."""
    per_request = lambda_month(card, 1, billed_ms, memory_mb)["cost"]
    return monthly_fixed / per_request / SECONDS_PER_MONTH


def estimate(card, usage):
    """``usage`` is the measured record of the proof; returns the cost report (all USD, hypothetical)."""
    load, idle = usage["load"], usage["idle"]
    by_tenant = load["requests_by_tenant"]
    requests = sum(by_tenant.values())
    rps = requests / load["seconds"]
    cores = sum(load["cpu_seconds_by_replica"].values()) / load["seconds"]
    idle_cores = sum(idle["cpu_seconds_by_replica"].values()) / idle["seconds"]
    peak_rss = max(load["peak_rss_mb_by_replica"].values())
    monthly_requests = rps * SECONDS_PER_MONTH
    memory_mb = lambda_memory_mb(peak_rss)
    billed_ms = load["billed_ms"]

    baseline = fargate_month(card, **BASELINE)
    sized = right_size(card, cores, peak_rss)
    serverless = lambda_month(card, monthly_requests, billed_ms, memory_mb)
    allocated = BASELINE["tasks"] * BASELINE["vcpu"]
    utilisation = cores / allocated
    architectures = {"fargate_baseline": baseline, "fargate_right_sized": sized, "lambda": serverless}
    for row in architectures.values():
        row["cost_per_million_inferences"] = row["cost"] / monthly_requests * 1_000_000
    tenants = {}
    for tenant, count in sorted(by_tenant.items()):
        share = count / requests
        tenants[tenant] = {"requests": count, "share": round(share, 4),
                           **{name: round(row["cost"] * share, 4) for name, row in architectures.items()}}
    return {
        "basis": "hypothetical public list prices; billed cost is 0",
        "measured": {"requests": requests, "rps": round(rps, 2), "cores_under_load": round(cores, 4),
                     "cores_idle": round(idle_cores, 4), "peak_rss_mb": round(peak_rss, 1),
                     "billed_ms": math.ceil(billed_ms)},
        "projection": {"assumption": "the measured rate sustained 24 hours a day for 730 hours",
                       "monthly_requests": round(monthly_requests)},
        "architectures": {name: {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()
                                 if k != "quantities"} | {"quantities": {k: round(v, 3) for k, v in
                                                                         row["quantities"].items()}}
                          for name, row in architectures.items()},
        "tenants": tenants,
        "waste": {"baseline_cpu_utilisation": round(utilisation, 4),
                  "baseline_unused_capacity_cost": round(baseline["cost"] * (1 - utilisation), 4),
                  "idle_cpu_utilisation": round(idle_cores / allocated, 4),
                  "right_sizing_saving": round(baseline["cost"] - sized["cost"], 4)},
        "breakeven_rps_vs_right_sized": round(breakeven_rps(card, billed_ms, memory_mb, sized["cost"]), 2),
    }


def focus_rows(card, report, period_start, period_end):
    """FOCUS-aligned rows (a subset of the FinOps Open Cost and Usage Spec columns), one per line item."""
    rows = []
    for architecture, row in report["architectures"].items():
        for item, quantity in row["quantities"].items():
            unit_price = price(card, item)
            rows.append({
                "ProviderName": "AWS (hypothetical)", "ServiceName": card["items"][item]["service"],
                "ChargeCategory": "Usage", "ChargePeriodStart": period_start, "ChargePeriodEnd": period_end,
                "ConsumedQuantity": quantity, "ConsumedUnit": card["items"][item]["unit"],
                "ListUnitPrice": unit_price, "ListCost": round(quantity * unit_price, 4),
                "BilledCost": 0.0, "EffectiveCost": 0.0, "BillingCurrency": card["currency"],
                "RegionId": card["region"],
                "Tags": {"architecture": architecture, "x_cost_basis": "hypothetical_list_price",
                         "x_source_url": card["items"][item]["source_url"]}})
    return rows
