"""Notebooks 04/05: Spark performance experiments with REAL metrics (Spark REST API on loopback).

For each size (e.g. 100k / 1M / 5M) and each experiment: one cold run + 3 warm runs (median), plus the stage
metrics of the last warm run (shuffle read/write, spill, tasks, task-time p50/p95/max, GC).

Experiments (each pair differs in ONE setting):
- join_broadcast vs join_sort_merge         (autoBroadcastJoinThreshold)
- skew_aqe_off vs skew_aqe_on vs skew_salted (hot customer with ``hot_share`` of the rows)
- shuffle_200_no_aqe vs shuffle_200_aqe_coalesce
- cache_cold vs cache_warm                  (same aggregation, DataFrame cached + materialised)
- partitioned_read_pruned vs full_scan      (partitionBy business date)
- spill (separate invocation with a small driver memory): sort with 1 shuffle partition

Single machine, local[N]: numbers show *relative* effects and the metrics that explain them, not cluster speed.
"""
import argparse
import statistics
import time

from pyspark.sql import functions as F

from common import DATA, spark_session, stage_ids, stage_metrics, transactions, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--sizes", default="100000,1000000,5000000")
parser.add_argument("--mode", default="main", choices=["main", "spill"])
parser.add_argument("--hot-share", type=float, default=0.3)
args = parser.parse_args()
spark = spark_session("performance", cores=4, shuffle_partitions=8)
res = {"job": "performance", "mode": args.mode, "hot_share": args.hot_share, "cores": 4, "runs": {}}
KEEP = ["shuffle_read_bytes", "shuffle_write_bytes", "spill_memory_bytes", "spill_disk_bytes", "tasks", "stages",
        "task_ms_p50_max_stage", "task_ms_p95_max_stage", "task_ms_max", "gc_ms", "executor_run_ms"]


def conf(**kv):
    for k, v in kv.items():
        spark.conf.set(k, str(v))


def bench(action, warm=3):
    t0 = time.perf_counter(); action(); cold = time.perf_counter() - t0
    times, metrics = [], {}
    for i in range(warm):
        before = stage_ids(spark)
        t0 = time.perf_counter(); action(); times.append(time.perf_counter() - t0)
        if i == warm - 1:
            metrics = {k: v for k, v in stage_metrics(spark, before).items() if k in KEEP}
    return {"cold_s": round(cold, 3), "warm_median_s": round(statistics.median(times), 3),
            "warm_s": [round(t, 3) for t in times], "metrics": metrics}


def defaults():
    conf(**{"spark.sql.adaptive.enabled": "true", "spark.sql.adaptive.coalescePartitions.enabled": "true",
            "spark.sql.adaptive.skewJoin.enabled": "true", "spark.sql.autoBroadcastJoinThreshold": 10 * 1024 * 1024,
            "spark.sql.shuffle.partitions": 8})


if args.mode == "spill":
    n = int(args.sizes.split(",")[-1])
    tx = transactions(spark, n)
    out = {}
    for parts in (1, 32):
        conf(**{"spark.sql.shuffle.partitions": parts, "spark.sql.adaptive.enabled": "false"})
        out[f"sort_{parts}_partitions"] = bench(lambda: tx.orderBy("amount", "txn_id").write.format("noop").mode("overwrite").save(), warm=1)
    res["runs"][str(n)] = out
    res["driver_memory"] = spark.conf.get("spark.driver.memory")
    write_result(args.out, res)
    spark.stop()
    raise SystemExit(0)

