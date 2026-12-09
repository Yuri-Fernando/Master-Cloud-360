"""Medallion pipeline (Spark 3.5 + Delta 3.2, local, offline) for the integrated credit case.

landing (raw files) -> bronze (Delta, append-only, idempotent by source file + position)
                    -> silver (typed, validated, quarantine, dedup, schema evolution, CDC MERGE with tombstones)
                    -> gold   (point-in-time credit features + label + monthly monitoring) -> export Parquet

Run twice in the same work dir to prove idempotency: the second run must add 0 bronze rows and leave Gold equal.
"""
import argparse
import glob
import os

from pyspark.sql import Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from common import DATA, measured, spark_session, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--drift-from-page", type=int, required=True)
parser.add_argument("--run_date", default=None)
args = parser.parse_args()

LAKE = f"{DATA}/lake"
cores = int(os.environ.get("LAB_CORES", "4"))
spark = spark_session("medallion", cores=cores, shuffle_partitions=cores * 2)
from delta.tables import DeltaTable  # noqa: E402  (jar on the classpath only after the session exists)

res = {"job": "medallion", "run_date": args.run_date, "layers": {}, "checks": {}}


def table(name):
    return f"{LAKE}/{name}"


def exists(name):
    return DeltaTable.isDeltaTable(spark, table(name))


def bronze_append(df, name, key_cols):
    """Idempotent append: rows already present (by key) are not inserted again."""
    df = df.withColumn("_bronze_loaded_at", F.current_timestamp())
    if not exists(name):
        df.write.format("delta").save(table(name))
        return df.count()
    before = spark.read.format("delta").load(table(name)).count()
    cond = " AND ".join(f"t.{c} = s.{c}" for c in key_cols)
    DeltaTable.forPath(spark, table(name)).alias("t").merge(df.alias("s"), cond).whenNotMatchedInsertAll().execute()
    return spark.read.format("delta").load(table(name)).count() - before


# ---------------------------------------------------------------- BRONZE
envelope = T.StructType([T.StructField("page", T.IntegerType()), T.StructField("sha256", T.StringType()),
                         T.StructField("ingested_at", T.StringType()),
                         T.StructField("records", T.ArrayType(T.StringType()))])  # objects kept as raw JSON text
with measured(spark, "bronze", res) as m:
    raw = (spark.read.text("/work/landing/applications/page_*.json", wholetext=True)
           .withColumn("source_file", F.element_at(F.split(F.input_file_name(), "/"), -1))
           .withColumn("env", F.from_json("value", envelope)))
    apps = raw.select("source_file", "env.page", "env.sha256", "env.ingested_at",
                      F.posexplode("env.records").alias("pos", "raw_json"))
    added = {"applications": bronze_append(apps, "bronze/applications", ["source_file", "pos"])}
    st = spark.read.parquet("/work/sources/statements.parquet").withColumn("source_file", F.lit("statements.parquet"))
    added["statements"] = bronze_append(st, "bronze/statements", ["statement_id"])
    cdc = (spark.read.json("/work/sources/payments_cdc/batch_*.jsonl")
           .withColumn("source_file", F.element_at(F.split(F.input_file_name(), "/"), -1))
           .withColumn("event_hash", F.sha2(F.to_json(F.struct("payment_id", "seq", "op", "dpd", "due_ts")), 256)))
    added["payments_cdc"] = bronze_append(cdc, "bronze/payments_cdc", ["source_file", "event_hash"])
    out = spark.read.option("header", True).option("inferSchema", True).csv("/work/sources/outcomes.csv")
    added["outcomes"] = bronze_append(out, "bronze/outcomes", ["request_id"])
    m["rows_added"] = added
res["layers"]["bronze"] = {n: spark.read.format("delta").load(table(f"bronze/{n}")).count()
                           for n in ["applications", "statements", "payments_cdc", "outcomes"]}
res["layers"]["bronze_rows_added_this_run"] = added

