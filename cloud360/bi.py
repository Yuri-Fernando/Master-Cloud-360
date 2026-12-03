"""BI model for the Cloud 360 lab (PR-27): verified evidence -> schema ``bi`` in PostgreSQL.

Every row comes from evidence that is already indexed and checked by SHA-256: the Gold Parquet
(PR-07), the proof runs of the index, the FinOps report (PR-26, hypothetical cost, billed 0), the
tenant quotas (PR-23) and the chaos experiments (PR-25). ``load_sql`` returns one SQL script that
rebuilds the schema and grants SELECT, and nothing else, to the role ``bi_reader``.
"""

import re

from cloud360 import activity_gold, platform

STAGE = re.compile(r"pr\d{2}")
DDL = """
DROP SCHEMA IF EXISTS bi CASCADE;
CREATE SCHEMA bi;
CREATE TABLE bi.activity_gold (tenant_id text NOT NULL, activity_date date NOT NULL, purchases bigint NOT NULL,
  unique_customers bigint NOT NULL, amount_minor bigint NOT NULL, PRIMARY KEY (tenant_id, activity_date));
CREATE TABLE bi.proof_runs (stage text NOT NULL, run_id text PRIMARY KEY, status text NOT NULL,
  started_utc timestamptz, passed int, total int, worktree_dirty boolean);
CREATE TABLE bi.finops_architecture (architecture text PRIMARY KEY, layout text, monthly_cost_usd numeric NOT NULL,
  cost_per_million_usd numeric NOT NULL, billed_cost_brl numeric NOT NULL CHECK (billed_cost_brl = 0));
CREATE TABLE bi.finops_tenant (tenant text, architecture text, share numeric, monthly_cost_usd numeric,
  PRIMARY KEY (tenant, architecture));
CREATE TABLE bi.finops_facts (measured_rps numeric, breakeven_rps numeric, cores_under_load numeric,
  baseline_cpu_utilisation numeric, run_id text);
CREATE TABLE bi.tenant_quota (tenant text PRIMARY KEY, quota_rps numeric, admitted_rps numeric);
CREATE TABLE bi.chaos_experiment (name text PRIMARY KEY, status text, rolled_back_after_s numeric, rto_s numeric,
  rpo_s numeric, lost_rows int);
CREATE VIEW bi.recommendations AS
SELECT 1 AS ordem, 'Custo' AS area,
       format('Right-sizing do Fargate: de US$ %s para US$ %s por mês (hipotético).', b.monthly_cost_usd,
              r.monthly_cost_usd) AS recomendacao
  FROM bi.finops_architecture b, bi.finops_architecture r
 WHERE b.architecture = 'fargate_baseline' AND r.architecture = 'fargate_right_sized'
   AND r.monthly_cost_usd < b.monthly_cost_usd
UNION ALL
SELECT 2, 'Arquitetura',
       format('À taxa medida (%s req/s), %s é a opção mais barata; o Lambda só compensa abaixo de %s req/s.',
              f.measured_rps, (SELECT architecture FROM bi.finops_architecture ORDER BY monthly_cost_usd LIMIT 1),
              f.breakeven_rps)
  FROM bi.finops_facts f
UNION ALL
SELECT 3, 'Recuperação', format('Backup a cada 2 s reduziu o RPO de %s s para %s s.', s.rpo_s, p.rpo_s)
  FROM bi.chaos_experiment s, bi.chaos_experiment p
 WHERE s.name = 'restore_drill_single' AND p.name = 'restore_drill_periodic' AND p.rpo_s < s.rpo_s
UNION ALL
SELECT 4, 'Receita', format('%s concentra %s%% da receita sintética do Gold.', tenant_id, round(100 * share, 1))
  FROM (SELECT tenant_id, sum(amount_minor)::numeric / (SELECT sum(amount_minor) FROM bi.activity_gold) AS share
          FROM bi.activity_gold GROUP BY tenant_id ORDER BY share DESC LIMIT 1) top;
"""
GRANTS = """
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'bi_reader') THEN CREATE ROLE bi_reader LOGIN; END IF;
END $$;
ALTER ROLE bi_reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {password};
REVOKE ALL ON DATABASE cloud360 FROM PUBLIC;
GRANT CONNECT ON DATABASE cloud360 TO bi_reader;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA bi TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA bi TO bi_reader;
ALTER ROLE bi_reader SET default_transaction_read_only = on;
"""


def literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def insert(table, rows, columns):
    if not rows:
        return ""
    values = ",\n".join("(" + ", ".join(literal(row.get(column)) for column in columns) + ")" for row in rows)
    return f"INSERT INTO bi.{table} ({', '.join(columns)}) VALUES\n{values};\n"


