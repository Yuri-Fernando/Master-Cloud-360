"""READ-ONLY inspection of the user's Azure subscription before any real Azure/Databricks work.

Every request is an HTTP GET to Azure Resource Manager; the client refuses any other verb. Nothing is created,
changed, registered or deleted, and no plan/spending-limit setting is touched. Tokens stay in memory.

Prerequisite (the user does this, not the lab): sign in with either
  * Azure CLI:  az login            (then this script uses AzureCliCredential), or
  * --interactive                   (browser sign-in through azure-identity's InteractiveBrowserCredential).
Output: a private JSON (subscription ids are personal data -> _private/, never committed).

  py -3.10 tools/azure_readonly_inspect.py --out _private/cloud360/azure/inspection.json [--interactive]
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import urllib.error
import urllib.request

ARM = "https://management.azure.com"
PROVIDERS = ("Microsoft.Databricks", "Microsoft.DataFactory", "Microsoft.Storage", "Microsoft.KeyVault",
             "Microsoft.Insights", "Microsoft.OperationalInsights", "Microsoft.Compute", "Microsoft.Network",
             "Microsoft.ManagedIdentity")
REGIONS = ("eastus", "brazilsouth")
# quotaId tells the offer: FreeTrial_2014-09-01, AzureForStudents_2018-01-01, PayAsYouGo_2014-09-01, MSDN_2014-09-01...


class ReadOnlyArm:
    def __init__(self, credential):
        self.token = credential.get_token(f"{ARM}/.default").token

    def get(self, path: str, api: str) -> dict:
        sep = "&" if "?" in path else "?"
        req = urllib.request.Request(f"{ARM}{path}{sep}api-version={api}", method="GET",
                                     headers={"Authorization": f"Bearer {self.token}"})
        if req.get_method() != "GET":  # defensive: this client never sends anything else
            raise RuntimeError("read-only client")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return {"error": exc.code, "detail": exc.read().decode("utf-8", "replace")[:300]}


def credential(interactive: bool):
    from azure.identity import AzureCliCredential, InteractiveBrowserCredential

    if interactive:
        return InteractiveBrowserCredential()
    if not shutil.which("az"):
        raise SystemExit("BLOCKED_BY_CONFIGURATION: Azure CLI not installed; run with --interactive or install az and `az login`")
    return AzureCliCredential(process_timeout=90)  # az on Windows can take >10 s (the default) to mint a token


def inspect(arm: ReadOnlyArm) -> dict:
    out = {"taken_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": "READ_ONLY_GET", "subscriptions": []}
    subs = arm.get("/subscriptions", "2022-12-01").get("value", [])
    for s in subs:
        sid = s["subscriptionId"]
        base = f"/subscriptions/{sid}"
        policies = s.get("subscriptionPolicies", {})
        sub = {"displayName": s.get("displayName"), "state": s.get("state"), "subscriptionId": sid,
               "quotaId": policies.get("quotaId"), "spendingLimit": policies.get("spendingLimit"),
               "locationPlacementId": policies.get("locationPlacementId")}
        rgs = arm.get(f"{base}/resourcegroups", "2021-04-01").get("value", [])
        res = arm.get(f"{base}/resources", "2021-04-01").get("value", [])
        sub["resource_groups"] = [{"name": g["name"], "location": g["location"]} for g in rgs]
        sub["resources"] = [{"type": r["type"], "location": r.get("location"), "name": r["name"]} for r in res]
        sub["providers"] = {}
        for p in PROVIDERS:
            info = arm.get(f"{base}/providers/{p}", "2021-04-01")
            sub["providers"][p] = info.get("registrationState", info.get("error"))
        sub["compute_quota"] = {}
        for region in REGIONS:
            usages = arm.get(f"{base}/providers/Microsoft.Compute/locations/{region}/usages", "2023-07-01").get("value", [])
            keep = [u for u in usages if u["name"]["value"] in ("cores", "standardDDSv5Family", "standardDSv2Family")]
            sub["compute_quota"][region] = [{"name": u["name"]["value"], "current": u["currentValue"], "limit": u["limit"]} for u in keep]
        sub["budgets"] = [{"name": b["name"], "amount": b["properties"].get("amount"), "timeGrain": b["properties"].get("timeGrain")}
                          for b in arm.get(f"{base}/providers/Microsoft.Consumption/budgets", "2023-05-01").get("value", [])]
        sub["databricks_workspaces"] = [r for r in sub["resources"] if r["type"].lower() == "microsoft.databricks/workspaces"]
        sub["credits_note"] = ("credit balance and expiry of Free Trial / Students offers are shown in the portal "
                               "(Cost Management + Billing > Credits); not reliably exposed by ARM for these offers")
        out["subscriptions"].append(sub)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args(argv)
    if not str(Path(args.out).as_posix()).startswith("_private/"):
        raise SystemExit("refusing: the inspection holds subscription ids; write it under _private/")
    data = inspect(ReadOnlyArm(credential(args.interactive)))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    for s in data["subscriptions"]:
        print(s["displayName"], s["state"], s["quotaId"], "spendingLimit=" + str(s["spendingLimit"]),
              f"{len(s['resources'])} resources", s["compute_quota"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
