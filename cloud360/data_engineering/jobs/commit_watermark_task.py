"""Workflow task: commit the watermark to a Delta control table, only after medallion succeeded (run_if).

Idempotent: MERGE by pipeline name; history keeps every commit (audit of what was processed when).
"""
import argparse

from pyspark.sql import functions as F

from common import DATA, spark_session, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--run_date", required=True)
args = parser.parse_args()
spark = spark_session("commit_watermark", cores=1, shuffle_partitions=1)
from delta.tables import DeltaTable  # noqa: E402

path = f"{DATA}/lake/control/watermark"
row = spark.createDataFrame([("credit_lakehouse", args.run_date)], "pipeline string, watermark string") \
    .withColumn("committed_at", F.current_timestamp())
if not DeltaTable.isDeltaTable(spark, path):
    row.write.format("delta").save(path)
else:
    DeltaTable.forPath(spark, path).alias("t").merge(row.alias("s"), "t.pipeline = s.pipeline") \
        .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute()
current = spark.read.format("delta").load(path).first()
write_result(args.out, {"job": "commit_watermark", "watermark": current["watermark"],
                        "versions": spark.sql(f"DESCRIBE HISTORY delta.`{path}`").count(), "ok": current["watermark"] == args.run_date})
spark.stop()
