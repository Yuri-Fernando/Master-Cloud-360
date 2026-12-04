"""Integrated data path: customer_activity.v1 -> Redpanda -> Argus inbox -> Bronze -> Spark/Delta -> Customer360.

  py -3.10 -B -m cloud360.activity_stream_proof

Everything runs on this machine with synthetic events. Redpanda (Compose service of the
``data`` profile) listens on 127.0.0.1 only; Spark/Delta runs in the Argus image
``argus-spark-delta:3.5`` with ``--network none``; Customer360 serves on loopback.

Scenarios: two batches published with a key per customer; exact re-publications, an identity
conflict, an unknown schema version, malformed JSON and an oversize message in the stream; a
consumer that dies after ingesting without committing its offsets (the next consumer re-reads
and the inbox deduplicates); events that pass the contract but break Silver rules (not a
purchase, three decimals, no order id) quarantined by Spark; a replay of batch 1 that inserts
nothing; batch 2 merged incrementally; Delta Gold reconciled with the PyArrow medallion and
served by Customer360 over HTTP. The topic and the container are removed at the end.
"""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import random
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from cloud360 import customer_activity as activity
from cloud360.activity_medallion import to_gold, to_silver
from cloud360.customer360 import Customer360Handler, HOST, build_snapshot, http_check, record_pipeline
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr18"
STAGING = Path("D:/Claude Temp/staging/cloud360-stream")
JOB = ROOT / "cloud360/labs/spark/activity_delta.py"
SPARK_IMAGE = "argus-spark-delta:3.5"
BOOTSTRAP = "127.0.0.1:19092"
PARTITIONS = 3
TENANTS = ("tenant-0", "tenant-1", "tenant-2")
CUSTOMERS = 40
BATCH_SIZES = (1500, 500)
CRASH_AFTER = 200
REPUBLISHED = 30
START = datetime(2026, 11, 28, tzinfo=timezone.utc)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def compose(*args, timeout=300):
    return subprocess.run(["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT, "--profile", "data", *args],
                          cwd=ROOT, env=lab.environment(), capture_output=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


def synthetic_events(run, rng):
    """Batch 1 covers days 1-2; batch 2 adds late events for day 2 and a new day 3."""
    batches, n = [], 0
    for index, size in enumerate(BATCH_SIZES):
        rows = []
        for _ in range(size):
            n += 1
            day = rng.choice((0, 1)) if index == 0 else rng.choice((1, 2))
            when = START + timedelta(days=day, seconds=rng.randrange(86400), microseconds=rng.randrange(10 ** 6))
            tenant = rng.choice(TENANTS)
            rows.append({
                "event_id": f"evt-{run}-{n:06}", "event_time": when.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "source": "retentiq", "schema_version": activity.CONTRACT, "tenant_id": tenant,
                "customer_id": f"customer-{rng.randrange(CUSTOMERS):03}", "event_type": "purchase",
                "correlation_id": f"corr-{run}-{n:06}",
                "payload": {"order_id": f"order-{run}-{n:06}", "amount": round(rng.uniform(1, 500), 2),
                            "items": rng.randint(1, 5)},
            })
        batches.append(rows)
    return batches


def silver_invalid(run, template):
    """Contract-valid events that Silver must quarantine."""
    base = {key: value for key, value in template.items() if key != "payload"}
    return [
        {**base, "event_id": f"evt-{run}-login", "event_type": "login", "payload": {}},
        {**base, "event_id": f"evt-{run}-precision", "payload": {"order_id": f"order-{run}-p", "amount": 12.345}},
        {**base, "event_id": f"evt-{run}-no-order", "payload": {"amount": 10.0}},
    ]


def stream_noise(run, valid):
    """Messages the inbox must reject or deduplicate: (body, key, expected outcome, reason).

    Re-publications and the identity conflict reuse the original key so they land on the same
    partition after the original; per-partition order is what makes "first wins" deterministic.
    """
    def key(event):
        return f"{event['tenant_id']}:{event['customer_id']}"

    conflict = json.loads(activity.canonical(valid[0]))
    conflict["payload"]["amount"] = round(conflict["payload"]["amount"] + 1, 2)
    unknown = {**valid[1], "event_id": f"evt-{run}-v2", "schema_version": "customer_activity.v2"}
    oversize = {**valid[2], "event_id": f"evt-{run}-big", "payload": {"blob": "x" * (activity.MAX_EVENT_BYTES + 1)}}
    noise = [(activity.canonical(event), key(event), "duplicate", "none") for event in valid[3:3 + REPUBLISHED]]
    noise += [(activity.canonical(conflict), key(valid[0]), "quarantined", "IDENTITY_CONFLICT"),
              (activity.canonical(unknown), "noise", "quarantined", "SCHEMA_REJECTED"),
              (b'{"event_id": "evt-broken", "tenant_id":', "noise", "quarantined", "INVALID_JSON"),
              (activity.canonical(oversize), "noise", "quarantined", "SIZE_LIMIT")]
    return noise


class Proof:
    def __init__(self):
        self.run = uuid4().hex[:12]
        self.run_id = f"cloud360-pr18-stream-{self.run}"
        self.topic = f"cloud360.customer-activity.v1.{self.run}"
        self.group = f"argus-inbox-{self.run}"
        self.checks, self.facts = [], {}
        self.workdir = STAGING / self.run_id

    def check(self, name, ok, **detail):
        self.checks.append({"name": name, "status": "PASS" if ok else "FAIL", **detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return ok

    # ---- broker -------------------------------------------------------------------------
    def broker_up(self):
        from kafka import KafkaAdminClient
        from kafka.admin import NewTopic

        result = compose("up", "-d", "redpanda")
        if result.returncode:
            raise RuntimeError(f"redpanda up failed: {result.stderr.strip()[-200:]}")
        deadline = monotonic() + 90
        while True:
            try:
                self.admin = KafkaAdminClient(bootstrap_servers=BOOTSTRAP, client_id=f"cloud360-{self.run}",
                                              request_timeout_ms=5000)
                break
            except Exception:
                if monotonic() > deadline:
                    raise
                sleep(1)
        self.admin.create_topics([NewTopic(self.topic, PARTITIONS, 1)])
        self.check("topic_created", self.topic in self.admin.list_topics(), partitions=PARTITIONS)

    def publish(self, bodies):
        from kafka import KafkaProducer

        producer = KafkaProducer(bootstrap_servers=BOOTSTRAP, acks="all", linger_ms=5, retries=3,
                                 max_request_size=2 * 1024 * 1024)
        futures = []
        for body, key in bodies:
            futures.append(producer.send(self.topic, value=body, key=key.encode()))
        producer.flush(30)
        offsets = [future.get(timeout=30) for future in futures]
        producer.close()
        return offsets

    def consumer(self):
        """Explicit assignment, resumed from the group's committed offsets.

        Group subscription would make the result depend on rebalance timing: a consumer that dies
        without leaving keeps its partitions until the session times out. Offsets are still stored
        in the group, so commit-after-write and resume-from-commit are what is being tested.
        """
        from kafka import KafkaConsumer, TopicPartition

        consumer = KafkaConsumer(bootstrap_servers=BOOTSTRAP, group_id=self.group, enable_auto_commit=False,
                                 max_partition_fetch_bytes=2 * 1024 * 1024, client_id=f"argus-{self.run}")
        partitions = [TopicPartition(self.topic, p) for p in range(PARTITIONS)]
        consumer.assign(partitions)
        for tp in partitions:
            committed = consumer.committed(tp)
            if committed is None:
                consumer.seek_to_beginning(tp)
            else:
                consumer.seek(tp, committed)
        return consumer

    def consume(self, inbox, limit=None, commit=True, expected=None):
        """Ingest into the inbox, then commit; returns the outcomes in delivery order."""
        consumer, outcomes, deadline = self.consumer(), [], monotonic() + 120
        try:
            while monotonic() < deadline:
                polled = consumer.poll(timeout_ms=1000, max_records=100)
                records = [record for batch in polled.values() for record in batch]
                if records:
                    results = inbox.ingest_many([record.value for record in records])
                    outcomes += [(record.partition, record.offset, outcome, reason)
                                 for record, (outcome, reason) in zip(records, results)]
                if polled and commit:
                    consumer.commit()
                if limit and len(outcomes) >= limit:
                    break
                if expected is not None and len(outcomes) >= expected and not polled:
                    break
        finally:
            consumer.close(autocommit=False)
        return outcomes

    def lag(self):
        from kafka import KafkaConsumer, TopicPartition

        # a group-scoped consumer that never subscribes reads committed offsets without joining
        probe = KafkaConsumer(bootstrap_servers=BOOTSTRAP, group_id=self.group, enable_auto_commit=False,
                              client_id=f"lag-{self.run}")
        try:
            partitions = [TopicPartition(self.topic, p) for p in range(PARTITIONS)]
            ends = probe.end_offsets(partitions)
            done = {tp: probe.committed(tp) or 0 for tp in partitions}
        finally:
            probe.close(autocommit=False)
        return sum(ends[tp] - done[tp] for tp in partitions)

    # ---- spark --------------------------------------------------------------------------
    def spark(self, label, bronze_paths):
        # --network none leaves the container hostname unresolvable; pin Spark to loopback
        args = ["docker", "run", "--rm", "--network", "none", "--hostname", "localhost",
                "-e", "SPARK_LOCAL_IP=127.0.0.1", "--memory", "3g", "--cpus", "2",
                "-v", f"{self.workdir.as_posix()}:/data", SPARK_IMAGE, "python", "/data/job/activity_delta.py",
                "--root", "/data", "--label", label]
        for path in bronze_paths:
            args += ["--bronze", "/data/" + path.relative_to(self.workdir).as_posix()]
        result = subprocess.run(args, env=lab.environment(), capture_output=True, encoding="utf-8", errors="replace",
                                timeout=900)
        if result.returncode:
            raise RuntimeError(f"spark {label} failed: {result.stderr.strip()[-600:]}")
        return json.loads((self.workdir / "out" / f"{label}.json").read_text(encoding="utf-8"))

    def spark_silver(self, label):
        import pyarrow.parquet as pq

        rows = pq.read_table(self.workdir / "out" / f"{label}_silver").to_pylist()
        for row in rows:
            clock = row["event_time"]
            row["event_time"] = clock.replace(tzinfo=timezone.utc) if clock.tzinfo is None else clock
        return sorted(rows, key=lambda row: (row["tenant_id"], row["event_id"]))

    # ---- flow ---------------------------------------------------------------------------
    def execute(self):
        started = utc()
        broker = False
        try:
            lab.require_local_docker()
            lab.stage()
            self.workdir.mkdir(parents=True)
            (self.workdir / "job").mkdir()
            shutil.copy2(JOB, self.workdir / "job" / JOB.name)
            self.facts["spark_image_id"] = subprocess.run(
                ["docker", "image", "inspect", "--format", "{{.Id}}", SPARK_IMAGE], env=lab.environment(),
                capture_output=True, text=True, timeout=60).stdout.strip()
            broker = True
            self.broker_up()
            self.flow()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            if broker:
                self.teardown()
        return self.finish(started)

    def flow(self):
        rng = random.Random(20261203)
        batch1, batch2 = synthetic_events(self.run, rng)
        invalid = silver_invalid(self.run, batch1[0])
        noise = stream_noise(self.run, batch1)
        source, provenance = activity.pinned_source("argus", activity.BRONZE)
        self.facts["argus_bronze_source"] = provenance

        with TemporaryDirectory(prefix="cloud360-stream-") as temp:
            scratch = Path(temp)
            inbox = activity.Inbox(self.workdir / "inbox.sqlite")

            # batch 1 with noise in the stream, keyed by tenant:customer
            first = [(activity.canonical(event), f"{event['tenant_id']}:{event['customer_id']}")
                     for event in batch1 + invalid]
            first += [(body, key) for body, key, _, _ in noise]
            offsets = self.publish(first)
            self.check("batch1_published", len(offsets) == len(first),
                       messages=len(first), partitions=sorted({row.partition for row in offsets}))

            crashed = self.consume(inbox, limit=CRASH_AFTER, commit=False)
            uncommitted_lag = self.lag()
            self.check("consumer_crash_leaves_offsets_uncommitted",
                       len(crashed) >= CRASH_AFTER and uncommitted_lag == len(first),
                       ingested_before_crash=len(crashed), lag=uncommitted_lag)

            resumed = self.consume(inbox, expected=len(first))
            seen = {(partition, offset) for partition, offset, _, _ in crashed}
            again = [outcome for partition, offset, outcome, _ in resumed if (partition, offset) in seen]
            self.check("redelivery_after_crash_is_deduplicated",
                       len(again) == len(crashed) and "accepted" not in again and len(resumed) == len(first),
                       redelivered=len(resumed), replayed_from_crash=len(again),
                       replay_outcomes=sorted(set(again)))
            self.check("consumer_lag_zero_after_commit", self.lag() == 0)

            accepted = inbox.accepted()
            reasons = sorted(inbox.rejected_reasons())
            expected_reasons = sorted(reason for _, _, outcome, reason in noise if outcome == "quarantined")
            self.check("inbox_accepts_each_identity_once", len(accepted) == len(batch1) + len(invalid),
                       accepted=len(accepted))
            self.check("inbox_quarantines_stream_noise", reasons == expected_reasons, reasons=reasons)
            self.facts["ingest_metrics"] = {f"{dict(key)['outcome']}/{dict(key)['reason']}": value
                                            for _, key, value in activity.INGEST.samples()}

            bronze1 = activity.bronze_artifact(inbox, source, scratch, self.workdir / "in/batch1", events=accepted)
            run1 = self.spark("run1", [bronze1])
            self.facts["run1"] = {key: run1[key] for key in ("silver_merge", "silver_rows", "quarantined_this_run",
                                                              "versions", "spark")}
            self.check("spark_quarantines_silver_rule_breaks",
                       run1["quarantined_this_run"] == {"NOT_A_PURCHASE": 1, "AMOUNT_PRECISION": 1,
                                                        "MISSING_ORDER_ID": 1}
                       and run1["silver_rows"] == len(batch1), quarantined=run1["quarantined_this_run"])
            self.check("delta_schema_enforcement_refuses_extra_column",
                       run1["schema_enforcement"]["refused"] and run1["silver_rows_after_probe"] == run1["silver_rows"],
                       probe=run1["schema_enforcement"])

            run2 = self.spark("run2", [bronze1])
            self.check("replay_of_batch1_inserts_nothing",
                       run2["silver_merge"]["inserted"] == 0 and run2["silver_rows"] == len(batch1)
                       and run2["gold_rows"] == run1["gold_rows"] and run2["silver_duplicate_keys"] == 0,
                       inserted=run2["silver_merge"]["inserted"], silver_version=run2["versions"]["silver"])

            # batch 2: new keys only, consumed by the same group from the committed offsets
            second = [(activity.canonical(event), f"{event['tenant_id']}:{event['customer_id']}") for event in batch2]
            self.publish(second)
            before = len(inbox.accepted())
            outcomes = self.consume(inbox, expected=len(second))
            new_events = inbox.accepted()
            known = {(event["tenant_id"], event["event_id"]) for event in accepted}
            delta_events = [event for event in new_events if (event["tenant_id"], event["event_id"]) not in known]
            self.check("batch2_consumed_from_committed_offsets",
                       len(outcomes) == len(second) and len(new_events) - before == len(batch2) and self.lag() == 0,
                       consumed=len(outcomes))
            bronze2 = activity.bronze_artifact(inbox, source, scratch, self.workdir / "in/batch2", events=delta_events)
            run3 = self.spark("run3", [bronze2])
            days = sorted({row["activity_date"] for row in run3["gold_rows"]})
            self.check("batch2_merges_incrementally",
                       run3["silver_merge"]["inserted"] == len(batch2) and
                       run3["silver_rows"] == len(batch1) + len(batch2) and len(days) == 3,
                       inserted=run3["silver_merge"]["inserted"], days=days)
            self.check("delta_time_travel_reads_first_version",
                       run3["time_travel_v0_silver_rows"] == len(batch1), v0_rows=run3["time_travel_v0_silver_rows"])

            # reconciliation with the PyArrow medallion over the same accepted events
            valid = []
            for event in new_events:
                try:
                    to_silver([event])
                except ValueError:
                    continue
                valid.append(event)
            silver = to_silver(valid)
            gold = [{**row, "activity_date": row["activity_date"].isoformat()} for row in to_gold(silver)]
            self.check("delta_gold_matches_pyarrow_medallion",
                       gold == run3["gold_rows"] and len(new_events) - len(valid) == 3,
                       gold_rows=len(gold), pyarrow_rejected=len(new_events) - len(valid))

            spark_silver = self.spark_silver("run3")
            same_silver = [{key: row[key] for key in ("tenant_id", "event_id", "customer_id", "amount_minor",
                                                       "event_time", "activity_date")} for row in spark_silver] == \
                [{key: row[key] for key in ("tenant_id", "event_id", "customer_id", "amount_minor", "event_time",
                                            "activity_date")} for row in silver]
            self.check("delta_silver_matches_pyarrow_row_by_row", same_silver, rows=len(spark_silver))
            self.serve(scratch, spark_silver, gold, new_events)
        self.facts["gold"] = {"rows": len(run3["gold_rows"]),
                              "sha256": sha256(json.dumps(run3["gold_rows"], sort_keys=True).encode()).hexdigest()}

    def serve(self, scratch, silver, gold, events):
        from datetime import date
        from http.server import ThreadingHTTPServer

        typed_gold = [{**row, "activity_date": date.fromisoformat(row["activity_date"])} for row in gold]
        snapshot = scratch / "customer360.sqlite"
        build_snapshot(snapshot, silver, typed_gold)
        record_pipeline(events, silver, typed_gold)
        tenant, customer = silver[0]["tenant_id"], silver[0]["customer_id"]
        rows = [row for row in silver if (row["tenant_id"], row["customer_id"]) == (tenant, customer)]
        expected = {"tenant_id": tenant, "customer_id": customer, "purchases": len(rows),
                    "amount_minor": str(sum(row["amount_minor"] for row in rows)),
                    "active_days": len({row["activity_date"] for row in rows}),
                    "first_purchase_utc": min(row["event_time"] for row in rows).isoformat(timespec="microseconds"),
                    "last_purchase_utc": max(row["event_time"] for row in rows).isoformat(timespec="microseconds"),
                    "source": "verified_bronze_replay"}
        with ThreadingHTTPServer((HOST, 0), Customer360Handler) as server:
            server.database = snapshot.as_uri() + "?mode=ro&immutable=1"
            server.allowed_hosts = set()
            server.example = (tenant, customer)
            try:
                http_check(server, expected)
                ok = True
            except ValueError as error:
                ok, expected = False, {"error": str(error)}
        self.check("customer360_serves_delta_silver", ok, customer=customer, purchases=expected.get("purchases"))

    def teardown(self):
        try:
            self.admin.delete_topics([self.topic])
            sleep(1)
            self.check("topic_removed", self.topic not in self.admin.list_topics())
            self.admin.close()
        except Exception as error:
            self.check("topic_removed", False, error=f"{type(error).__name__}: {str(error)[:200]}")
        result = compose("rm", "--stop", "--force", "-v", "redpanda")
        remaining = [row["name"] for row in lab.status() if row["service"] == "redpanda"]
        self.check("teardown_verified", result.returncode == 0 and not remaining, remaining=remaining)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] == "PASS" for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "Redpanda v25.3.18 on loopback, Argus inbox and Bronze, Spark 3.5 + Delta 3.2 in "
                           "argus-spark-delta:3.5 without network, Customer360 on loopback; synthetic events",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True, default=str).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
