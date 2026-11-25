"""Read verified Gold aggregates for the local dashboard."""

from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re

from cloud360 import catalog
from cloud360.activity_medallion import gold_fields
from tools.context_ingest import safe_tree_path

EVIDENCE = Path("_private/cloud360/evidence/pr07")


def gold_rows(data):
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pq.read_table(pa.BufferReader(data))
    if table.schema != pa.schema(gold_fields(pa)):
        raise ValueError("unexpected Gold schema")
    return table.to_pylist()


def read_artifact(path, digest):
    if not safe_tree_path(path, catalog.ROOT):
        raise ValueError("linked Gold artifact")
    with path.open("rb") as stream:
        data = stream.read(catalog.LIMIT + 1)
    if len(data) > catalog.LIMIT or sha256(data).hexdigest() != digest:
        raise ValueError("unexpected Gold size or SHA-256")
    return data


def aggregates(index):
    response = {"state": "NO_EVIDENCE", "provenance": None, "totals": None, "items": []}
    try:
        runs = index.get("pr07", {}).get("runs", [])
        if not runs:
            return response
        ref = max(runs, key=lambda row: (datetime.fromisoformat(row["utc"]), row["run_id"]))
        run_id = ref["run_id"]
        if not re.fullmatch(r"cloud360-pr07-[0-9a-f]{12}", run_id):
            raise ValueError("unexpected Gold run ID")
        folder = EVIDENCE / run_id
        report = folder / "run.json"
        if Path(ref["artifact"]) != report:
            raise ValueError("unexpected Gold report path")
        run = catalog.read_json(catalog.ROOT / report, ref["sha256"])
        source = run["bronze_source"]
        if (run != {key: value for key, value in ref.items() if key not in ("artifact", "sha256")}
                or run["schema_version"] != 1 or run["status"] != "PASS" or run["real_cloud_spend_brl"] != 0
                or source["run_sha256"] != index["pr06"]["sha256"]
                or source["run_id"] != Path(index["pr06"]["artifact"]).stem):
            raise ValueError("Gold report differs from the indexed local evidence")
        artifact, = [item for item in run["artifacts"] if item["layer"] == "gold"]
        gold_file = folder / "gold/customer_activity_daily.parquet"
        if Path(artifact["path"]) != gold_file:
            raise ValueError("unexpected Gold output path")
        records = gold_rows(read_artifact(catalog.ROOT / gold_file, artifact["sha256"]))
        counts = run["reconciliation"]
        purchases = sum(row["purchases"] for row in records)
        amount = sum(row["amount_minor"] for row in records)
        if (len(records) != artifact["rows"] or len(records) != counts["gold_rows"]
                or purchases != counts["purchases"] or amount != counts["amount_minor"]):
            raise ValueError("Gold records differ from the verified totals")
        rows = [{**row, "activity_date": row["activity_date"].isoformat(),
                 "amount_minor": str(row["amount_minor"])} for row in records]
    except FileNotFoundError:
        response["state"] = "EVIDENCE_MISSING"
    except ImportError:
        response["state"] = "DEPENDENCY_UNAVAILABLE"
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        response["state"] = "EVIDENCE_INVALID"
    else:
        response.update(
            state="HISTORICAL",
            provenance={"run_id": run_id, "utc": run["utc"], "source_commit": run["source_commit"],
                        "bronze_run_id": source["run_id"], "sha256": artifact["sha256"]},
            totals={"purchases": purchases, "amount_minor": str(amount), "groups": len(rows)},
            items=rows,
        )
    return response
