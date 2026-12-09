"""Notebook 02: "transactions above R$ 1,000 in the last 30 days", done right.

- DECIMAL(18,2), strict ``> 1000.00`` (1000.00 excluded, 1000.01 included);
- "last 30 days" = business date in America/Sao_Paulo within [AS_OF-29, AS_OF], timestamps stored in UTC;
- explicit edge rows (boundaries in BRT vs UTC, null/negative amounts, future-dated, DECLINED);
- DataFrame API == Spark SQL == pandas oracle (count, sum, order-independent id checksum);
- EXPLAIN FORMATTED on partitioned Parquet: partition pruning + pushed filters;
- why not DOUBLE: exact decimal sum vs double sum.
"""
import argparse
from decimal import Decimal
import hashlib

import pandas as pd
from pyspark.sql import functions as F
from pyspark.sql import types as T

from common import AS_OF_BRT, DATA, measured, spark_session, transactions, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--rows", type=int, default=1_000_000)
args = parser.parse_args()
spark = spark_session("filter_sql", cores=4, shuffle_partitions=8)
res = {"job": "filter_sql", "rows": args.rows, "as_of_brt": AS_OF_BRT, "rule": "amount > 1000.00 AND status='APPROVED' AND business_date_brt BETWEEN as_of-29 AND as_of"}

edge_schema = T.StructType([T.StructField("txn_id", T.LongType()), T.StructField("customer_id", T.StringType()),
                            T.StructField("amount", T.DecimalType(18, 2)), T.StructField("txn_ts_utc", T.StringType()),
                            T.StructField("status", T.StringType()), T.StructField("expected", T.BooleanType()),
                            T.StructField("why", T.StringType())])
D = Decimal
edges = [  # (id, cust, amount, utc ts, status, expected_in_result, why)
    (-1, "edge", D("1000.00"), "2025-06-20 12:00:00", "APPROVED", False, "exactly 1000.00 is not > 1000"),
    (-2, "edge", D("1000.01"), "2025-06-20 12:00:00", "APPROVED", True, "one cent above"),
    (-3, "edge", D("5000.00"), "2025-06-01 02:59:59", "APPROVED", False, "UTC 06-01 but BRT 05-31 23:59:59: outside"),
    (-4, "edge", D("5000.00"), "2025-06-01 03:00:00", "APPROVED", True, "BRT 06-01 00:00:00: first day of window"),
    (-5, "edge", D("5000.00"), "2025-07-01 02:59:59", "APPROVED", True, "UTC 07-01 but BRT 06-30 23:59:59: last day"),
    (-6, "edge", D("5000.00"), "2025-07-01 03:00:00", "APPROVED", False, "BRT 07-01: future-dated"),
    (-7, "edge", None, "2025-06-20 12:00:00", "APPROVED", False, "null amount never passes a comparison"),
    (-8, "edge", D("-2000.00"), "2025-06-20 12:00:00", "APPROVED", False, "refund/negative"),
    (-9, "edge", D("2000.00"), "2025-06-20 12:00:00", "DECLINED", False, "declined"),
]
edge_df = (spark.createDataFrame(edges, edge_schema).withColumn("txn_ts", F.to_timestamp("txn_ts_utc")))

with measured(spark, "write_partitioned_parquet", res) as m:
    tx = transactions(spark, args.rows).unionByName(edge_df.select("txn_id", "customer_id", "amount", "txn_ts", "status"))
    tx = tx.withColumn("business_date_brt", F.to_date(F.from_utc_timestamp("txn_ts", "America/Sao_Paulo")))
    tx.write.mode("overwrite").partitionBy("business_date_brt").parquet(f"{DATA}/tx_parquet")
    m["partitions"] = tx.select("business_date_brt").distinct().count()

src = spark.read.parquet(f"{DATA}/tx_parquet")
src.createOrReplaceTempView("tx")
as_of = F.to_date(F.lit(AS_OF_BRT))


