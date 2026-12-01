"""Verify incremental customer activity and Gold reconciliation in local SQL."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from cloud360.activity_medallion import ROOT, load_bronze, to_gold, to_silver
from cloud360.customer_activity import canonical
from tools.context_ingest import safe_tree_path

CREATE = """
CREATE TABLE cdc (
    tenant TEXT NOT NULL, event TEXT NOT NULL, sequence BIGINT NOT NULL,
    operation TEXT NOT NULL, customer TEXT NOT NULL, day TEXT NOT NULL, amount BIGINT NOT NULL,
    PRIMARY KEY (tenant, event)
)
"""
GOLD = """
SELECT tenant, day, COUNT(*), COUNT(DISTINCT customer), SUM(amount)
FROM cdc WHERE operation = 'upsert' GROUP BY tenant, day ORDER BY tenant, day
"""


def change(row, sequence, operation="upsert"):
    return (row["tenant_id"], row["event_id"], sequence, operation, row["customer_id"],
            row["activity_date"].isoformat(), row["amount_minor"])


def apply_batch(db, changes):
    """Apply ordered source changes atomically, retaining a tombstone for deletion."""
    result = {"applied": 0, "replay": 0, "stale": 0}
    db.execute("BEGIN")
    try:
        for row in changes:
            tenant, event, sequence, operation, *payload = row
            if operation not in ("upsert", "delete") or type(sequence) is not int or sequence < 0:
                raise ValueError("invalid CDC operation or sequence")
            current = db.execute(
                "SELECT sequence, operation, customer, day, amount FROM cdc WHERE tenant=? AND event=?",
                (tenant, event),
            ).fetchone()
            if current and sequence < current[0]:
                result["stale"] += 1
                continue
            if current and sequence == current[0]:
                if tuple(row[2:]) != current:
                    raise ValueError("conflicting CDC revision")
                result["replay"] += 1
                continue
            db.execute("DELETE FROM cdc WHERE tenant=? AND event=?", (tenant, event))
            db.execute("INSERT INTO cdc VALUES (?, ?, ?, ?, ?, ?, ?)", row)
            result["applied"] += 1
    except Exception:
        db.rollback()
        raise
    db.commit()
    return result


def reconcile(db, active_rows):
    expected = [(r["tenant_id"], r["activity_date"].isoformat(), r["purchases"],
                 r["unique_customers"], r["amount_minor"]) for r in to_gold(active_rows)]
    actual = db.execute(GOLD).fetchall()
    if actual != expected:
        raise ValueError("CDC SQL state differs from reference Gold")
    return sha256(canonical(actual)).hexdigest()


def exercise(db, silver):
    seed, = silver
    delta = {"applied": 1, "replay": 0, "stale": 0}
    db.execute(CREATE)
    if apply_batch(db, [change(seed, 0)]) != delta:
        raise ValueError("initial load failed")
    baseline = reconcile(db, [seed])

    amended = {**seed, "amount_minor": seed["amount_minor"] + 50}
    other = {**seed, "tenant_id": "tenant-cdc-demo", "amount_minor": 375}
    changes = [change(amended, 1), change(other, 1)]
    if apply_batch(db, changes)["applied"] != 2:
        raise ValueError("incremental merge failed")
    merged = reconcile(db, [amended, other])
    if apply_batch(db, changes)["replay"] != 2 or reconcile(db, [amended, other]) != merged:
        raise ValueError("incremental replay changed state")
    if apply_batch(db, [change(amended, 2, "delete")]) != delta:
        raise ValueError("delete failed")
    if apply_batch(db, [change(amended, 1)])["stale"] != 1:
        raise ValueError("outdated update resurrected a tombstone")
    deleted = reconcile(db, [other])

    conflict = [change(other, 2, "delete"), change({**amended, "amount_minor": 1}, 2, "delete")]
    try:
        apply_batch(db, conflict)
    except ValueError as exc:
        if str(exc) != "conflicting CDC revision":
            raise
    else:
        raise ValueError("conflicting revision was accepted")
    if reconcile(db, [other]) != deleted:
        raise ValueError("rejected batch mutated state")
    return {"full_load": baseline, "incremental": merged, "after_delete": deleted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    import duckdb

    events, source = load_bronze()
    with closing(duckdb.connect(":memory:")) as db:
        hashes = exercise(db, to_silver(events))
    report = {
        "status": "PASS", "engine": "DuckDB", "engine_version": duckdb.__version__,
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                                 timeout=120).strip(),
        "scope": "verified Bronze seed and synthetic incremental SQL changes",
        "bronze_source": source, "gold_sha256": hashes,
        "checks": {name: "PASS" for name in ("full_load", "incremental_update_and_insert",
                   "replay", "logical_delete", "stale_change", "conflicting_batch_rollback", "gold_reconciliation")},
        "spark_delta": "SKIP", "real_cloud_spend_brl": 0,
    }
    target = ROOT / "_private/cloud360/evidence/pr13" / f"cloud360-pr13-{uuid4().hex[:12]}.json"
    if not safe_tree_path(target, ROOT):
        raise ValueError("linked evidence path")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(target.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
