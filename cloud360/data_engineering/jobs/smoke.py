"""Smoke test: Spark + Delta write/read/history/time travel offline; versions of the runtime."""
import argparse
import json

from common import spark_session, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
args = parser.parse_args()
spark = spark_session("smoke", cores=2, shuffle_partitions=2)
path = "/work/smoke_delta"
spark.range(0, 1000).write.format("delta").mode("overwrite").save(path)
spark.range(1000, 1500).write.format("delta").mode("append").save(path)
history = spark.sql(f"DESCRIBE HISTORY delta.`{path}`").select("version", "operation").collect()
v0 = spark.read.format("delta").option("versionAsOf", 0).load(path).count()
import pyspark, pandas, pyarrow
try:
    spark.range(0, 10).write.format("avro").mode("overwrite").save("/work/smoke_avro")
    avro_ok = spark.read.format("avro").load("/work/smoke_avro").count() == 10
except Exception as exc:  # report, never mask
    avro_ok = f"FAIL: {type(exc).__name__}"
write_result(args.out, {"spark": pyspark.__version__, "delta": "3.2.1", "pandas": pandas.__version__,
                        "pyarrow": pyarrow.__version__, "java": spark.sparkContext._jvm.System.getProperty("java.version"),
                        "rows_now": spark.read.format("delta").load(path).count(), "rows_v0": v0,
                        "history": [r.asDict() for r in history],
                        "avro_roundtrip": avro_ok})
spark.stop()
