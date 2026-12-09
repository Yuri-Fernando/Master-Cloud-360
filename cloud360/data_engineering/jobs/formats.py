"""Notebook 06: CSV, JSON, Parquet (snappy/zstd), ORC, Avro and Delta on the same data.

Per format: size on disk, files, write time, full scan, 2-column projection, selective filter; schema fidelity
(DECIMAL/TIMESTAMP survive?). Medians of 3 reads. Also the I/O-locality finding: the same Parquet write on the
named volume vs the Windows bind mount.
"""
import argparse
import os
import shutil
import statistics
import time

from pyspark.sql import functions as F

from common import DATA, spark_session, transactions, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--rows", type=int, default=1_000_000)
args = parser.parse_args()
spark = spark_session("formats", cores=4, shuffle_partitions=8)
res = {"job": "formats", "rows": args.rows, "formats": {}}
df = transactions(spark, args.rows).cache()
df.count()
df.write.format("noop").mode("overwrite").save()  # JVM/JIT warm-up so the first format is not penalised
df.write.mode("overwrite").parquet(f"{DATA}/fmt/_warmup")
ref_schema = {f.name: f.dataType.simpleString() for f in df.schema.fields}

FORMATS = {"csv": ("csv", {"header": "true"}), "json": ("json", {}), "parquet_snappy": ("parquet", {"compression": "snappy"}),
           "parquet_zstd": ("parquet", {"compression": "zstd"}), "orc": ("orc", {}), "avro": ("avro", {}), "delta": ("delta", {})}


def size(path):
    total, files = 0, 0
    for root, _, names in os.walk(path):
        for n in names:
            if not n.startswith(".") and not n.endswith(".crc") and "_delta_log" not in root:
                total += os.path.getsize(os.path.join(root, n)); files += 1
    return total, files


def median_time(fn, runs=3):
    out = []
    for _ in range(runs):
        t0 = time.perf_counter(); fn(); out.append(time.perf_counter() - t0)
    return round(statistics.median(out), 4)


for name, (fmt, opts) in FORMATS.items():
    path = f"{DATA}/fmt/{name}"
    row = {}
    shutil.rmtree(path, ignore_errors=True)  # fresh path: a Delta overwrite keeps old files for time travel
    try:
        t0 = time.perf_counter()
        df.write.format(fmt).options(**opts).mode("overwrite").save(path)
        row["write_s"] = round(time.perf_counter() - t0, 4)
        row["bytes"], row["files"] = size(path)
        reader = lambda: spark.read.format(fmt).options(**({"header": "true"} if fmt == "csv" else {})).load(path)
        row["full_scan_s"] = median_time(lambda: reader().agg(F.count("*")).collect())
        row["projection_2cols_s"] = median_time(lambda: reader().select("customer_id", "amount").agg(F.countDistinct("customer_id")).collect())
        row["filter_s"] = median_time(lambda: reader().where(F.col("txn_id") < 1000).count())
        got = {f.name: f.dataType.simpleString() for f in reader().schema.fields}
        row["schema_preserved"] = got == ref_schema
        row["schema_read"] = got if got != ref_schema else "identical"
        row["rows_read"] = reader().count()
        if fmt == "delta":  # snapshot size vs physical size after an overwrite (old version retained until VACUUM)
            df.write.format("delta").mode("overwrite").save(path)
            detail = spark.sql(f"DESCRIBE DETAIL delta.`{path}`").first()
            row["after_one_overwrite"] = {"snapshot_bytes": detail["sizeInBytes"], "snapshot_files": detail["numFiles"],
                                          "physical_bytes": size(path)[0]}
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {str(error)[:200]}"
    res["formats"][name] = row

base = res["formats"]["csv"].get("bytes") or 1
for row in res["formats"].values():
    if "bytes" in row:
        row["size_vs_csv"] = round(row["bytes"] / base, 3)

# I/O locality: identical many-small-files write, volume vs bind mount
small = df.repartition(64)
loc = {}
for label, root in (("named_volume", DATA), ("bind_mount", "/work")):
    if label == "named_volume" and DATA == "/work":
        continue
    t0 = time.perf_counter()
    small.write.mode("overwrite").parquet(f"{root}/locality_probe")
    loc[label] = round(time.perf_counter() - t0, 3)
res["io_locality_64_files_write_s"] = loc
res["ok"] = all("error" not in r and r.get("rows_read") == args.rows for r in res["formats"].values())
write_result(args.out, res)
spark.stop()