def collect(index):
    """Read every source through the verified views; raises if a required source is not usable."""
    gold = activity_gold.aggregates(index)
    finops, tenants, chaos = platform.finops_view(index), platform.tenants_view(index), platform.chaos_view(index)
    for name, view, ok in (("gold", gold, "HISTORICAL"), ("finops", finops, "HISTORICAL_EVIDENCE"),
                           ("tenants", tenants, "HISTORICAL_EVIDENCE"), ("chaos", chaos, "HISTORICAL_EVIDENCE")):
        if view.get("state") != ok:
            raise ValueError(f"{name} evidence is not usable: {view.get('state')}")
    runs = []
    for stage, entry in sorted(index.items()):
        if not (STAGE.fullmatch(stage) and isinstance(entry, dict)):
            continue
        listed = [(stage, run) for run in entry.get("runs", [])]
        listed += [(f"{stage}/ui", run) for run in entry.get("dashboard_ui_runs", [])]
        listed += [(stage, run) for run in [entry.get("stream_run")] if run]
        for label, run in listed:
            if isinstance(run, dict) and run.get("run_id") and run.get("status"):
                runs.append({"stage": label, "run_id": run["run_id"], "status": run["status"],
                             "started_utc": run.get("started_utc") or run.get("utc"), "passed": run.get("passed"),
                             "total": run.get("total"), "worktree_dirty": run.get("worktree_dirty")})
    unique = {row["run_id"]: row for row in runs}  # a run listed twice keeps one row
    return {
        "activity_gold": [{**row, "amount_minor": int(row["amount_minor"])} for row in gold["items"]],
        "gold_totals": gold["totals"], "gold_provenance": gold["provenance"],
        "proof_runs": list(unique.values()),
        "finops_architecture": [{"architecture": name, "layout": layout(row), "monthly_cost_usd": row["cost"],
                                 "cost_per_million_usd": row["cost_per_million_inferences"], "billed_cost_brl": 0}
                                for name, row in finops["architectures"].items()],
        "finops_tenant": [{"tenant": tenant, "architecture": name, "share": row["share"], "monthly_cost_usd": row[name]}
                          for tenant, row in finops["tenants"].items() for name in finops["architectures"]],
        "finops_facts": [{"measured_rps": finops["measured"]["rps"],
                          "breakeven_rps": finops["breakeven_rps_vs_right_sized"],
                          "cores_under_load": finops["measured"]["cores_under_load"],
                          "baseline_cpu_utilisation": finops["waste"]["baseline_cpu_utilisation"],
                          "run_id": finops["run_id"]}],
        "tenant_quota": [{"tenant": tenant, "quota_rps": row["quota_rps"], "admitted_rps": row["admitted_rps"]}
                         for tenant, row in tenants["plans"].items()],
        "chaos_experiment": [{"name": name, "status": row["status"], "rolled_back_after_s": row["rolled_back_after_s"],
                              "rto_s": row["measured"].get("rto_s"), "rpo_s": row["measured"].get("rpo_s"),
                              "lost_rows": row["measured"].get("lost_rows")}
                             for name, row in chaos["experiments"].items()],
        "sources": {"finops": finops["run_id"], "tenants": tenants["run_id"], "chaos": chaos["run_id"],
                    "gold": gold["provenance"]["run_id"]},
    }


def layout(row):
    if row.get("tasks"):
        return f"{row['tasks']} x {row['vcpu']} vCPU / {row['gb']} GB"
    return f"{row.get('memory_mb')} MB, {row.get('billed_ms')} ms por requisição"


COLUMNS = {
    "activity_gold": ("tenant_id", "activity_date", "purchases", "unique_customers", "amount_minor"),
    "proof_runs": ("stage", "run_id", "status", "started_utc", "passed", "total", "worktree_dirty"),
    "finops_architecture": ("architecture", "layout", "monthly_cost_usd", "cost_per_million_usd", "billed_cost_brl"),
    "finops_tenant": ("tenant", "architecture", "share", "monthly_cost_usd"),
    "finops_facts": ("measured_rps", "breakeven_rps", "cores_under_load", "baseline_cpu_utilisation", "run_id"),
    "tenant_quota": ("tenant", "quota_rps", "admitted_rps"),
    "chaos_experiment": ("name", "status", "rolled_back_after_s", "rto_s", "rpo_s", "lost_rows"),
}


def load_sql(data, password):
    body = "".join(insert(table, data[table], columns) for table, columns in COLUMNS.items())
    return "BEGIN;\n" + DDL + body + GRANTS.format(password=literal(password)) + "COMMIT;\n"
