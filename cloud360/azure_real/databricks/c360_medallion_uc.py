# Databricks notebook source
# Cloud 360 · Azure & Databricks Engineering Lab · P1 pilot on REAL Azure Databricks + Unity Catalog.
# Synthetic data generated here (fixed seed); nothing private is uploaded. Result returned via dbutils.notebook.exit.
import json, time
from pyspark.sql import functions as F, Window
from delta.tables import DeltaTable

def arg(name, default):
    try:
        return dbutils.widgets.get(name)
    except Exception:
        return default

CAT = arg("catalog", "dbw_c360_delab")
ROWS = int(arg("rows", "200000"))
# Finding from real run 2: Databricks auto compaction (auto OPTIMIZE after DELETE/MERGE with deletion vectors)
# committed concurrently and raised DELTA_CONCURRENT_WRITE. Lab tables disable it explicitly; production would retry.
# Run 3 showed the session conf is NOT enough on UC managed tables (DBR 18): auto compaction is a TABLE property.
spark.conf.set("spark.databricks.delta.autoCompact.enabled", "false")
res = {"catalog": CAT, "rows": ROWS, "spark_version": spark.version, "checks": {}, "timings_s": {}, "concurrent_retries": []}

def props(table):
    spark.sql(f"ALTER TABLE {table} SET TBLPROPERTIES ('delta.autoOptimize.autoCompact'='false', 'delta.autoOptimize.optimizeWrite'='false')")

def retry(label, fn, attempts=4):
    """Bounded retry for optimistic-concurrency conflicts; every operation passed here is idempotent."""
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if "DELTA_CONCURRENT" not in str(exc) or i == attempts - 1:
                raise
            res["concurrent_retries"].append({"op": label, "attempt": i + 1, "error": str(exc).split(":")[0][:80]})
            time.sleep(2 * (i + 1))
t = lambda: time.perf_counter()

for s in ("c360_bronze", "c360_silver", "c360_gold"):
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CAT}.{s} COMMENT 'cloud360 DE lab (synthetic)'")

# COMMAND ----------
# BRONZE: synthetic transactions (amount in DECIMAL, business dates in America/Sao_Paulo, persisted UTC)
t0 = t()
src = (spark.range(ROWS).withColumnRenamed("id", "txn_id")
       .withColumn("customer_id", F.concat(F.lit("c"), (F.abs(F.xxhash64("txn_id", F.lit(1))) % 20000).cast("string")))
       .withColumn("amount", (F.abs(F.xxhash64("txn_id", F.lit(2))) % 500000 / 100).cast("decimal(12,2)"))
       .withColumn("txn_ts", F.timestamp_seconds(F.lit(1748736000) + F.abs(F.xxhash64("txn_id", F.lit(3))) % (60 * 86400)))
       .withColumn("status", F.when(F.abs(F.xxhash64("txn_id", F.lit(4))) % 10 < 8, "APPROVED").otherwise("DECLINED"))
       .withColumn("_ingest_ts", F.current_timestamp()).withColumn("_source", F.lit("synthetic:c360_pilot")))
src.write.mode("overwrite").saveAsTable(f"{CAT}.c360_bronze.transactions")
props(f"{CAT}.c360_bronze.transactions")
res["timings_s"]["bronze"] = round(t() - t0, 2)

# COMMAND ----------
# SILVER via CDC MERGE: updates/deletes ordered by seq; a late (older) event must not overwrite newer state
t0 = t()
silver = f"{CAT}.c360_silver.transactions"
spark.table(f"{CAT}.c360_bronze.transactions").drop("_ingest_ts", "_source").withColumn("seq", F.lit(1)).write.mode("overwrite").saveAsTable(silver)
props(silver)
cdc = (spark.table(silver).where("txn_id % 50 = 0").select("txn_id", "customer_id", (F.col("amount") + 1).cast("decimal(12,2)").alias("amount"),
       "txn_ts", "status").withColumn("seq", F.lit(3)).withColumn("op", F.when(F.col("txn_id") % 100 == 0, "D").otherwise("U")))
late = cdc.where("op = 'U'").withColumn("seq", F.lit(2)).withColumn("amount", F.lit(0).cast("decimal(12,2)"))  # stale, must lose
events = cdc.unionByName(late)
latest = events.withColumn("rn", F.row_number().over(Window.partitionBy("txn_id").orderBy(F.desc("seq")))).where("rn = 1").drop("rn")
retry("merge_cdc", lambda: DeltaTable.forName(spark, silver).alias("t").merge(latest.alias("s"), "t.txn_id = s.txn_id")
 .whenMatchedDelete(condition="s.op = 'D' AND s.seq > t.seq")
 .whenMatchedUpdate(condition="s.op = 'U' AND s.seq > t.seq", set={"amount": "s.amount", "seq": "s.seq"}).execute())
