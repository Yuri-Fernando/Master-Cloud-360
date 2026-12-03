"""Argus Bronze Parquet -> Delta Silver/Gold, run inside argus-spark-delta:3.5 with no network.

  python /job/activity_delta.py --root /data --bronze /data/in/batch1.parquet [--bronze ...] --label run1

Rules match cloud360.activity_medallion: one purchase per (tenant_id, event_id), amount with at
most two decimals converted to integer minor units, event_time in UTC. Rows that break a rule go
to a Delta quarantine table with the reason instead of being rounded or dropped silently.

Silver is a MERGE on the identity (insert when not matched), so replaying a batch adds nothing.
Gold is recomputed from Silver and replaced in one Delta commit. Probes recorded per run:
schema enforcement on Silver (an extra column must be refused) and time travel to version 0.
The summary JSON is written to <root>/out/<label>.json; Silver and Gold exports go next to it.
"""

import argparse
import json
from pathlib import Path

from delta import configure_spark_with_delta_pip
from delta.tables import DeltaTable
from pyspark.sql import SparkSession, functions as F, types as T

PAYLOAD = T.StructType([T.StructField("order_id", T.StringType()), T.StructField("amount", T.DecimalType(38, 10)),
                        T.StructField("items", T.LongType())])
MAX_MINOR = 2 ** 63 - 1
KEY = ["tenant_id", "event_id"]


def session():
    builder = (SparkSession.builder.appName("cloud360-activity-delta").master("local[2]")
               .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
               .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.sql.shuffle.partitions", "4")
               .config("spark.sql.legacy.parquet.nanosAsLong", "true")
               .config("spark.sql.parquet.outputTimestampType", "TIMESTAMP_MICROS")
               .config("spark.databricks.delta.schema.autoMerge.enabled", "false")
               .config("spark.ui.enabled", "false"))
    return configure_spark_with_delta_pip(builder).getOrCreate()


def classify(bronze):
    """Parse the payload and attach a quarantine reason (null when the row is valid)."""
    parsed = bronze.withColumn("p", F.from_json("payload_json", PAYLOAD))
    minor = F.col("p.amount") * F.lit(100)
    clock = F.to_timestamp("event_time")
    reason = (F.when(F.col("event_type") != "purchase", "NOT_A_PURCHASE")
              .when(F.col("p.order_id").isNull() | (F.trim("p.order_id") == ""), "MISSING_ORDER_ID")
              .when((F.trim("tenant_id") == "") | (F.trim("customer_id") == ""), "MISSING_IDENTIFIER")
              .when(F.col("p.amount").isNull(), "AMOUNT_NOT_NUMERIC")
              .when((F.col("p.amount") < 0) | (minor > F.lit(MAX_MINOR)), "AMOUNT_OUT_OF_RANGE")
              .when(minor != F.floor(minor), "AMOUNT_PRECISION")
              .when(clock.isNull(), "INVALID_EVENT_TIME"))
    return (parsed.withColumn("reason", reason)
            .withColumn("event_ts", clock)
            .withColumn("amount_minor", minor.cast("long")))


def silver_rows(classified):
    return (classified.where(F.col("reason").isNull())
            .select("tenant_id", "event_id", "customer_id", F.col("p.order_id").alias("order_id"),
                    F.col("event_ts").alias("event_time"), F.to_date("event_ts").alias("activity_date"),
                    "amount_minor", "source", "correlation_id")
            .dropDuplicates(KEY))


def write_silver(spark, path, rows):
    if not DeltaTable.isDeltaTable(spark, path):
        rows.write.format("delta").save(path)
        return {"inserted": rows.count(), "created": True}
    table = DeltaTable.forPath(spark, path)
    before = table.history(1).first()["version"]
    (table.alias("t").merge(rows.alias("s"), "t.tenant_id = s.tenant_id AND t.event_id = s.event_id")
     .whenNotMatchedInsertAll().execute())
    last = table.history(1).first()
    if last["version"] == before:  # a MERGE that changes nothing may not commit a version
        return {"inserted": 0, "created": False, "committed": False}
    return {"inserted": int(last["operationMetrics"].get("numTargetRowsInserted", 0)), "created": False,
            "committed": True}


def write_quarantine(path, classified):
    rows = (classified.where(F.col("reason").isNotNull())
            .select("tenant_id", "event_id", "reason", F.sha2("payload_json", 256).alias("payload_sha256")))
    rows.write.format("delta").mode("append").save(path)
    return {row["reason"]: row["count"] for row in rows.groupBy("reason").count().collect()}


def gold_from(silver):
    return (silver.groupBy("tenant_id", "activity_date")
            .agg(F.count("*").alias("purchases"), F.countDistinct("customer_id").alias("unique_customers"),
                 F.sum("amount_minor").alias("amount_minor"))
            .orderBy("tenant_id", "activity_date"))


def probe_schema_enforcement(spark, path):
    extra = spark.read.format("delta").load(path).limit(1).withColumn("unexpected_column", F.lit("x"))
    try:
        extra.write.format("delta").mode("append").save(path)
    except Exception as error:  # AnalysisException from Delta schema enforcement
        return {"refused": True, "error": type(error).__name__}
    return {"refused": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--bronze", action="append", required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    root = Path(args.root)
    out = root / "out"
    out.mkdir(parents=True, exist_ok=True)
    silver_path, gold_path, quarantine_path = (str(root / "delta" / name) for name in ("silver", "gold", "quarantine"))

    spark = session()
    try:
        bronze = spark.read.parquet(*args.bronze).drop("_ingested_at")
        classified = classify(bronze).cache()
        merge = write_silver(spark, silver_path, silver_rows(classified))
        quarantined = write_quarantine(quarantine_path, classified)
        silver = spark.read.format("delta").load(silver_path)
        gold_from(silver).write.format("delta").mode("overwrite").save(gold_path)
        gold = spark.read.format("delta").load(gold_path).orderBy("tenant_id", "activity_date")

        silver.coalesce(1).write.mode("overwrite").parquet(str(out / f"{args.label}_silver"))
        gold_rows = [{**row.asDict(), "activity_date": row["activity_date"].isoformat()} for row in gold.collect()]
        duplicates = silver.groupBy(*KEY).count().where("count > 1").count()
        summary = {
            "label": args.label, "spark": spark.version, "bronze_rows": bronze.count(),
            "bronze_files": len(args.bronze), "silver_merge": merge, "silver_rows": silver.count(),
            "silver_duplicate_keys": duplicates, "quarantined_this_run": quarantined,
            "gold_rows": gold_rows,
            "versions": {name: DeltaTable.forPath(spark, path).history(1).first()["version"]
                         for name, path in (("silver", silver_path), ("gold", gold_path))},
            "time_travel_v0_silver_rows": spark.read.format("delta").option("versionAsOf", 0)
                                              .load(silver_path).count(),
            "schema_enforcement": probe_schema_enforcement(spark, silver_path),
        }
        summary["silver_rows_after_probe"] = spark.read.format("delta").load(silver_path).count()
    finally:
        spark.stop()
    (out / f"{args.label}.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"label": args.label, "silver_rows": summary["silver_rows"]}))


if __name__ == "__main__":
    main()
