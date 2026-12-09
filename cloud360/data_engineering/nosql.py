"""NoSQL modelling lab: access patterns first, partition-key analysis, two layouts benchmarked (p50/p95).

Engine: PostgreSQL 16 JSONB in a container with ``--network none`` (OSS EQUIVALENT of a document store; the
benchmark runs inside the container via psql, so no port is exposed). Cosmos DB NoSQL through floci-az 0.17.0
was probed: its nosql engine is launched as another container through the Docker socket, which this lab may not
mount -> UNSUPPORTED here (evidence recorded). No RU/s is reported or estimated: RU is an Azure billing unit and
nothing here measures it.

Document model (credit documents metadata): id, tenant_id, customer_id, type, created_at, version, storage_uri,
checksum, status (+ payload).

Access patterns (the design starts here):
  AP1 point read of one document (id + full partition key)
  AP2 latest 20 documents of one customer in a tenant
  AP3 PENDING documents of one tenant (work queue)
  AP4 documents per type per tenant in the last 30 days -> analytical: belongs to the lake, not the OLTP store
Layouts:
  L1 generic document table: jsonb + GIN(jsonb_path_ops); queries by containment (@>)
  L2 partition-key-aware: HASH partitioned by (tenant_id, customer_id) into 16 partitions, extracted columns,
     composite btree (tenant_id, customer_id, created_at DESC) + partial index for PENDING
"""
from __future__ import annotations

import json
import subprocess
import time

IMAGE = "postgres:16"
NAME = "cloud360-de-nosql"

SETUP = r"""
SELECT setseed(0.36);
CREATE TABLE src AS
SELECT md5(i::text) AS id,
       CASE WHEN r1 < 0.35 THEN 't00' ELSE 't' || lpad((1 + floor(r2 * 49))::int::text, 2, '0') END AS tenant_id,
       'c' || floor(r3 * 20000)::int AS customer_id,
       (ARRAY['proposal','contract','statement','kyc'])[1 + floor(r4 * 4)::int] AS type,
       timestamptz '2025-01-01 00:00:00+00' + (r5 * 180) * interval '1 day' AS created_at,
       1 + floor(r6 * 3)::int AS version,
       CASE WHEN r7 < 0.05 THEN 'PENDING' WHEN r7 < 0.85 THEN 'ACTIVE' ELSE 'ARCHIVED' END AS status
FROM (SELECT i, random() r1, random() r2, random() r3, random() r4, random() r5, random() r6, random() r7
      FROM generate_series(1, :n) i) g;
UPDATE src SET customer_id = tenant_id || '-' || customer_id;
CREATE TABLE docs_l1 (doc jsonb NOT NULL);
INSERT INTO docs_l1
SELECT jsonb_build_object('id', id, 'tenant_id', tenant_id, 'customer_id', customer_id, 'type', type,
        'created_at', to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'), 'version', version,
        'storage_uri', 'abfss://docs@lake.dfs.core.windows.net/' || tenant_id || '/' || id,
        'checksum', encode(sha256(id::bytea), 'hex'), 'status', status,
        'payload', jsonb_build_object('pages', 1 + length(id) % 9, 'lang', 'pt-BR'))
FROM src;
CREATE INDEX l1_gin ON docs_l1 USING gin (doc jsonb_path_ops);
CREATE TABLE docs_l2 (tenant_id text, customer_id text, id text, type text, created_at timestamptz, version int,
                      status text, doc jsonb, PRIMARY KEY (tenant_id, customer_id, id)) PARTITION BY HASH (tenant_id, customer_id);
DO $$ BEGIN FOR i IN 0..15 LOOP
  EXECUTE format('CREATE TABLE docs_l2_p%s PARTITION OF docs_l2 FOR VALUES WITH (MODULUS 16, REMAINDER %s)', i, i);
END LOOP; END $$;
INSERT INTO docs_l2 SELECT doc->>'tenant_id', doc->>'customer_id', doc->>'id', doc->>'type', (doc->>'created_at')::timestamptz,
                          (doc->>'version')::int, doc->>'status', doc FROM docs_l1;
CREATE INDEX l2_cust_time ON docs_l2 (tenant_id, customer_id, created_at DESC);
CREATE INDEX l2_pending ON docs_l2 (tenant_id, created_at) WHERE status = 'PENDING';
ANALYZE;
CREATE TABLE probe AS SELECT tenant_id, customer_id, id FROM src ORDER BY md5(id || 'x') LIMIT 400;
"""

