"""Notebook 07: Delta Lake disaster recovery drills (local Delta 3.2.1, Spark in-memory session catalog).

Incidents, each with detection, recovery, verification by checksum, RTO (measured wall time) and RPO:
A. external table DROPped      -> files survive -> CREATE TABLE ... LOCATION -> same data + same history
B. managed table DROPped       -> files deleted (on a DISPOSABLE table): Delta alone cannot recover; needs
                                  storage soft delete / backup / UC UNDROP (documented, not emulated)
C. bad DELETE on managed table -> DESCRIBE HISTORY -> VERSION AS OF -> two recoveries compared:
                                  RESTORE (loses later good commits)  vs  surgical MERGE (keeps them)
D. VACUUM RETAIN 0 HOURS        -> only on a DISPOSABLE copy: time travel to old versions breaks (why we never
                                  VACUUM real data during an incident)
E. SHALLOW CLONE                -> attempted; recorded as supported or not in this OSS version

Catalog caveat: the local catalog is Spark's in-memory session catalog, not Hive Metastore nor Unity Catalog.
"""
import argparse
import os
import time

from pyspark.sql import functions as F

from common import DATA, spark_session, transactions, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--rows", type=int, default=200_000)
args = parser.parse_args()
spark = spark_session("delta_recovery", cores=4, shuffle_partitions=8)
res = {"job": "delta_recovery", "rows": args.rows, "catalog": "spark in-memory session catalog (not HMS/UC)", "incidents": {}}
import shutil  # noqa: E402
# the in-memory catalog forgets tables between runs but managed files stay on the volume: start clean
for leftover in (f"{DATA}/warehouse/bank.db", f"{DATA}/ext", f"{DATA}/scratch_vacuum"):
    shutil.rmtree(leftover, ignore_errors=True)
spark.sql("CREATE DATABASE IF NOT EXISTS bank")
for t in ("loans", "loans_ext", "scratch_managed", "scratch_vacuum", "loans_clone"):
    spark.sql(f"DROP TABLE IF EXISTS bank.{t}")


def checksum(table_or_df):
    df = spark.table(table_or_df) if isinstance(table_or_df, str) else table_or_df
    r = df.agg(F.count("*").alias("n"), F.sum("amount").alias("s"),
               F.sum(F.crc32(F.col("txn_id").cast("string"))).alias("h")).first()
    return {"rows": r["n"], "sum_amount": str(r["s"]), "id_hash": int(r["h"] or 0)}


def files(path):
    return sum(len([f for f in names if f.endswith(".parquet")]) for _, _, names in os.walk(path)) if os.path.exists(path) else 0


data = transactions(spark, args.rows)
data.write.format("delta").saveAsTable("bank.loans")  # managed
ext_path = f"{DATA}/ext/loans"
data.write.format("delta").mode("overwrite").save(ext_path)
spark.sql(f"CREATE TABLE bank.loans_ext USING DELTA LOCATION '{ext_path}'")
managed_path = spark.sql("DESCRIBE DETAIL bank.loans").first()["location"].replace("file:", "")
res["setup"] = {"managed_location": managed_path, "external_location": ext_path, "baseline": checksum("bank.loans"),
                "properties": {r["key"]: r["value"] for r in spark.sql("SHOW TBLPROPERTIES bank.loans").collect()}}

# A. external DROP
base = checksum("bank.loans_ext")
hist_before = spark.sql(f"DESCRIBE HISTORY delta.`{ext_path}`").count()
spark.sql("DROP TABLE bank.loans_ext")
files_after_drop = files(ext_path)
t0 = time.perf_counter()
spark.sql(f"CREATE TABLE bank.loans_ext USING DELTA LOCATION '{ext_path}'")
after = checksum("bank.loans_ext")
res["incidents"]["A_external_drop"] = {
    "files_after_drop": files_after_drop, "recovered": after == base, "rto_s": round(time.perf_counter() - t0, 3),
    "rpo": "0 (only metadata was lost)", "history_versions_preserved": spark.sql(f"DESCRIBE HISTORY delta.`{ext_path}`").count() == hist_before}

# B. managed DROP on a disposable table
data.limit(1000).write.format("delta").saveAsTable("bank.scratch_managed")
scratch_path = spark.sql("DESCRIBE DETAIL bank.scratch_managed").first()["location"].replace("file:", "")
before_files = files(scratch_path)
spark.sql("DROP TABLE bank.scratch_managed")
res["incidents"]["B_managed_drop_disposable"] = {
    "files_before": before_files, "files_after_drop": files(scratch_path), "path_exists_after": os.path.exists(scratch_path),
    "recoverable_with_delta_alone": False,
    "real_world_recovery": "storage soft delete / snapshots (ADLS Gen2), backups, or UNDROP TABLE for UC managed tables "
                           "(Databricks feature, documented only: not available in OSS Delta)"}

