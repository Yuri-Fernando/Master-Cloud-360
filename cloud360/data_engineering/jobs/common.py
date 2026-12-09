"""Shared helpers for the Spark jobs (run INSIDE cloud360-de-lab:3.5, --network none).

Spark 3.5.3 local[N] + Delta 3.2.1 from the jars cached in the Argus image (no Maven resolution at run time).
Stage metrics are read from the driver's own REST API on loopback (http://127.0.0.1:4040), which exists even
without a network: they are Spark's real numbers (shuffle, spill, task times), not estimates.
"""
from __future__ import annotations

import glob
import json
import os
import time
import urllib.request
from contextlib import contextmanager

DELTA_JARS = sorted(glob.glob("/root/.ivy2/jars/io.delta_*.jar"))
# Heavy data lives on a Docker named volume (VM-native disk) when LAB_DATA is set; /work is the Windows bind mount,
# measured ~10x slower for many small files (finding recorded by the formats/filter jobs).
DATA = os.environ.get("LAB_DATA", "/work")


def spark_session(app: str, cores: int = 4, shuffle_partitions: int = 8, extra: dict | None = None):
    from pyspark.sql import SparkSession

    builder = (SparkSession.builder.appName(app).master(f"local[{cores}]")
               .config("spark.jars", ",".join(DELTA_JARS))
               .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
               .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
               .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
               .config("spark.driver.memory", os.environ.get("LAB_DRIVER_MEMORY", "6g"))
               .config("spark.sql.session.timeZone", "UTC")
               .config("spark.ui.port", "4040")
               .config("spark.sql.warehouse.dir", f"{DATA}/warehouse")
               .config("spark.driver.extraJavaOptions", f"-Dderby.system.home={DATA}/derby")
               .config("spark.databricks.delta.schema.autoMerge.enabled", "false"))
    for key, value in (extra or {}).items():
        builder = builder.config(key, value)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def _rest(spark, path: str):
    url = spark.sparkContext.uiWebUrl or "http://127.0.0.1:4040"
    app = spark.sparkContext.applicationId
    with urllib.request.urlopen(f"{url}/api/v1/applications/{app}/{path}", timeout=10) as response:
        return json.loads(response.read())


def stage_ids(spark) -> set[int]:
    try:
        return {s["stageId"] for s in _rest(spark, "stages")}
    except Exception:
        return set()


def stage_metrics(spark, since: set[int]) -> dict:
    """Aggregate the real metrics of the stages that ran after ``since`` (snapshot of stage ids)."""
    try:
        stages = [s for s in _rest(spark, "stages?details=false") if s["stageId"] not in since and s["status"] == "COMPLETE"]
    except Exception as error:
        return {"available": False, "error": type(error).__name__}
    durations = []
    for stage in stages:
        try:
            summary = _rest(spark, f"stages/{stage['stageId']}/{stage['attemptId']}/taskSummary?quantiles=0.5,0.95,1.0")
            durations.append(summary.get("executorRunTime", [0, 0, 0]))
        except Exception:
            pass
    total = lambda key: int(sum(s.get(key, 0) for s in stages))
    return {"available": True, "stages": len(stages), "tasks": total("numCompleteTasks"),
            "input_bytes": total("inputBytes"), "input_records": total("inputRecords"),
            "output_bytes": total("outputBytes"), "shuffle_read_bytes": total("shuffleReadBytes"),
            "shuffle_write_bytes": total("shuffleWriteBytes"), "spill_memory_bytes": total("memoryBytesSpilled"),
            "spill_disk_bytes": total("diskBytesSpilled"), "executor_run_ms": total("executorRunTime"),
            "gc_ms": total("jvmGcTime"),
            "task_ms_p50_max_stage": max((d[0] for d in durations), default=0),
            "task_ms_p95_max_stage": max((d[1] for d in durations), default=0),
            "task_ms_max": max((d[2] for d in durations), default=0)}


@contextmanager
def measured(spark, label: str, results: dict):
    """Wall time + real stage metrics of the block; the block must end with an action (materialised)."""
    before = stage_ids(spark)
    started = time.perf_counter()
    row = {"label": label}
    try:
        yield row
        row["status"] = "OK"
    except Exception as error:
        row["status"] = "ERROR"
        row["error"] = f"{type(error).__name__}: {str(error)[:300]}"
        raise  # recorded, never swallowed
    finally:
        row["wall_s"] = round(time.perf_counter() - started, 4)
        row["spark"] = stage_metrics(spark, before)
        results.setdefault("measurements", []).append(row)


AS_OF_BRT = "2025-06-30"  # business reference date (America/Sao_Paulo) for "last 30 days" rules


def transactions(spark, rows: int, seed: int = 360, partitions: int = 8, hot_share: float = 0.0, customers: int = 100_000):
    """Deterministic synthetic card transactions (fixed partition count => F.rand is reproducible).

    amount: DECIMAL(18,2) heavy-tailed; txn_ts: UTC, spread over the 90 days before AS_OF (+ a few future-dated);
    hot_share > 0 sends that fraction of rows to one customer (skew experiments)."""
    from pyspark.sql import functions as F

    base = spark.range(0, rows, numPartitions=partitions)
    r1, r2, r3, r4 = (F.rand(seed + k) for k in range(4))
    end = F.to_utc_timestamp(F.lit(f"{AS_OF_BRT} 23:59:59"), "America/Sao_Paulo")
    customer = F.when(r4 < hot_share, F.lit("c_hot")).otherwise(F.concat(F.lit("c"), (r1 * customers).cast("int").cast("string")))
    return base.select(
        F.col("id").alias("txn_id"), customer.alias("customer_id"),
        (F.pow(r2, 3) * 5000).cast("decimal(18,2)").alias("amount"),
        (end - F.make_interval(F.lit(0), F.lit(0), F.lit(0), F.lit(0), F.lit(0), F.lit(0), r3 * 90 * 86400)).alias("txn_ts"),
        F.when(r1 < 0.97, "APPROVED").otherwise("DECLINED").alias("status"))


def write_result(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, default=str, ensure_ascii=False)
