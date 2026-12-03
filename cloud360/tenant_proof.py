"""PR-23 · multi-tenant lab: per-tenant quotas at the balancer, noisy neighbour and metering.

Reuses the PR-22 runtime (three workload replicas, HAProxy, k6). The ``tenants`` front end
(127.0.0.1:18091) admits only known tenants and holds each plan to its request-rate quota; the
``web`` front end (18090) has no quota and is the "before" picture for the noisy-neighbour test.

py -3.10 -B -m cloud360.tenant_proof
"""

import re
from threading import Thread
from time import sleep

from cloud360 import lb_proof as lb

EVIDENCE = lb.ROOT / "_private/cloud360/evidence/pr23"
QUOTAS = {"tenant-small": 50, "tenant-medium": 150, "tenant-large": 400}
TENANTS_FE, OPEN_FE = ("http://haproxy:8091", "haproxy:8091"), ("http://haproxy:8090", "haproxy:8090")
FLOOD_VUS, FLOOD_S, VICTIM_RATE, VICTIM_S = 40, 20, 100, 15
TABLE_ROW = re.compile(r"key=(\S+) .*?http_req_cnt=(\d+)")
TENANT_OK = re.compile(r'^cloud360_http_requests_total\{(?=[^}]*route="/v1/predict")(?=[^}]*code="200")'
                       r'(?=[^}]*tenant="([^"]+)")[^}]*\} ([0-9.e+]+)$', re.M)


class TenantProof(lb.Proof):
    evidence = EVIDENCE
    prefix = "cloud360-pr23-tenants"
    scope = ("loopback; HAProxy 3.0.32 per-tenant request-rate quotas (stick-table, admitted-request counter) "
             "in front of three single-process workload replicas; k6 in containers; synthetic tenants")

    def __init__(self):
        super().__init__(duration=FLOOD_S, vus=FLOOD_VUS)

    def metering(self):
        totals = {}
        for port in lb.REPLICAS.values():
            text = lb.request(port, "GET", "/metrics", timeout=2)[1].decode()
            for tenant, value in TENANT_OK.findall(text):
                totals[tenant] = totals.get(tenant, 0) + float(value)
        return totals

    def scenarios(self):
        self.admission()
        self.quotas()
        self.noisy_neighbour()
        table = self.table_after_quotas  # stick-table entries expire 2 min after a tenant's last request
        served = self.metering()
        self.facts["metering"] = {"balancer_requests_by_tenant": table, "replica_admitted_by_tenant": served}
        self.check("balancer_meters_every_tenant_during_quota_phase", set(QUOTAS) <= set(table) and all(table[t] > 0 for t in QUOTAS),
                   balancer=table)
        self.check("replicas_meter_admitted_requests_by_tenant", all(served.get(t, 0) > 0 for t in QUOTAS),
                   replicas=served)

    def admission(self):
        unknown = lb.request(lb.TENANT_PORT, "POST", "/v1/predict", lb.BODY, tenant="tenant-unknown")[0]
        missing = lb.request(lb.TENANT_PORT, "POST", "/v1/predict", lb.BODY, tenant=None)[0]
        known = lb.request(lb.TENANT_PORT, "POST", "/v1/predict", lb.BODY, tenant="tenant-medium")[0]
        self.check("unknown_or_missing_tenant_refused", (unknown, missing, known) == (400, 400, 200),
                   unknown=unknown, missing=missing, known=known)

    def quotas(self):
        rows = {}
        for tenant, limit in QUOTAS.items():
            sleep(2)  # let the previous tenant's one-second window drain
            run = self.k6(*TENANTS_FE, 20, 10, tenant=tenant)
            rows[tenant] = {**run, "quota_rps": limit, "admitted_rps": round(run["ok"] / 10, 1)}
        self.facts["quotas"] = rows
        self.table_after_quotas = {key: int(count)
                                   for key, count in TABLE_ROW.findall(lb.runtime("show table tenant_rates"))}
        self.check("each_plan_is_held_near_its_quota",
                   all(0.8 * row["quota_rps"] <= row["admitted_rps"] <= 1.2 * row["quota_rps"] and row["quota_429"] > 0
                       for row in rows.values()),
                   admitted={tenant: row["admitted_rps"] for tenant, row in rows.items()})
        self.check("refusals_are_429_not_errors", all(row["shed_503"] == 0 and
                                                      row["ok"] + row["quota_429"] == row["requests"]
                                                      for row in rows.values()))

    def pair(self, front_end):
        """Flood tenant-small and run tenant-medium at a fixed rate, at the same time."""
        result = {}
        flood = Thread(target=lambda: result.__setitem__(
            "flood", self.k6(*front_end, FLOOD_VUS, FLOOD_S, tenant="tenant-small")))
        flood.start()
        sleep(5)  # the flood is running before the victim starts
        result["victim"] = self.k6(*front_end, 1, VICTIM_S, tenant="tenant-medium", rate=VICTIM_RATE)
        flood.join(240)
        return result

    def noisy_neighbour(self):
        sleep(2)
        alone = self.k6(*TENANTS_FE, 1, VICTIM_S, tenant="tenant-medium", rate=VICTIM_RATE)
        sleep(2)
        open_pair = self.pair(OPEN_FE)
        sleep(2)
        quota_pair = self.pair(TENANTS_FE)
        self.facts["noisy_neighbour"] = {"victim_alone": alone, "without_quota": open_pair, "with_quota": quota_pair,
                                         "victim_rate_rps": VICTIM_RATE, "flood_vus": FLOOD_VUS}
        victim, flooded = quota_pair["victim"], open_pair["victim"]
        self.check("victim_alone_is_served", alone["failed_rate"] < 0.01, p95_ms=alone["p95_ms"])
        self.check("flood_hurts_victim_without_quota", flooded["p95_ms"] > alone["p95_ms"] * 1.5,
                   victim_p95_ms=flooded["p95_ms"], alone_p95_ms=alone["p95_ms"],
                   flood_rps=open_pair["flood"]["rps"])
        self.check("quota_protects_victim", victim["failed_rate"] < 0.01 and victim["quota_429"] == 0 and
                   victim["p95_ms"] < flooded["p95_ms"],
                   victim_p95_ms=victim["p95_ms"], without_quota_p95_ms=flooded["p95_ms"],
                   flood_admitted_rps=round(quota_pair["flood"]["ok"] / FLOOD_S, 1))


if __name__ == "__main__":
    raise SystemExit(0 if TenantProof().execute()["status"] == "PASS" else 1)