# ---------------------------------------------------------------- SILVER: applications
app_schema = T.StructType([
    T.StructField("request_id", T.StringType()), T.StructField("customer_id", T.StringType()),
    T.StructField("applied_at", T.StringType()), T.StructField("group", T.StringType()),
    T.StructField("channel", T.StringType()),
    T.StructField("applicant", T.StructType([
        T.StructField("income", T.StructType([T.StructField("monthly_brl", T.StringType())])),  # number OR string
        T.StructField("tenure_years", T.DoubleType())])),
    T.StructField("liabilities", T.StructType([T.StructField("monthly_debt_brl", T.StringType())]))])

with measured(spark, "silver_applications", res) as m:
    b = spark.read.format("delta").load(table("bronze/applications"))
    p = b.withColumn("r", F.from_json("raw_json", app_schema)).select(
        "page", "pos", "ingested_at", "source_file",
        F.col("r.request_id").alias("request_id"), F.col("r.customer_id").alias("customer_id"),
        F.to_timestamp("r.applied_at", "yyyy-MM-dd'T'HH:mm:ss'Z'").alias("applied_at"),
        F.col("r.group").alias("group"), F.col("r.channel").alias("channel"),
        F.col("r.applicant.income.monthly_brl").cast("decimal(18,2)").alias("monthly_income_brl"),
        F.col("r.liabilities.monthly_debt_brl").cast("decimal(18,2)").alias("monthly_debt_brl"),
        F.col("r.applicant.tenure_years").alias("tenure_years"))
    reason = (F.when(F.col("request_id").isNull(), "missing_request_id")
              .when(F.col("applied_at").isNull(), "bad_timestamp")
              .when(F.col("monthly_income_brl").isNull(), "missing_income")
              .when(F.col("monthly_income_brl") <= 0, "non_positive_income")
              .when(F.col("monthly_debt_brl") < 0, "negative_debt")
              .when(F.col("tenure_years").isNull() | (F.col("tenure_years") < 0), "bad_tenure"))
    p = p.withColumn("dq_reason", reason)
    quarantine = p.where("dq_reason IS NOT NULL")
    quarantine.write.format("delta").mode("overwrite").save(table("silver/applications_quarantine"))
    valid = p.where("dq_reason IS NULL")
    w = Window.partitionBy("request_id").orderBy("page", "pos")
    ranked = valid.withColumn("rn", F.row_number().over(w))
    dedup = (ranked.where("rn = 1").drop("rn", "dq_reason")
             .withColumn("application_date_brt", F.to_date(F.from_utc_timestamp("applied_at", "America/Sao_Paulo"))))
    base_cols = ["request_id", "customer_id", "applied_at", "application_date_brt", "group",
                 "monthly_income_brl", "monthly_debt_brl", "tenure_years", "page"]
    # schema evolution, shown in two increments: pages before the drift have no `channel`; the second MERGE adds it
    target = table("silver/applications")
    first = dedup.where(F.col("page") < args.drift_from_page).select(*base_cols)
    second = dedup.where(F.col("page") >= args.drift_from_page).select(*base_cols, "channel")
    if not exists("silver/applications"):
        first.write.format("delta").save(target)
    cols_before = spark.read.format("delta").load(target).columns
    spark.conf.set("spark.databricks.delta.schema.autoMerge.enabled", "true")
    for part in (first, second):
        (DeltaTable.forPath(spark, target).alias("t").merge(part.alias("s"), "t.request_id = s.request_id")
         .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())
    spark.conf.set("spark.databricks.delta.schema.autoMerge.enabled", "false")
    silver_apps = spark.read.format("delta").load(target)
    m["rows"] = silver_apps.count()
res["layers"]["silver_applications"] = {
    "bronze_records": b.count(), "valid_unique": silver_apps.count(),
    "quarantined": quarantine.count(),
    "quarantine_by_reason": {r["dq_reason"]: r["count"] for r in quarantine.groupBy("dq_reason").count().collect()},
    "duplicates_removed": valid.count() - dedup.count(),
    "schema_before": cols_before, "schema_after": silver_apps.columns,
    "rows_with_channel": silver_apps.where("channel IS NOT NULL").count()}