for n in [int(s) for s in args.sizes.split(",")]:
    defaults()
    base = f"{DATA}/perf_{n}"
    transactions(spark, n).withColumn("business_date_brt", F.to_date(F.from_utc_timestamp("txn_ts", "America/Sao_Paulo"))) \
        .write.mode("overwrite").parquet(base + "_tx")
    transactions(spark, n, hot_share=args.hot_share).write.mode("overwrite").parquet(base + "_skew")
    spark.range(0, 100_000).select(F.concat(F.lit("c"), F.col("id").cast("string")).alias("customer_id"),
                                   (F.col("id") % 5).alias("segment")).union(spark.createDataFrame([("c_hot", 9)], "customer_id string, segment long")) \
        .write.mode("overwrite").parquet(base + "_dim")
    tx, skew, dim = (spark.read.parquet(base + s) for s in ("_tx", "_skew", "_dim"))
    r = {}
    join = lambda left: left.join(dim, "customer_id").groupBy("segment").agg(F.sum("amount")).collect()

    r["join_broadcast"] = bench(lambda: join(tx))
    conf(**{"spark.sql.autoBroadcastJoinThreshold": -1})
    r["join_sort_merge"] = bench(lambda: join(tx))
    # skew: sort-merge join on a hot key
    conf(**{"spark.sql.adaptive.enabled": "false"})
    r["skew_aqe_off"] = bench(lambda: join(skew))
    conf(**{"spark.sql.adaptive.enabled": "true", "spark.sql.adaptive.skewJoin.enabled": "true",
            "spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes": 1024 * 1024,
            "spark.sql.adaptive.advisoryPartitionSizeInBytes": 1024 * 1024})
    r["skew_aqe_on"] = bench(lambda: join(skew))
    probe = skew.join(dim, "customer_id").groupBy("segment").agg(F.sum("amount"))
    probe.collect()
    final_plan = probe._jdf.queryExecution().executedPlan().toString()
    r["skew_aqe_on"]["aqe_skew_join_applied"] = "skew=true" in final_plan  # evidence, not assumption
    r["skew_aqe_on"]["join_strategy"] = "SortMergeJoin" if "SortMergeJoin" in final_plan else ("BroadcastHashJoin" if "BroadcastHashJoin" in final_plan else "other")
    SALT = 16
    salted_dim = dim.crossJoin(spark.range(SALT).withColumnRenamed("id", "salt"))
    r["skew_salted"] = bench(lambda: skew.withColumn("salt", (F.rand(7) * SALT).cast("long"))
                             .join(salted_dim, ["customer_id", "salt"]).groupBy("segment").agg(F.sum("amount")).collect())
    defaults()
    # AQE partition coalescing with an over-partitioned shuffle
    agg = lambda: tx.groupBy("customer_id").agg(F.sum("amount").alias("t")).agg(F.max("t")).collect()
    conf(**{"spark.sql.shuffle.partitions": 200, "spark.sql.adaptive.enabled": "false"})
    r["shuffle_200_no_aqe"] = bench(agg)
    conf(**{"spark.sql.adaptive.enabled": "true", "spark.sql.adaptive.coalescePartitions.enabled": "true"})
    r["shuffle_200_aqe_coalesce"] = bench(agg)
    defaults()
    # cache
    heavy = lambda df: df.groupBy("customer_id", "status").agg(F.sum("amount"), F.count("*")).agg(F.count("*")).collect()
    r["cache_cold"] = bench(lambda: heavy(spark.read.parquet(base + "_tx")))
    cached = spark.read.parquet(base + "_tx").cache(); cached.count()
    r["cache_warm"] = bench(lambda: heavy(cached))
    cached.unpersist()
    # partition pruning
    pruned = lambda: spark.read.parquet(base + "_tx").where(F.col("business_date_brt") == "2025-06-15").agg(F.sum("amount")).collect()
    full = lambda: spark.read.parquet(base + "_tx").where(F.date_format(F.col("txn_ts"), "yyyy-MM-dd") == "2025-06-15").agg(F.sum("amount")).collect()
    r["partitioned_read_pruned"] = bench(pruned)
    r["full_scan_no_pruning"] = bench(full)
    r["skew_profile"] = {"hot_key_rows": skew.where("customer_id = 'c_hot'").count(), "rows": n}
    res["runs"][str(n)] = r

res["ok"] = True
write_result(args.out, res)
spark.stop()