BENCH = r"""
CREATE TEMP TABLE timings (layout text, ap text, ms double precision);
DO $$
DECLARE r record; t0 timestamptz; n int;
BEGIN
  FOR r IN SELECT * FROM probe LOOP
    t0 := clock_timestamp(); PERFORM 1 FROM docs_l1 WHERE doc @> jsonb_build_object('id', r.id, 'tenant_id', r.tenant_id);
    INSERT INTO timings VALUES ('L1', 'AP1', extract(epoch FROM clock_timestamp() - t0) * 1000);
    t0 := clock_timestamp(); PERFORM 1 FROM docs_l2 WHERE tenant_id = r.tenant_id AND customer_id = r.customer_id AND id = r.id;
    INSERT INTO timings VALUES ('L2', 'AP1', extract(epoch FROM clock_timestamp() - t0) * 1000);
    t0 := clock_timestamp(); PERFORM 1 FROM (SELECT doc FROM docs_l1 WHERE doc @> jsonb_build_object('tenant_id', r.tenant_id, 'customer_id', r.customer_id)
                                              ORDER BY doc->>'created_at' DESC LIMIT 20) s;
    INSERT INTO timings VALUES ('L1', 'AP2', extract(epoch FROM clock_timestamp() - t0) * 1000);
    t0 := clock_timestamp(); PERFORM 1 FROM (SELECT id FROM docs_l2 WHERE tenant_id = r.tenant_id AND customer_id = r.customer_id
                                              ORDER BY created_at DESC LIMIT 20) s;
    INSERT INTO timings VALUES ('L2', 'AP2', extract(epoch FROM clock_timestamp() - t0) * 1000);
  END LOOP;
  FOR r IN SELECT DISTINCT tenant_id FROM probe LOOP
    FOR n IN 1..5 LOOP
      t0 := clock_timestamp(); PERFORM 1 FROM (SELECT doc FROM docs_l1 WHERE doc @> jsonb_build_object('tenant_id', r.tenant_id, 'status', 'PENDING')
                                                ORDER BY doc->>'created_at' LIMIT 50) s;
      INSERT INTO timings VALUES ('L1', 'AP3', extract(epoch FROM clock_timestamp() - t0) * 1000);
      t0 := clock_timestamp(); PERFORM 1 FROM (SELECT id FROM docs_l2 WHERE tenant_id = r.tenant_id AND status = 'PENDING' ORDER BY created_at LIMIT 50) s;
      INSERT INTO timings VALUES ('L2', 'AP3', extract(epoch FROM clock_timestamp() - t0) * 1000);
    END LOOP;
  END LOOP;
END $$;
SELECT json_agg(t) FROM (
  SELECT layout, ap, count(*) AS n, round(percentile_cont(0.5) WITHIN GROUP (ORDER BY ms)::numeric, 4) AS p50_ms,
         round(percentile_cont(0.95) WITHIN GROUP (ORDER BY ms)::numeric, 4) AS p95_ms, round(max(ms)::numeric, 4) AS max_ms
  FROM timings GROUP BY layout, ap ORDER BY ap, layout) t;
"""

FACTS = r"""
SELECT json_build_object(
  'docs', (SELECT count(*) FROM docs_l1),
  'avg_doc_bytes', (SELECT round(avg(pg_column_size(doc))) FROM docs_l1),
  'l1_table_bytes', pg_total_relation_size('docs_l1'),
  'l2_table_bytes', (SELECT sum(pg_total_relation_size(inhrelid)) FROM pg_inherits WHERE inhparent = 'docs_l2'::regclass),
  'by_tenant', (SELECT json_agg(x) FROM (SELECT tenant_id, count(*) n FROM src GROUP BY 1 ORDER BY 2 DESC) x),
  'by_customer_top', (SELECT json_agg(x) FROM (SELECT customer_id, count(*) n FROM src GROUP BY 1 ORDER BY 2 DESC LIMIT 5) x),
  'customers', (SELECT count(DISTINCT customer_id) FROM src),
  'l2_partition_rows', (SELECT json_agg(n ORDER BY n) FROM (SELECT count(*) n FROM docs_l2 GROUP BY tableoid) p),
  'version', version());
"""


