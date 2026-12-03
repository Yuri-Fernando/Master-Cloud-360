"""Local RetentIQ order.created → Floci Pub/Sub → Argus Bronze lab."""

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from cloud360.gcp_pubsub import ACK_DEADLINE, PROJECT, pubsub_clients
from cloud360.telemetry import Counter, Registry
from contracts.validate import validate
from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "customer_activity.v1"
BUS = "platform/messaging/bus.js"
ORDER_SCHEMA = "platform/messaging/schemas/order.created.json"
BRONZE = "lakehouse/bronze/common.py"
AUDITED_SOURCES = {
    BUS: "75829e72286acad9768d7d5a71a52fd9100d568822353e0fbe8778c375d11b7e",
    ORDER_SCHEMA: "cf5a384ed1c5f1cf878131ccf10b8bb87614d7b5316801cfc7caddaa9180bd95",
    BRONZE: "b24184908a651b4f8559a7d201a356931546d86f65782988dbd429c3f9357866",
}
MAX_EVENT_BYTES = 64 * 1024
REASONS = ("none", "SIZE_LIMIT", "INVALID_JSON", "SCHEMA_REJECTED", "IDENTITY_CONFLICT")
METRICS = Registry()
INGEST = Counter(METRICS, "cloud360_activity_ingest_total", "Argus Bronze inbox outcomes by reason",
                 {"outcome": ("accepted", "duplicate", "quarantined"), "reason": REASONS})


def canonical(event):
    return json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def unique_fields(pairs):
    mapped = dict(pairs)
    if len(mapped) != len(pairs):
        raise ValueError("duplicate JSON key")
    return mapped


def to_customer_activity(order, tenant_id, correlation_id):
    return {
        "event_id": order["event_id"], "event_time": order["occurred_at"],
        "source": "retentiq", "schema_version": CONTRACT, "tenant_id": tenant_id,
        "customer_id": order["customer_id"], "event_type": "purchase", "correlation_id": correlation_id,
        "payload": {key: order[key] for key in ("order_id", "amount", "items") if key in order},
    }


class Inbox:
    """Durable acceptance boundary with per-tenant idempotency."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS accepted (
                    tenant_id TEXT NOT NULL, event_id TEXT NOT NULL, event_json BLOB NOT NULL,
                    PRIMARY KEY (tenant_id, event_id));
                CREATE TABLE IF NOT EXISTS quarantine (
                    body_sha256 TEXT NOT NULL, reason TEXT NOT NULL,
                    PRIMARY KEY (body_sha256, reason));
            """)

    def reject(self, db, raw, reason):
        db.execute("INSERT OR IGNORE INTO quarantine VALUES (?, ?)", (sha256(raw).hexdigest(), reason))
        self.reason = reason
        return "quarantined"

    def ingest(self, raw):
        self.reason = "none"
        outcome = self._ingest(raw)
        INGEST.inc(outcome=outcome, reason=self.reason)
        return outcome

    def ingest_many(self, raws):
        """Ingest a delivery batch in one transaction; returns [(outcome, reason)] in order.

        The caller commits broker offsets only after this returns, so a crash before the commit
        leaves nothing written and the whole batch is delivered again.
        """
        results = []
        with closing(sqlite3.connect(self.path)) as db, db:
            for raw in raws:
                self.reason = "none"
                outcome = self._ingest_in(db, raw)
                results.append((outcome, self.reason))
        for outcome, reason in results:
            INGEST.inc(outcome=outcome, reason=reason)
        return results

    def _ingest(self, raw):
        with closing(sqlite3.connect(self.path)) as db, db:
            return self._ingest_in(db, raw)

    def _ingest_in(self, db, raw):
        if len(raw) > MAX_EVENT_BYTES:
            return self.reject(db, raw, "SIZE_LIMIT")
        try:
            event = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
            encoded = canonical(event)
        except (UnicodeError, ValueError, RecursionError):
            return self.reject(db, raw, "INVALID_JSON")
        if validate(CONTRACT, event):
            return self.reject(db, raw, "SCHEMA_REJECTED")

        key = (event["tenant_id"], event["event_id"])
        cursor = db.execute("INSERT OR IGNORE INTO accepted VALUES (?, ?, ?)", (*key, encoded))
        if cursor.rowcount == 1:
            return "accepted"
        existing = db.execute("SELECT event_json FROM accepted WHERE tenant_id=? AND event_id=?", key).fetchone()
        if existing[0] != encoded:
            return self.reject(db, raw, "IDENTITY_CONFLICT")
        return "duplicate"

    def accepted(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT event_json FROM accepted ORDER BY tenant_id, event_id")
            return [json.loads(row[0]) for row in rows]

    def rejected_reasons(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT reason FROM quarantine ORDER BY reason")
            return [row[0] for row in rows]


def pinned_source(project, path):
    entry = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))["repos"][project]
    worktree = (ROOT.parent / entry["local"]).resolve(strict=True)
    ref = entry["ref"]
    if worktree.parent != ROOT.parent.resolve() or not re.fullmatch(r"[0-9a-f]{40}", ref):
        raise ValueError("invalid authorial source reference")
    contents = subprocess.check_output(["git", "-C", str(worktree), "show", f"{ref}:{path}"], timeout=45)
    digest = sha256(contents).hexdigest()
    if digest != AUDITED_SOURCES[path]:
        raise ValueError(f"authorial source requires review: {project}/{path}")
    return contents, {"project": project, "commit": ref, "source": path, "sha256": digest}