def checksum(df):
    row = df.agg(F.count("*").alias("n"), F.sum("amount").alias("total"),
                 F.sum(F.conv(F.substring(F.sha2(F.col("txn_id").cast("string"), 256), 1, 12), 16, 10).cast("decimal(38,0)")).alias("idsum")).first()
    return {"count": row["n"], "sum_amount": str(row["total"]), "id_checksum": str(row["idsum"])}


with measured(spark, "dataframe_api", res) as m:
    api = src.where((F.col("amount") > F.lit(Decimal("1000.00")).cast("decimal(18,2)")) & (F.col("status") == "APPROVED")
                    & F.col("business_date_brt").between(F.date_sub(as_of, 29), as_of))
    res["dataframe_api"] = checksum(api)
sql_text = f"""SELECT * FROM tx WHERE amount > CAST(1000.00 AS DECIMAL(18,2)) AND status = 'APPROVED'
               AND business_date_brt BETWEEN date_sub(DATE'{AS_OF_BRT}', 29) AND DATE'{AS_OF_BRT}'"""
with measured(spark, "spark_sql", res) as m:
    res["spark_sql"] = checksum(spark.sql(sql_text))
res["explain_formatted"] = spark.sql(sql_text)._jdf.queryExecution().explainString(
    spark._jvm.org.apache.spark.sql.execution.ExplainMode.fromString("formatted"))[:4000]
plan = res["explain_formatted"]
res["plan_facts"] = {"partition_filters_present": "PartitionFilters: [" in plan and "business_date_brt" in plan.split("PartitionFilters: [")[1][:300],
                     "pushed_filters_present": "PushedFilters: [" in plan and "amount" in plan.split("PushedFilters: [")[1][:400]}
res["partitions_read_vs_total"] = {"read": api.select("business_date_brt").distinct().count(),
                                   "total": src.select("business_date_brt").distinct().count()}

with measured(spark, "pandas_oracle", res) as m:  # independent implementation (pyarrow -> pandas, Decimal objects)
    pdf = pd.read_parquet(f"{DATA}/tx_parquet", columns=["txn_id", "amount", "status", "business_date_brt"])
    bd = pd.to_datetime(pdf["business_date_brt"].astype(str)).dt.date
    lo, hi = (pd.Timestamp(AS_OF_BRT) - pd.Timedelta(days=29)).date(), pd.Timestamp(AS_OF_BRT).date()
    keep = pdf["amount"].notna() & (pdf["status"] == "APPROVED") & (bd >= lo) & (bd <= hi)
    keep &= pdf["amount"].map(lambda a: a is not None and a > Decimal("1000.00"))
    sel = pdf[keep]
    idsum = sum(int(hashlib.sha256(str(i).encode()).hexdigest()[:12], 16) for i in sel["txn_id"])
    res["pandas"] = {"count": int(len(sel)), "sum_amount": str(sum(sel["amount"], Decimal("0.00"))), "id_checksum": str(idsum)}

edge_hits = {r["txn_id"] for r in api.where("customer_id = 'edge'").select("txn_id").collect()}
res["edge_cases"] = [{"txn_id": e[0], "why": e[6], "expected": e[5], "got": e[0] in edge_hits} for e in edges]
dbl = src.where("amount IS NOT NULL").agg(F.sum(F.col("amount").cast("double")).alias("d"), F.sum("amount").alias("x")).first()
res["decimal_vs_double"] = {"decimal_sum": str(dbl["x"]), "double_sum": repr(dbl["d"]),
                            "abs_diff": float(abs(Decimal(repr(dbl["d"])) - dbl["x"]))}
res["checks"] = {"api_eq_sql": res["dataframe_api"] == res["spark_sql"], "api_eq_pandas": res["dataframe_api"] == res["pandas"],
                 "edges_all_correct": all(e["expected"] == e["got"] for e in res["edge_cases"]),
                 "partition_pruning": res["plan_facts"]["partition_filters_present"]}
res["ok"] = all(res["checks"].values())
write_result(args.out, res)
spark.stop()