s = res["layers"]["silver_applications"]
res["checks"]["applications_reconcile"] = s["bronze_records"] == s["valid_unique"] + s["quarantined"] + s["duplicates_removed"]

# ---------------------------------------------------------------- SILVER: statements
with measured(spark, "silver_statements", res) as m:
    stb = spark.read.format("delta").load(table("bronze/statements"))
    sts = (stb.dropDuplicates(["statement_id"]).where("limit_brl > 0")
           .withColumn("utilization", F.col("balance_brl") / F.col("limit_brl"))
           .select("statement_id", "customer_id", "statement_ts", "limit_brl", "balance_brl", "utilization"))
    sts.write.format("delta").mode("overwrite").save(table("silver/statements"))
    m["rows"] = spark.read.format("delta").load(table("silver/statements")).count()

# ---------------------------------------------------------------- SILVER: payments via CDC MERGE (ordered, tombstones)
with measured(spark, "silver_payments_cdc", res) as m:
    ev = spark.read.format("delta").load(table("bronze/payments_cdc"))
    ev_unique = ev.dropDuplicates(["payment_id", "seq"])
    target = table("silver/payments")
    schema_cols = ["payment_id", "customer_id", "due_ts", "dpd", "seq", "op"]
    if not exists("silver/payments"):
        spark.createDataFrame([], "payment_id string, customer_id string, due_ts timestamp, dpd bigint, seq bigint, op string, is_deleted boolean") \
            .write.format("delta").save(target)
    batches = sorted(r["source_file"] for r in ev_unique.select("source_file").distinct().collect())
    for name in batches:  # arrival order; a late event carries an older seq and must NOT overwrite newer state
        batch = ev_unique.where(F.col("source_file") == name)
        latest = (batch.withColumn("rn", F.row_number().over(Window.partitionBy("payment_id").orderBy(F.desc("seq"))))
                  .where("rn = 1").select(*schema_cols)
                  .withColumn("due_ts", F.to_timestamp("due_ts")).withColumn("is_deleted", F.col("op") == "D"))
        (DeltaTable.forPath(spark, target).alias("t").merge(latest.alias("s"), "t.payment_id = s.payment_id")
         .whenMatchedUpdateAll(condition="s.seq > t.seq")
         .whenNotMatchedInsertAll().execute())
    pay = spark.read.format("delta").load(target)
    m["rows"] = pay.count()
    # what a naive "last arrival wins" load (no seq guard, hard deletes) would have produced, for comparison
    arrival = Window.partitionBy("payment_id").orderBy(F.col("source_file").desc(), F.col("seq").desc())
    naive = ev_unique.withColumn("rn", F.row_number().over(arrival)).where("rn = 1")
    truth_final = ev_unique.withColumn("rn", F.row_number().over(Window.partitionBy("payment_id").orderBy(F.desc("seq")))).where("rn = 1")
    diff = naive.alias("n").join(truth_final.alias("t"), "payment_id").where("n.seq <> t.seq").count()
res["layers"]["silver_payments"] = {"bronze_events": ev.count(), "exact_duplicates_removed": ev.count() - ev_unique.count(),
                                    "batches_applied_in_arrival_order": len(batches), "rows_incl_tombstones": pay.count(),
                                    "tombstones": pay.where("is_deleted").count(),
                                    "naive_last_arrival_wrong_rows": diff}
res["checks"]["cdc_matches_seq_order"] = (
    pay.alias("p").join(truth_final.alias("t"), "payment_id").where("p.seq <> t.seq").count() == 0)