def native_order(sources, scratch):
    from jsonschema import Draft202012Validator, FormatChecker

    order = {
        "event_id": f"evt-{uuid4().hex}", "occurred_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "order_id": "order-lab-01", "customer_id": "customer-lab-01", "amount": 19.90, "items": 1,
    }
    validator = Draft202012Validator(json.loads(sources[ORDER_SCHEMA]), format_checker=FormatChecker())
    validator.validate(order)
    bus = scratch / "retentiq_bus.cjs"
    bus.write_bytes(sources[BUS])
    env = {key: value for key, value in os.environ.items() if key.upper() not in {"NODE_OPTIONS", "NODE_PATH"}}
    result = subprocess.run(
        ["node", str(Path(__file__).with_name("retentiq_bridge.cjs")), str(bus)],
        cwd=scratch, input=canonical(order), capture_output=True, check=True, env=env, timeout=20,
    )
    emitted = json.loads(result.stdout)
    validator.validate(emitted)
    if emitted != order:
        raise ValueError("RetentIQ native bus changed the fixture")
    return emitted


def require_equal(actual, expected):
    if actual != expected:
        raise ValueError("unexpected lab result")


def deliver(pub, sub, inbox, body, check):
    from google.api_core.exceptions import NotFound

    name = f"cloud360-activity-{uuid4().hex[:12]}"
    topic = f"projects/{PROJECT}/topics/{name}"
    subscription = f"projects/{PROJECT}/subscriptions/{name}"

    def rpc(call, **params):
        return call(request=params, retry=None, timeout=10)

    def publish(data):
        reply = rpc(pub.publish, topic=topic, messages=[{"data": data}])
        if len(reply.message_ids) != 1 or not reply.message_ids[0]:
            raise ValueError("publish did not assign one message ID")
        return reply.message_ids[0]

    def pull():
        return rpc(sub.pull, subscription=subscription, max_messages=1, return_immediately=True).received_messages

    def receive():
        deadline = monotonic() + 20
        while monotonic() < deadline:
            rows = pull()
            if rows:
                return rows[0]
            sleep(0.2)
        raise TimeoutError("no activity delivery")

    def verify_delivery(item, message_id, data):
        require_equal(bool(item.ack_id), True)
        require_equal(item.message.message_id, message_id)
        require_equal(sha256(item.message.data).digest(), sha256(data).digest())

    def acknowledge(receipt):
        rpc(sub.acknowledge, subscription=subscription, ack_ids=[receipt.ack_id])

    def absent(call, **params):
        try:
            rpc(call, **params)
        except NotFound:
            return
        raise ValueError("owned Pub/Sub resource remains")

    check("activity_create_topic", lambda: rpc(pub.create_topic, name=topic))
    try:
        check("activity_create_subscription", lambda: rpc(
            sub.create_subscription, name=subscription, topic=topic, ack_deadline_seconds=ACK_DEADLINE))
        try:
            message_id = check("activity_publish", lambda: publish(body))
            first = check("activity_first_delivery", receive)
            check("activity_verify_first_delivery", lambda: verify_delivery(first, message_id, body))
            check("argus_accept_before_ack", lambda: require_equal(inbox.ingest(first.message.data), "accepted"))
            check("activity_nack", lambda: rpc(sub.modify_ack_deadline, subscription=subscription,
                                               ack_ids=[first.ack_id], ack_deadline_seconds=0))
            replay = check("activity_redelivery", receive)
            check("activity_verify_redelivery", lambda: verify_delivery(replay, message_id, body))
            check("argus_deduplicate_after_reopen", lambda: require_equal(
                Inbox(inbox.path).ingest(replay.message.data), "duplicate"))
            check("activity_ack_redelivery", lambda: acknowledge(replay))

            invalid = canonical({**json.loads(body), "schema_version": "customer_activity.v2"})
            poison_id = check("activity_publish_unknown_schema", lambda: publish(invalid))
            poison = check("activity_receive_unknown_schema", receive)
            check("activity_verify_unknown_schema_delivery", lambda: verify_delivery(poison, poison_id, invalid))
            check("argus_quarantine_before_ack", lambda: require_equal(
                inbox.ingest(poison.message.data), "quarantined"))
            check("activity_ack_quarantined", lambda: acknowledge(poison))

            def verify_drained():
                sleep(ACK_DEADLINE + 1)
                require_equal(len(pull()), 0)

            check("activity_verify_drained", verify_drained)
        finally:
            check("activity_delete_subscription", lambda: rpc(sub.delete_subscription, subscription=subscription))
        check("activity_verify_subscription_removed", lambda: absent(sub.get_subscription, subscription=subscription))
    finally:
        check("activity_delete_topic", lambda: rpc(pub.delete_topic, topic=topic))
    check("activity_verify_topic_removed", lambda: absent(pub.get_topic, topic=topic))


