"""Snapshot of official Azure retail prices for the Azure & Databricks real plan (no account, no auth).

Source: Azure Retail Prices API (https://prices.azure.com/api/retail/prices), public and anonymous. Prices are list
prices in USD, before credits/discounts/taxes; they change. The snapshot records the query, date and every row used.
  py -3.10 tools/azure_price_snapshot.py --out docs/labs/de_lab/azure_price_snapshot.json
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://prices.azure.com/api/retail/prices"
REGIONS = ("eastus", "brazilsouth")
QUERIES = {
    "databricks_jobs_compute_premium": "serviceName eq 'Azure Databricks' and skuName eq 'Premium Jobs Compute' and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "databricks_all_purpose_premium": "serviceName eq 'Azure Databricks' and skuName eq 'Premium All-purpose Compute' and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "databricks_free_trial_jobs": "serviceName eq 'Azure Databricks' and skuName eq 'Premium - Free Trial Jobs Compute' and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "vm_d4ds_v5_linux": "serviceName eq 'Virtual Machines' and armSkuName eq 'Standard_D4ds_v5' and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "vm_ds3_v2_linux": "serviceName eq 'Virtual Machines' and armSkuName eq 'Standard_DS3_v2' and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "adf_orchestration": "serviceName eq 'Azure Data Factory v2' and armRegionName eq '{r}' and contains(meterName, 'Orchestration')",
    "adf_data_movement": "serviceName eq 'Azure Data Factory v2' and armRegionName eq '{r}' and contains(meterName, 'Data Movement')",
    "adls_gen2_hot_lrs_storage": "serviceName eq 'Storage' and productName eq 'General Block Blob v2 Hierarchical Namespace' and skuName eq 'Hot LRS' and armRegionName eq '{r}' and contains(meterName, 'Data Stored')",
    "nat_gateway": "contains(productName, 'NAT Gateway') and armRegionName eq '{r}' and priceType eq 'Consumption'",
    "public_ip_standard": "serviceName eq 'Virtual Network' and productName eq 'IP Addresses' and skuName eq 'Standard' and armRegionName eq '{r}'",
    "key_vault_operations": "serviceName eq 'Key Vault' and armRegionName eq '{r}' and skuName eq 'Standard' and contains(meterName, 'Operations')",
    "log_analytics_ingestion": "serviceName eq 'Log Analytics' and armRegionName eq '{r}' and contains(meterName, 'Data Ingestion')",
}
KEEP = ("serviceName", "productName", "skuName", "meterName", "armSkuName", "armRegionName", "unitOfMeasure",
        "retailPrice", "unitPrice", "tierMinimumUnits", "currencyCode", "effectiveStartDate", "type")


def _get(url: str, attempts: int = 6) -> dict:
    for attempt in range(attempts):
        req = urllib.request.Request(url, headers={"User-Agent": "price-snapshot/1.0", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == attempts - 1:
                raise
            wait = float(exc.headers.get("Retry-After") or 0) or min(60, 5 * 2 ** attempt)
            print(f"  429, waiting {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def fetch(filter_: str, limit_pages: int = 5) -> list[dict]:
    url = f"{API}?{urllib.parse.urlencode({'$filter': filter_})}"
    rows = []
    for _ in range(limit_pages):
        page = _get(url)
        time.sleep(1.5)
        rows += [{k: item.get(k) for k in KEEP} for item in page.get("Items", [])]
        url = page.get("NextPageLink")
        if not url:
            break
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    snapshot = {"source": API, "taken_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "note": "list prices USD, before credits, discounts and taxes; spot and Windows rows filtered by the reader",
                "queries": {}}
    for name, template in QUERIES.items():
        for region in REGIONS:
            f = template.format(r=region)
            rows = fetch(f)
            snapshot["queries"][f"{name}@{region}"] = {"filter": f, "rows": rows}
            print(f"{name}@{region}: {len(rows)} rows")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