# ---------------------------------------------------------------- GOLD: point-in-time features
with measured(spark, "gold_features", res) as m:
    a = spark.read.format("delta").load(table("silver/applications"))
    stm = spark.read.format("delta").load(table("silver/statements"))
    pay_live = spark.read.format("delta").load(table("silver/payments")).where("NOT is_deleted")
    last_stmt = (a.select("request_id", "customer_id", "applied_at").alias("a")
                 .join(stm.alias("s"), (F.col("a.customer_id") == F.col("s.customer_id")) & (F.col("s.statement_ts") < F.col("a.applied_at")))
                 .withColumn("rn", F.row_number().over(Window.partitionBy("a.request_id").orderBy(F.desc("s.statement_ts"))))
                 .where("rn = 1").select(F.col("a.request_id").alias("request_id"), F.col("s.utilization").alias("utilization")))
    leaky_stmt = (a.select("request_id", "customer_id").alias("a").join(stm.alias("s"), "customer_id")
                  .withColumn("rn", F.row_number().over(Window.partitionBy("a.request_id").orderBy(F.desc("s.statement_ts"))))
                  .where("rn = 1").select("request_id", F.col("utilization").alias("utilization_leaky")))
    delinq = (a.select("request_id", "customer_id", "applied_at").alias("a")
              .join(pay_live.alias("p"), (F.col("a.customer_id") == F.col("p.customer_id"))
                    & (F.col("p.due_ts") < F.col("a.applied_at"))
                    & (F.col("p.due_ts") >= F.col("a.applied_at") - F.expr("INTERVAL 730 DAYS")), "left")
              .groupBy("a.request_id").agg(F.sum(F.when(F.col("p.dpd") >= 30, 1).otherwise(0)).alias("delinquencies")))
    labels = spark.read.format("delta").load(table("bronze/outcomes")).select("request_id", "default_12m", "maturity_month")
    gold = (a.join(last_stmt, "request_id", "left").join(leaky_stmt, "request_id", "left")
            .join(delinq, "request_id", "left").join(labels, "request_id", "left")
            .select("request_id", "customer_id", "applied_at", "application_date_brt", "group",
                    (F.col("monthly_debt_brl") / F.col("monthly_income_brl")).cast("double").alias("debt_ratio"),
                    F.coalesce("delinquencies", F.lit(0)).cast("double").alias("delinquencies"),
                    "utilization", (F.col("monthly_income_brl") * 12 / 1000).cast("double").alias("income_k"),
                    "tenure_years", "default_12m", "maturity_month", "utilization_leaky")
            .withColumn("feature_as_of", F.col("applied_at")))
    gold.write.format("delta").mode("overwrite").save(table("gold/credit_features"))
    g = spark.read.format("delta").load(table("gold/credit_features"))
    g.drop("utilization_leaky").coalesce(2).write.mode("overwrite").parquet("/work/export/gold_credit_features")
    mon = (g.withColumn("application_month", F.date_format(F.from_utc_timestamp("applied_at", "America/Sao_Paulo"), "yyyy-MM"))
           .groupBy("application_month").agg(F.count("*").alias("applications"),
                                             F.avg("default_12m").alias("default_rate"),
                                             F.avg("utilization").alias("mean_utilization"),
                                             F.avg("debt_ratio").alias("mean_debt_ratio"),
                                             F.avg("delinquencies").alias("mean_delinquencies")))
    mon.write.format("delta").mode("overwrite").save(table("gold/credit_monitoring_monthly"))
    m["rows"] = g.count()
res["layers"]["gold"] = {
    "rows": g.count(), "missing_utilization": g.where("utilization IS NULL").count(),
    "missing_label": g.where("default_12m IS NULL").count(),
    "leaky_join_would_change_utilization": g.where(F.abs(F.col("utilization") - F.col("utilization_leaky")) > 1e-9).count(),
    "monitoring_months": [r.asDict() for r in spark.read.format("delta").load(table("gold/credit_monitoring_monthly")).orderBy("application_month").collect()]}
res["history"] = {name: [r.asDict() for r in spark.sql(f"DESCRIBE HISTORY delta.`{table(name)}`")
                         .select("version", "operation").orderBy("version").collect()]
                  for name in ["bronze/applications", "silver/applications", "silver/payments", "gold/credit_features"]}
res["ok"] = all(x["status"] == "OK" for x in res["measurements"]) and all(res["checks"].values())
write_result(args.out, res)
spark.stop()
if not res["ok"]:
    raise SystemExit(2)  # a failed check FAILS the task, so downstream run_if=ALL_SUCCESS does not commit
