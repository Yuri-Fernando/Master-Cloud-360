"""Promote a proven local customer activity run from Bronze to Silver and Gold."""

import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from cloud360.catalog import read_json
from cloud360.customer_activity import CONTRACT, canonical, unique_fields
from contracts.validate import validate
from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
RELATIVE_EVIDENCE = Path("_private/cloud360/evidence")
INDEX = ROOT / "docs/evidence/cloud360/index.json"
MAX_INT64 = 2**63 - 1


def digest(path):
    if not safe_tree_path(path, ROOT):
        raise ValueError("linked evidence path")
    hashed = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hashed.update(block)
    return hashed.hexdigest()


def load_bronze(run_id=None):
    import pyarrow.parquet as pq

    stage = read_json(INDEX)["pr06"]
    ref = Path(stage["artifact"])
    if ref.parent != RELATIVE_EVIDENCE / "pr06":
        raise ValueError("unexpected PR-06 evidence reference")
    run = read_json(ROOT / ref, stage["sha256"])
    identity = run["run_id"]
    if (not re.fullmatch(r"cloud360-pr06-gcp-[0-9a-f]{12}", identity)
            or ref.name != f"{identity}.json" or (run_id is not None and run_id != identity)):
        raise ValueError("this Bronze run is not the indexed PR-06 run")
    activity = run["activity"]
    if (run["provider"] != "gcp" or run["status"] != "DATA_PLANE_VERIFIED_LOCAL"
            or run["real_cloud_spend_brl"] != 0 or activity["contract"] != CONTRACT
            or not stage["teardown_verified"] or run["source_commit"] != stage["source_commit"]
            or activity != stage["activity"]):
        raise ValueError("PR-06 source is not a verified local run")
    folder = RELATIVE_EVIDENCE / "pr06" / identity
    db = folder / "inbox.sqlite"
    bronze = folder / "bronze/retentiq/customer_activity_v1.parquet"
    declared = {Path(item["path"]): item["sha256"] for item in activity["artifacts"]}
    if set(declared) != {bronze, db}:
        raise ValueError("unexpected Bronze artifacts")
    for path in (db, bronze):
        if digest(ROOT / path) != declared[path]:
            raise ValueError(f"input SHA-256 mismatch: {path.name}")

    events = []
    for row in pq.read_table(ROOT / bronze).to_pylist():
        if row.pop("_source_system") != "retentiq" or row.pop("_ingested_at") is None:
            raise ValueError("invalid Bronze provenance")
        payload = row.pop("payload_json")
        if payload is not None:
            row["payload"] = json.loads(payload, object_pairs_hook=unique_fields)
        events.append(row)
    with closing(sqlite3.connect((ROOT / db).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        persisted = [row[0] for row in conn.execute("SELECT event_json FROM accepted")]
    encoded = sorted(canonical(event) for event in events)
    if (len(encoded) != activity["accepted"] or len(encoded) != activity["bronze_rows"]
            or encoded != sorted(persisted) or len(encoded) != 1
            or sha256(encoded[0]).hexdigest() != activity["event_sha256"]):
        raise ValueError("Bronze, journal and event digest fail reconciliation")

    return events, {"run_id": identity, "run_sha256": stage["sha256"],
                    "bronze_sha256": declared[bronze], "journal_sha256": declared[db],
                    "event_sha256": activity["event_sha256"]}


def to_silver(events):
    rows, identities = [], set()
    for event in events:
        if validate(CONTRACT, event) or event["event_type"] != "purchase":
            raise ValueError("expected a valid customer_activity.v1 purchase")
        payload = event.get("payload", {})
        order = payload.get("order_id")
        amount = payload.get("amount")
        if not isinstance(order, str) or not all(item.strip() for item in (order, event["tenant_id"], event["customer_id"])):
            raise ValueError("missing purchase identifiers")
        if type(amount) not in (int, float):
            raise ValueError("purchase amount must be numeric")
        decimal = Decimal(str(amount))
        if not decimal.is_finite() or not 0 <= decimal <= Decimal(MAX_INT64) / 100:
            raise ValueError("purchase amount outside the supported range")
        cents = decimal * 100
        if cents != cents.to_integral_value():
            raise ValueError("purchase amount exceeds two decimal places")
        clock = event["event_time"]
        pattern = "%Y-%m-%dT%H:%M:%S.%fZ" if "." in clock else "%Y-%m-%dT%H:%M:%SZ"
        when = datetime.strptime(clock, pattern).replace(tzinfo=timezone.utc)
        key = (event["tenant_id"], event["event_id"])
        if key in identities:
            raise ValueError("duplicate Bronze identity")
        identities.add(key)
        rows.append({
            "tenant_id": key[0], "event_id": key[1], "customer_id": event["customer_id"], "order_id": order,
            "event_time": when, "activity_date": when.date(), "amount_minor": int(cents),
            "source": event["source"], "correlation_id": event["correlation_id"],
        })
    return sorted(rows, key=lambda row: (row["tenant_id"], row["event_id"]))


def to_gold(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["tenant_id"], row["activity_date"]].append(row)
    result = []
    for (tenant, date), events in sorted(groups.items()):
        amount = sum(row["amount_minor"] for row in events)
        if amount > MAX_INT64:
            raise ValueError("daily amount outside the supported range")
        result.append({"tenant_id": tenant, "activity_date": date, "purchases": len(events),
                       "unique_customers": len({row["customer_id"] for row in events}),
                       "amount_minor": amount})
    return result


def gold_fields(pa):
    return [
        ("tenant_id", pa.string()), ("activity_date", pa.date32()), ("purchases", pa.int64()),
        ("unique_customers", pa.int64()), ("amount_minor", pa.int64()),
    ]


def publish(run_id=None):
    import pyarrow as pa
    import pyarrow.parquet as pq

    events, source = load_bronze(run_id)
    silver = to_silver(events)
    gold = to_gold(silver)
    total = sum(row["amount_minor"] for row in silver)
    if (len(silver) != len(events) or len(silver) != sum(row["purchases"] for row in gold)
            or total != sum(row["amount_minor"] for row in gold)):
        raise ValueError("Silver and Gold fail reconciliation")

    string = pa.string()
    date = pa.date32()
    long = pa.int64()
    datasets = (
        ("silver", "customer_activity_v1.parquet", silver, [
            ("tenant_id", string), ("event_id", string), ("customer_id", string), ("order_id", string),
            ("event_time", pa.timestamp("us", tz="UTC")), ("activity_date", date), ("amount_minor", long),
            ("source", string), ("correlation_id", string),
        ]),
        ("gold", "customer_activity_daily.parquet", gold, gold_fields(pa)),
    )
    parent = ROOT / RELATIVE_EVIDENCE / "pr07"
    identity = f"cloud360-pr07-{uuid4().hex[:12]}"
    target = parent / identity
    if not safe_tree_path(target, ROOT):
        raise ValueError("linked Silver/Gold output")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".writing-", dir=parent) as temp:
        staging = Path(temp) / identity
        artifacts = []
        for layer, name, rows, fields in datasets:
            relative = Path(layer) / name
            temporary = staging / relative
            temporary.parent.mkdir(parents=True, exist_ok=True)
            schema = pa.schema(fields)
            pq.write_table(pa.Table.from_pylist(rows, schema=schema), temporary)
            restored = pq.read_table(temporary)
            if restored.schema != schema or restored.to_pylist() != rows:
                raise ValueError(f"{layer} Parquet fails read-back")
            artifacts.append({"layer": layer, "path": (target / relative).relative_to(ROOT).as_posix(),
                              "sha256": digest(temporary), "rows": len(rows)})
        report = {
            "schema_version": 1, "status": "PASS", "run_id": identity,
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                                     timeout=45).strip(),
            "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "real_cloud_spend_brl": 0,
            "pyarrow": pa.__version__, "bronze_source": source, "artifacts": artifacts,
            "reconciliation": {"bronze_rows": len(events), "silver_rows": len(silver), "gold_rows": len(gold),
                               "purchases": sum(row["purchases"] for row in gold), "amount_minor": total},
            "checks": ["verified_source_and_journal", "contract_and_purchase_quality", "identity_uniqueness",
                       "silver_parquet_readback", "gold_parquet_readback", "counts_and_totals_reconciled"],
        }
        (staging / "run.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        staging.rename(target)
    return (target / "run.json").relative_to(ROOT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", help="require this exact indexed PR-06 source run")
    args = parser.parse_args()
    try:
        print(publish(args.run_id).as_posix())
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Silver/Gold: {error}\n")


if __name__ == "__main__":
    main()
