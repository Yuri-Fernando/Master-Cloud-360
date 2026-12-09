"""Apply governance metadata as Delta TBLPROPERTIES and export the lake's real catalog facts.

Reads /work/governance/catalog_metadata.json (converted from the YAML on the host), then for each table:
ALTER TABLE ... SET TBLPROPERTIES, and exports schema, row count, version count, last commit and properties.
Masking (UC column masks / row filters are Databricks features): emulated with two views over the same Delta
table, a masked one for analysts and an unmasked one for the pipeline; outputs compared. Label: EMULATED.
"""
import argparse
import json

from pyspark.sql import functions as F

from common import DATA, spark_session, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
args = parser.parse_args()
spark = spark_session("catalog_export", cores=2, shuffle_partitions=4)
meta = json.load(open("/work/governance/catalog_metadata.json"))
res = {"job": "catalog_export", "catalog": meta["catalog"], "tables": {}}
keys = ("data_owner", "data_steward", "classification", "retention_policy")
for full, t in meta["tables"].items():
    path = f"{DATA}/lake/{t['path']}"
    props = {k: t[k] for k in keys if t.get(k)}
    if t.get("pii_columns"):
        props["pii_columns"] = ",".join(t["pii_columns"])
    assignments = ", ".join(f"'{k}' = '{v}'" for k, v in props.items())
    spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ({assignments})")
    detail = spark.sql(f"DESCRIBE DETAIL delta.`{path}`").first()
    hist = spark.sql(f"DESCRIBE HISTORY delta.`{path}`")
    last = hist.orderBy(F.desc("version")).first()
    df = spark.read.format("delta").load(path)
    res["tables"][full] = {
        "columns": [[f.name, f.dataType.simpleString()] for f in df.schema.fields], "rows": df.count(),
        "versions": hist.count(), "last_operation": last["operation"],
        "last_commit_ms": int(last["timestamp"].timestamp() * 1000), "num_files": detail["numFiles"],
        "size_bytes": detail["sizeInBytes"], "properties": {k: v for k, v in detail["properties"].items() if not k.startswith("delta.")}}

gold = spark.read.format("delta").load(f"{DATA}/lake/gold/credit_features")
gold.createOrReplaceTempView("gold_credit_features")
spark.sql("""CREATE OR REPLACE TEMP VIEW gold_credit_features_analyst AS
             SELECT sha2(customer_id, 256) AS customer_key, application_date_brt, `group`, debt_ratio, delinquencies,
                    utilization, income_k, tenure_years, default_12m FROM gold_credit_features""")
analyst = spark.table("gold_credit_features_analyst")
res["masking"] = {"label": "EMULATED (Databricks UC column masks are not available in OSS Spark)",
                  "analyst_view_columns": analyst.columns, "raw_identifier_exposed": "customer_id" in analyst.columns,
                  "same_row_count": analyst.count() == gold.count(),
                  "join_key_preserved": analyst.select("customer_key").distinct().count() == gold.select("customer_id").distinct().count()}
res["ok"] = not res["masking"]["raw_identifier_exposed"] and res["masking"]["same_row_count"] and all(
    t["properties"].get("data_owner") for t in res["tables"].values())
write_result(args.out, res)
spark.stop()
