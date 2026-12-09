"""Notebook 01: the same question in pandas, pandas API on Spark, Spark DataFrame/SQL and RDD.

Question: per customer, total APPROVED amount and count in the last 30 business days (BRT); top 20 by total.
All four must agree exactly (DECIMAL). Timings are medians of 3 warm runs + the cold first run; the point is
not "who wins" on one machine but what each API costs (driver memory, optimizer, serialization).
"""
import argparse
from decimal import Decimal
import statistics
import time
import warnings

import pandas as pd
from pyspark.sql import functions as F

from common import AS_OF_BRT, DATA, measured, spark_session, transactions, write_result

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--rows", type=int, default=1_000_000)
args = parser.parse_args()
spark = spark_session("pandas_apis", cores=4, shuffle_partitions=8)
res = {"job": "pandas_apis", "rows": args.rows, "apis": {}}
path = f"{DATA}/tx_apis"
transactions(spark, args.rows).withColumn("business_date_brt", F.to_date(F.from_utc_timestamp("txn_ts", "America/Sao_Paulo"))) \
    .write.mode("overwrite").parquet(path)
lo = (pd.Timestamp(AS_OF_BRT) - pd.Timedelta(days=29)).date()
hi = pd.Timestamp(AS_OF_BRT).date()


def timed(fn, runs=3):
    t0 = time.perf_counter(); out = fn(); cold = time.perf_counter() - t0
    warm = []
    for _ in range(runs):
        t0 = time.perf_counter(); fn(); warm.append(time.perf_counter() - t0)
    return out, {"cold_s": round(cold, 4), "warm_median_s": round(statistics.median(warm), 4), "warm_runs": [round(w, 4) for w in warm]}


def normalise(rows):
    return [(c, str(Decimal(t).quantize(Decimal("0.01"))), int(n)) for c, t, n in rows]


def via_pandas():
    pdf = pd.read_parquet(path, columns=["customer_id", "amount", "status", "business_date_brt"])
    d = pd.to_datetime(pdf["business_date_brt"].astype(str)).dt.date
    sel = pdf[(pdf["status"] == "APPROVED") & (d >= lo) & (d <= hi)]
    g = sel.groupby("customer_id")["amount"].agg(total="sum", n="count").reset_index()
    g = g.sort_values(["total", "customer_id"], ascending=[False, True]).head(20)
    return normalise(g[["customer_id", "total", "n"]].itertuples(index=False))


def via_spark_df():
    df = spark.read.parquet(path).where((F.col("status") == "APPROVED") & F.col("business_date_brt").between(str(lo), str(hi)))
    g = df.groupBy("customer_id").agg(F.sum("amount").alias("total"), F.count("*").alias("n"))
    return normalise((r["customer_id"], r["total"], r["n"]) for r in g.orderBy(F.desc("total"), "customer_id").limit(20).collect())


def via_rdd():
    rdd = spark.read.parquet(path).select("customer_id", "amount", "status", "business_date_brt").rdd
    agg = (rdd.filter(lambda r: r.status == "APPROVED" and lo <= r.business_date_brt <= hi)
           .map(lambda r: (r.customer_id, (r.amount, 1)))
           .reduceByKey(lambda a, b: (a[0] + b[0], a[1] + b[1])))
    top = agg.takeOrdered(20, key=lambda kv: (-kv[1][0], kv[0]))
    return normalise((k, v[0], v[1]) for k, v in top)


def via_pandas_on_spark():
    import pyspark.pandas as ps
    psdf = ps.read_parquet(path, columns=["customer_id", "amount", "status", "business_date_brt"])
    sel = psdf[(psdf["status"] == "APPROVED") & (psdf["business_date_brt"] >= lo) & (psdf["business_date_brt"] <= hi)]
    # SeriesGroupBy.agg(["sum","count"]) raises PandasNotImplementedError in pyspark 3.5 (recorded as a limitation)
    # and combining two grouped Series needs compute.ops_on_diff_frames; a dict agg on the DataFrameGroupBy works
    g = sel[["customer_id", "amount"]].groupby("customer_id").agg({"amount": ["sum", "count"]})
    g.columns = ["sum", "count"]
    g = g.reset_index().sort_values(["sum", "customer_id"], ascending=[False, True]).head(20).to_pandas()
    return normalise(g[["customer_id", "sum", "count"]].itertuples(index=False))


def pandas_on_spark_agg_list_supported():
    import pyspark.pandas as ps
    try:
        ps.DataFrame({"k": ["a", "a"], "v": [1, 2]}).groupby("k")["v"].agg(["sum", "count"]).to_pandas()
        return True
    except Exception as error:
        return f"{type(error).__name__}: {str(error)[:120]}"


for name, fn in [("pandas", via_pandas), ("spark_dataframe", via_spark_df), ("rdd", via_rdd), ("pandas_on_spark", via_pandas_on_spark)]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            with measured(spark, name, res) as m:
                out, timing = timed(fn)
                res["apis"][name] = {"top20": out, **timing}
        except Exception as error:
            res["apis"][name] = {"error": f"{type(error).__name__}: {str(error)[:300]}"}
        res["apis"][name]["warnings"] = sorted({str(w.message)[:160] for w in caught if not issubclass(w.category, ResourceWarning)})[:5]
res["limitations"] = {"pandas_on_spark_seriesgroupby_agg_list": pandas_on_spark_agg_list_supported()}

ref = res["apis"]["spark_dataframe"].get("top20")
res["agreement"] = {k: v.get("top20") == ref for k, v in res["apis"].items()}
res["explain_dataframe_has_pushdown"] = "PushedFilters" in spark.read.parquet(path).where(F.col("status") == "APPROVED") \
    ._jdf.queryExecution().explainString(spark._jvm.org.apache.spark.sql.execution.ExplainMode.fromString("formatted"))
res["notes"] = ["RDD lambdas run in Python workers: no Catalyst, no pushdown, rows serialized JVM<->Python",
                "pandas loads the selected columns into one process: bounded by driver/host RAM",
                "pandas API on Spark keeps pandas syntax but plans through Catalyst; default index has a cost"]
res["ok"] = all(res["agreement"].values())
write_result(args.out, res)
spark.stop()