n_del = ROWS // 100
res["checks"]["cdc_deletes_applied"] = spark.table(silver).count() == ROWS - n_del
res["checks"]["late_event_lost"] = spark.table(silver).where("seq = 3 AND amount = 0").count() == 0
res["timings_s"]["silver_merge"] = round(t() - t0, 2)

# COMMAND ----------
# GOLD + the interview filter: amount > 1000.00, APPROVED, last 30 calendar days inclusive of as_of (BRT)
t0 = t()
as_of = "2025-07-30"
tx = spark.table(silver).withColumn("business_date_brt", F.to_date(F.from_utc_timestamp("txn_ts", "America/Sao_Paulo")))
flt = tx.where((F.col("amount") > F.lit(1000).cast("decimal(12,2)")) & (F.col("status") == "APPROVED")
               & F.col("business_date_brt").between(F.date_sub(F.lit(as_of).cast("date"), 29), F.lit(as_of).cast("date")))
flt.write.mode("overwrite").saveAsTable(f"{CAT}.c360_gold.high_value_30d")
props(f"{CAT}.c360_gold.high_value_30d")
per_cust = flt.groupBy("customer_id").agg(F.sum("amount").alias("total"), F.count("*").alias("n")).where("total > 1000")
per_cust.write.mode("overwrite").saveAsTable(f"{CAT}.c360_gold.customer_totals_30d")
sql_n = spark.sql(f"""SELECT count(*) c FROM {silver} WHERE amount > 1000.00 AND status='APPROVED'
  AND to_date(from_utc_timestamp(txn_ts,'America/Sao_Paulo')) BETWEEN date_sub(DATE'{as_of}',29) AND DATE'{as_of}'""").first().c
res["filter"] = {"as_of_brt": as_of, "rows": spark.table(f"{CAT}.c360_gold.high_value_30d").count(), "sql_rows": sql_n,
                 "customers_over_1000": spark.table(f"{CAT}.c360_gold.customer_totals_30d").count()}
res["checks"]["dataframe_equals_sql"] = res["filter"]["rows"] == sql_n
res["timings_s"]["gold"] = round(t() - t0, 2)

# COMMAND ----------
# DELTA RECOVERY on a lab table: bad DELETE -> DESCRIBE HISTORY -> VERSION AS OF -> RESTORE
t0 = t()
g = f"{CAT}.c360_gold.high_value_30d"
before = spark.table(g).count()
v_before = spark.sql(f"DESCRIBE HISTORY {g}").agg(F.max("version")).first()[0]
retry("bad_delete", lambda: spark.sql(f"DELETE FROM {g} WHERE amount > 2000"))
after_bad = spark.table(g).count()
hist = [r.asDict() for r in spark.sql(f"DESCRIBE HISTORY {g}").select("version", "operation").orderBy("version").collect()]
tt = spark.read.option("versionAsOf", v_before).table(g).count()
retry("restore", lambda: spark.sql(f"RESTORE TABLE {g} TO VERSION AS OF {v_before}"))
res["recovery"] = {"rows_before": before, "rows_after_bad_delete": after_bad, "time_travel_rows": tt,
                   "rows_after_restore": spark.table(g).count(), "history": hist, "rto_s": round(t() - t0, 2)}
res["checks"]["restore_equals_before"] = res["recovery"]["rows_after_restore"] == before and tt == before

# COMMAND ----------
# UNITY CATALOG: three-level names, owner, table comment/tag, grant to account group, information_schema lineage-able
spark.sql(f"COMMENT ON TABLE {g} IS 'synthetic high-value approved txns, last 30d BRT'")
try:
    spark.sql(f"GRANT SELECT ON TABLE {CAT}.c360_gold.customer_totals_30d TO `account users`")
    grants = [r.asDict() for r in spark.sql(f"SHOW GRANTS ON TABLE {CAT}.c360_gold.customer_totals_30d").collect()]
    res["uc"] = {"grants": [{k: str(v) for k, v in x.items()} for x in grants]}
    res["checks"]["uc_grant_visible"] = any("SELECT" in str(x) and "account users" in str(x) for x in grants)
except Exception as exc:  # recorded, never hidden
    res["uc"] = {"grant_error": str(exc)[:300]}
    res["checks"]["uc_grant_visible"] = False
res["uc"]["tables"] = [r.asDict() for r in spark.sql(f"""SELECT table_schema, table_name, table_type, data_source_format
  FROM {CAT}.information_schema.tables WHERE table_schema LIKE 'c360_%' ORDER BY 1,2""").collect()]
res["ok"] = all(res["checks"].values())
dbutils.notebook.exit(json.dumps(res, default=str))
