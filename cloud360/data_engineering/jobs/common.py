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
               .config("spark.sql.warehouse.dir", "/work/warehouse")
               .config("spark.driver.extraJavaOptions", "-Dderby.system.home=/work/derby")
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


def write_result(path: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=1, default=str, ensure_ascii=False)
