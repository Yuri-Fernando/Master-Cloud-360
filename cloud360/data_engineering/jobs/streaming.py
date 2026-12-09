"""Structured Streaming: watermark, late events, deduplication, checkpoint restart and idempotent replay.

Source: JSON files dropped in 3 batches (file source; a Kafka/Event Hubs source has the same semantics but no
broker runs here: --network none, recorded as a limitation). Trigger.AvailableNow per batch = a restart each time.

Q1 windowed aggregate: 5-minute tumbling windows, watermark 5 minutes, append mode -> Delta.
   Late events older than the watermark are dropped: numRowsDroppedByWatermark vs the count we injected.
Q2 upsert via foreachBatch MERGE by event_id (+ dropDuplicatesWithinWatermark) -> Delta silver.
   Replay drill: delete the checkpoint and reprocess everything: MERGE keeps the row count; a plain append
   sink (Q3) duplicates it.
"""
import argparse
import json
import os
import shutil
from datetime import datetime, timedelta, timezone

from pyspark.sql import functions as F
from pyspark.sql import types as T

from common import DATA, spark_session, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
args = parser.parse_args()
spark = spark_session("streaming", cores=4, shuffle_partitions=4)
from delta.tables import DeltaTable  # noqa: E402

root = f"{DATA}/stream"
shutil.rmtree(root, ignore_errors=True)
inbox = f"{root}/inbox"
os.makedirs(inbox)
schema = T.StructType([T.StructField("event_id", T.StringType()), T.StructField("customer_id", T.StringType()),
                       T.StructField("event_ts", T.TimestampType()), T.StructField("amount", T.DoubleType())])
t0 = datetime(2025, 6, 30, 13, 0, tzinfo=timezone.utc)
res = {"job": "streaming", "watermark": "5 minutes", "window": "5 minutes", "batches": []}