def bronze_artifact(inbox, source, scratch, out, events=None):
    import pandas as pd

    path = scratch / "argus_bronze_common.py"
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location("argus_bronze_common", path)
    common = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(common)
    common.BRONZE_ROOT = out / "bronze"
    events = inbox.accepted() if events is None else events
    rows = [{**{key: value for key, value in event.items() if key != "payload"},
             "payload_json": canonical(event["payload"]).decode() if "payload" in event else None} for event in events]
    frame = common.add_ingestion_columns(pd.DataFrame(rows), source_name="retentiq")
    return common.write_parquet(frame, table_name="customer_activity_v1", source_dir="retentiq")


def verify_bronze(path, expected):
    import pandas as pd

    rows = pd.read_parquet(path, engine="pyarrow").to_dict(orient="records")
    require_equal(len(rows), 1)
    row = rows[0]
    require_equal(row.pop("_source_system"), "retentiq")
    if pd.isna(row.pop("_ingested_at")):
        raise ValueError("missing Argus ingestion timestamp")
    payload = row.pop("payload_json")
    if payload is not None:
        row["payload"] = json.loads(payload)
    require_equal(canonical(row), canonical(expected))


def run_customer_activity(port, check, out):
    if not safe_tree_path(out, ROOT):
        raise ValueError("linked evidence directory")
    out.mkdir(parents=True, exist_ok=False)
    sources, provenance = {}, []
    for project, path in (("retentiq", BUS), ("retentiq", ORDER_SCHEMA), ("argus", BRONZE)):
        content, ref = check(f"source_{project}_{Path(path).stem}", lambda: pinned_source(project, path))
        sources[path] = content
        provenance.append(ref)
    with TemporaryDirectory(prefix="cloud360-activity-") as temp:
        scratch = Path(temp)
        order = check("retentiq_native_order_created", lambda: native_order(sources, scratch))
        event = to_customer_activity(order, tenant_id="tenant-lab-01", correlation_id=f"corr-{uuid4().hex}")
        check("customer_activity_contract", lambda: require_equal(validate(CONTRACT, event), []))
        inbox = Inbox(out / "inbox.sqlite")
        body = canonical(event)
        with pubsub_clients(port) as (publisher, subscriber):
            deliver(publisher, subscriber, inbox, body, check)
        check("argus_verify_journal", lambda: require_equal(
            (inbox.accepted(), inbox.rejected_reasons()), ([event], ["SCHEMA_REJECTED"])))
        parquet = check("argus_write_bronze_parquet", lambda: bronze_artifact(inbox, sources[BRONZE], scratch, out))
        check("argus_verify_bronze_roundtrip", lambda: verify_bronze(parquet, event))

    return {
        "contract": CONTRACT, "native_event": "order.created", "sources": provenance,
        "event_sha256": sha256(body).hexdigest(), "accepted": 1, "duplicates_on_redelivery": 1,
        "quarantined": 1, "bronze_rows": 1,
        "ingest_metrics": {f"{outcome}/{reason}": value for _, key, value in INGEST.samples()
                           for outcome, reason in [(dict(key)["outcome"], dict(key)["reason"])]},
        "artifacts": [{"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()}
                      for path in (inbox.path, parquet)],
    }