# C. bad DELETE on the managed table, then a GOOD append after it
v_good = spark.sql("DESCRIBE HISTORY bank.loans").agg(F.max("version")).first()[0]
spark.sql("DELETE FROM bank.loans WHERE amount > 100")  # the mistake (meant > 100000)
deleted = base["rows"] - spark.table("bank.loans").count()
late_good = transactions(spark, 500, seed=999).withColumn("txn_id", F.col("txn_id") + 10_000_000)
late_good.write.format("delta").mode("append").saveAsTable("bank.loans")
hist = [r.asDict() for r in spark.sql("DESCRIBE HISTORY bank.loans").select("version", "operation", "operationMetrics").orderBy("version").collect()]
bad_version = next(h["version"] for h in hist if h["operation"] == "DELETE")
expected_surgical = checksum(spark.read.format("delta").option("versionAsOf", v_good).table("bank.loans").unionByName(late_good))
# C1 surgical repair: re-insert rows that existed at v_good and are missing now (keeps the later good commit)
t0 = time.perf_counter()
spark.sql(f"""MERGE INTO bank.loans t USING (SELECT * FROM bank.loans VERSION AS OF {v_good}) s
              ON t.txn_id = s.txn_id WHEN NOT MATCHED THEN INSERT *""")
surgical = checksum("bank.loans")
rto_surgical = round(time.perf_counter() - t0, 3)
v_after_surgical = spark.sql("DESCRIBE HISTORY bank.loans").agg(F.max("version")).first()[0]
# C2 RESTORE to the version before the incident (shown on the same table, then undone by restoring forward)
t0 = time.perf_counter()
spark.sql(f"RESTORE TABLE bank.loans TO VERSION AS OF {v_good}")
restored = checksum("bank.loans")
rto_restore = round(time.perf_counter() - t0, 3)
spark.sql(f"RESTORE TABLE bank.loans TO VERSION AS OF {v_after_surgical}")  # RESTORE is itself reversible
res["incidents"]["C_bad_delete"] = {
    "detected_via": "DESCRIBE HISTORY operation=DELETE + operationMetrics", "bad_version": bad_version,
    "rows_deleted_by_mistake": deleted, "good_rows_appended_after_incident": 500,
    "surgical_merge": {"recovered_equals_expected": surgical == expected_surgical, "rto_s": rto_surgical, "rpo_commits_lost": 0},
    "restore": {"equals_pre_incident": restored == base, "rto_s": rto_restore,
                "rpo_good_rows_lost": expected_surgical["rows"] - restored["rows"]},
    "restore_is_reversible": checksum("bank.loans") == surgical,
    "history_tail": [{"version": h["version"], "operation": h["operation"]} for h in hist][-4:]}

# D. VACUUM on a disposable copy only
vac_path = f"{DATA}/scratch_vacuum"
data.limit(5000).write.format("delta").mode("overwrite").save(vac_path)
data.limit(100).write.format("delta").mode("overwrite").save(vac_path)
ok_before = spark.read.format("delta").option("versionAsOf", 0).load(vac_path).count()
spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")
spark.sql(f"VACUUM delta.`{vac_path}` RETAIN 0 HOURS")
spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "true")
count_from_log = spark.read.format("delta").option("versionAsOf", 0).load(vac_path).count()
try:  # count() can be answered from the Delta log statistics alone; a SUM must read the data files
    spark.read.format("delta").option("versionAsOf", 0).load(vac_path).agg(F.sum("amount")).collect()
    after_vacuum = "time travel still worked"
except Exception as error:
    after_vacuum = f"FAILED as expected: {type(error).__name__}"
res["incidents"]["D_vacuum_disposable"] = {"time_travel_v0_rows_before": ok_before, "time_travel_v0_after_vacuum": after_vacuum,
                                           "count_after_vacuum_answered_from_log_stats": count_from_log,
                                           "pitfall": "count() succeeding after VACUUM proves nothing: Delta answers it from log stats",
                                           "lesson": "VACUUM deletes the files time travel needs; never run it during an incident"}

# E. SHALLOW CLONE
try:
    spark.sql("CREATE TABLE bank.loans_clone SHALLOW CLONE bank.loans")
    res["incidents"]["E_shallow_clone"] = {"supported": True, "clone_equals_source": checksum("bank.loans_clone") == checksum("bank.loans")}
except Exception as error:
    res["incidents"]["E_shallow_clone"] = {"supported": False, "error": f"{type(error).__name__}: {str(error)[:200]}"}

inc = res["incidents"]
res["ok"] = bool(inc["A_external_drop"]["recovered"] and not inc["B_managed_drop_disposable"]["path_exists_after"]
                 and inc["C_bad_delete"]["surgical_merge"]["recovered_equals_expected"] and inc["C_bad_delete"]["restore"]["equals_pre_incident"]
                 and inc["C_bad_delete"]["restore_is_reversible"] and inc["D_vacuum_disposable"]["time_travel_v0_after_vacuum"].startswith("FAILED"))
write_result(args.out, res)
spark.stop()