def drop(batch_no, events):
    with open(f"{inbox}/batch_{batch_no}.json", "w") as handle:
        for e in events:
            handle.write(json.dumps({**e, "event_ts": e["event_ts"].strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")


def ev(i, minute, amount=10.0):
    return {"event_id": f"e{i}", "customer_id": f"c{i % 7}", "event_ts": t0 + timedelta(minutes=minute, seconds=i % 50), "amount": amount}


batch1 = [ev(i, i % 10) for i in range(0, 200)]                     # 13:00-13:10
batch2 = [ev(i, 10 + i % 10) for i in range(200, 400)]              # 13:10-13:20 -> watermark moves to ~13:15
late_dropped = [ev(i, 1) for i in range(400, 420)]                  # 13:01: window [13:00,13:05) already closed
late_accepted = [ev(i, 16) for i in range(420, 430)]                # 13:16: still inside the watermark
batch3 = late_dropped + late_accepted + batch2[:30]                 # + 30 exact duplicates of batch 2
injected = {"late_beyond_watermark": len(late_dropped), "late_within_watermark": len(late_accepted), "duplicates": 30}


def q1():
    stream = spark.readStream.schema(schema).json(inbox)
    agg = (stream.withWatermark("event_ts", "5 minutes").groupBy(F.window("event_ts", "5 minutes"))
           .agg(F.count("*").alias("n"), F.sum("amount").alias("total")))
    q = (agg.writeStream.format("delta").outputMode("append").option("checkpointLocation", f"{root}/chk_q1")
         .trigger(availableNow=True).start(f"{root}/agg"))
    q.awaitTermination()
    return [p for p in q.recentProgress]


def upsert(batch_df, batch_id):
    target = f"{root}/silver"
    latest = batch_df.dropDuplicates(["event_id"])
    if not DeltaTable.isDeltaTable(spark, target):
        latest.limit(0).write.format("delta").save(target)
    (DeltaTable.forPath(spark, target).alias("t").merge(latest.alias("s"), "t.event_id = s.event_id")
     .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())


def q2(checkpoint):
    stream = spark.readStream.schema(schema).json(inbox).withWatermark("event_ts", "5 minutes").dropDuplicatesWithinWatermark(["event_id"])
    q = stream.writeStream.foreachBatch(upsert).option("checkpointLocation", checkpoint).trigger(availableNow=True).start()
    q.awaitTermination()


def q3(checkpoint):
    q = (spark.readStream.schema(schema).json(inbox).writeStream.format("delta").option("checkpointLocation", checkpoint)
         .trigger(availableNow=True).start(f"{root}/append_only"))
    q.awaitTermination()


dropped_total = 0
for n, batch in enumerate([batch1, batch2, batch3], start=1):
    drop(n, batch)
    progress = q1()
    q2(f"{root}/chk_q2")
    q3(f"{root}/chk_q3")
    as_dict = [p if isinstance(p, dict) else json.loads(p.json) for p in progress]  # pyspark 3.5 returns dicts
    dropped = sum(op.get("numRowsDroppedByWatermark", 0) for p in as_dict for op in p.get("stateOperators", []))
    dropped_total += dropped
    res["batches"].append({"batch": n, "events": len(batch), "rows_dropped_by_watermark": dropped,
                           "silver_rows": spark.read.format("delta").load(f"{root}/silver").count(),
                           "append_only_rows": spark.read.format("delta").load(f"{root}/append_only").count()})

unique_ids = len({e["event_id"] for e in batch1 + batch2 + batch3})
silver_before_replay = spark.read.format("delta").load(f"{root}/silver").count()
append_before_replay = spark.read.format("delta").load(f"{root}/append_only").count()
shutil.rmtree(f"{root}/chk_q2"); shutil.rmtree(f"{root}/chk_q3")  # lost checkpoints -> full reprocessing
q2(f"{root}/chk_q2")
q3(f"{root}/chk_q3")
agg_rows = spark.read.format("delta").load(f"{root}/agg")
res["injected"] = injected
res["watermark"] = {"rows_dropped_by_watermark": dropped_total, "expected_at_least": injected["late_beyond_watermark"],
                    "closed_windows_emitted": agg_rows.count(),
                    "window_13_00_count": agg_rows.where(F.col("window.start") == F.lit("2025-06-30 13:00:00").cast("timestamp")).select("n").first()[0]}
silver_after = spark.read.format("delta").load(f"{root}/silver")
res["replay"] = {"unique_event_ids": unique_ids, "silver_before": silver_before_replay,
                 "silver_after_replay": silver_after.count(),
                 "silver_duplicate_ids_after_replay": silver_after.count() - silver_after.select("event_id").distinct().count(),
                 "note": "a full replay in ONE micro-batch starts with no watermark, so events dropped as late on the "
                         "first pass are accepted now; MERGE guarantees no duplicates, not identical late-data decisions",
                 "append_only_before": append_before_replay,
                 "append_only_after_replay": spark.read.format("delta").load(f"{root}/append_only").count()}
res["limitations"] = ["file source instead of Kafka/Event Hubs (no broker, --network none)",
                      "append mode emits a window only after the watermark passes its end: the last windows stay open"]
w, r = res["watermark"], res["replay"]
res["watermark"]["metric_semantics"] = ("numRowsDroppedByWatermark counts rows reaching the state store AFTER partial "
                                        "aggregation: the 20 late events of one window arrive as 1 partial row")
res["checks"] = {"late_events_dropped": w["rows_dropped_by_watermark"] >= 1,
                 "silver_no_duplicates_after_replay": r["silver_duplicate_ids_after_replay"] == 0,
                 "silver_replay_bounded_by_unique_ids": r["silver_after_replay"] <= unique_ids,
                 "append_duplicates_on_replay": r["append_only_after_replay"] > r["append_only_before"],
                 "window_1300_excludes_late": w["window_13_00_count"] == sum(1 for e in batch1 if e["event_ts"] < t0 + timedelta(minutes=5))}
res["ok"] = all(res["checks"].values())
write_result(args.out, res)
spark.stop()