def _psql(sql: str, variables: dict | None = None, timeout: int = 1800) -> str:
    cmd = ["docker", "exec", "-i", NAME, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-At", "-q"]
    for k, v in (variables or {}).items():
        cmd += ["-v", f"{k}={v}"]
    out = subprocess.run(cmd, input=sql, capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(out.stderr[-800:])
    return out.stdout.strip()


def _explain(sql: str) -> dict:
    plan = json.loads(_psql(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"))[0]
    text = json.dumps(plan)
    return {"execution_ms": plan["Execution Time"], "partitions_scanned": text.count('"Relation Name": "docs_l2_p'),
            "uses_index": "Index" in text, "node": plan["Plan"]["Node Type"]}


def partition_key_analysis(facts: dict) -> dict:
    total = facts["docs"]
    tenants = facts["by_tenant"]
    top_tenant_share = tenants[0]["n"] / total
    hot_bytes = tenants[0]["n"] * facts["avg_doc_bytes"]
    candidates = {
        "tenant_id": {"logical_partitions": len(tenants), "largest_share": round(top_tenant_share, 4),
                      "single_partition": ["AP1", "AP2", "AP3"], "risk": "hot partition: one tenant concentrates the load and storage"},
        "customer_id": {"logical_partitions": facts["customers"], "largest_share": round(facts["by_customer_top"][0]["n"] / total, 6),
                        "single_partition": ["AP1", "AP2"], "risk": "AP3 (tenant queue) fans out to every partition"},
        "tenant_id+customer_id (hierarchical)": {"logical_partitions": facts["customers"], "largest_share": round(facts["by_customer_top"][0]["n"] / total, 6),
                                                 "single_partition": ["AP1", "AP2"], "prefix_queries": ["AP3 targets the tenant prefix"],
                                                 "risk": "AP3 still reads all sub-partitions of the tenant; needs a queue index or a separate container"},
        "id": {"logical_partitions": total, "largest_share": round(1 / total, 8), "single_partition": ["AP1"],
               "risk": "AP2/AP3 become cross-partition fan-outs"}}
    return {"candidates": candidates, "recommended": "tenant_id+customer_id (hierarchical)",
            "hot_tenant_projected_bytes_at_this_scale": int(hot_bytes),
            "hot_tenant_growth_to_20GB_factor": round(20 * 2**30 / max(hot_bytes, 1), 1),
            "note": "20 GB is Cosmos' logical-partition storage limit (documented); the factor is how many times this "
                    "synthetic hot tenant could grow before hitting it with tenant_id alone as key"}


def run(rows: int = 500_000) -> dict:
    subprocess.run(["docker", "rm", "-f", NAME], capture_output=True)
    subprocess.run(["docker", "run", "-d", "--rm", "--name", NAME, "--label", "project=cloud360-de-lab", "--network", "none",
                    "--cpus", "2", "--memory", "3g", "--security-opt", "no-new-privileges",
                    "-e", "POSTGRES_HOST_AUTH_METHOD=trust", IMAGE, "-c", "shared_buffers=512MB", "-c", "jit=off"],
                   capture_output=True, check=True, timeout=120)
    try:
        for _ in range(60):
            ready = subprocess.run(["docker", "exec", NAME, "pg_isready", "-U", "postgres"], capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        t0 = time.perf_counter()
        _psql(SETUP, {"n": rows})
        load_s = round(time.perf_counter() - t0, 2)
        facts = json.loads(_psql(FACTS))
        probe = _psql("SELECT tenant_id || '|' || customer_id || '|' || id FROM probe LIMIT 1").split("|")
        plans = {
            "AP1_L1": _explain(f"SELECT 1 FROM docs_l1 WHERE doc @> '{{\"id\": \"{probe[2]}\", \"tenant_id\": \"{probe[0]}\"}}'"),
            "AP1_L2": _explain(f"SELECT 1 FROM docs_l2 WHERE tenant_id = '{probe[0]}' AND customer_id = '{probe[1]}' AND id = '{probe[2]}'"),
            "AP1_L2_without_customer": _explain(f"SELECT 1 FROM docs_l2 WHERE tenant_id = '{probe[0]}' AND id = '{probe[2]}'"),
            "AP3_L2_tenant_queue": _explain(f"SELECT id FROM docs_l2 WHERE tenant_id = 't00' AND status = 'PENDING' ORDER BY created_at LIMIT 50")}
        bench = json.loads(_psql(BENCH))
        result = {"engine": facts.pop("version").split(",")[0], "label": "OSS EQUIVALENT (PostgreSQL JSONB), not Cosmos DB",
                  "rows": rows, "load_s": load_s, "facts": {k: v for k, v in facts.items() if k not in ("by_tenant",)},
                  "tenant_skew_top3": facts["by_tenant"][:3], "plans": plans, "latency": bench,
                  "partition_key": partition_key_analysis(facts),
                  "cosmos_via_floci": {"status": "UNSUPPORTED", "image": "floci/floci-az:0.17.0",
                                       "evidence": "cosmos service enabled, but GET /{account}-cosmos-nosql/ -> 503 ServiceDisabled; "
                                                   "the nosql engine is configured by cosmos.engines.nosql.image (started through the "
                                                   "Docker socket, which this lab may not mount)"},
                  "ru": "NOT REPORTED: Request Units are an Azure billing measure; no Azure Cosmos DB was used"}
        lat = {(r["layout"], r["ap"]): r for r in bench}
        result["checks"] = {
            "l2_ap1_single_partition": plans["AP1_L2"]["partitions_scanned"] == 1,
            "l2_ap1_without_full_key_fans_out": plans["AP1_L2_without_customer"]["partitions_scanned"] > 1,
            "l2_ap2_p95_faster_than_l1": lat[("L2", "AP2")]["p95_ms"] < lat[("L1", "AP2")]["p95_ms"],
            "all_aps_measured": len(bench) == 6}
        result["ok"] = all(result["checks"].values())
        return result
    finally:
        subprocess.run(["docker", "rm", "-f", NAME], capture_output=True)
