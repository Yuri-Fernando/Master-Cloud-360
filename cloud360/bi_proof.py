"""PR-27 · BI over the Gold and the proofs: PostgreSQL schema ``bi`` + Grafana dashboard.

  py -3.10 -B -m cloud360.bi_proof

Starts the disposable pg-dbre (tmpfs) and Grafana (with the Prometheus and Loki it depends on),
loads the verified evidence into ``bi`` through ``cloud360.bi``, then queries every panel of the
provisioned dashboard ``cloud360-bi`` through Grafana's own API, as the read-only ``bi_reader``.
Totals are reconciled with the Gold Parquet; the reader is shown unable to write or to read
outside ``bi``. Loopback only; nothing talks to a cloud account.
"""

import base64
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from cloud360 import bi, catalog
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr27"
INDEX = ROOT / "docs/evidence/cloud360/index.json"
DASHBOARD = ROOT / "cloud360/labs/observability/grafana/provisioning/dashboards/json/cloud360-bi.json"
PROFILES = ("dbre", "observability")
SERVICES = ("pg-dbre", "grafana", "prometheus", "loki")
GRAFANA = 13000


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(*args, stdin=None, timeout=120):
    return subprocess.run(["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT,
                           *[item for profile in PROFILES for item in ("--profile", profile)], *args],
                          cwd=ROOT, env=lab.environment(), input=stdin, capture_output=True, timeout=timeout)


def psql(sql, user="postgres"):
    """SQL through stdin, so no value (the reader password included) appears in a process argument."""
    result = run("exec", "-T", "pg-dbre", "psql", "-X", "-q", "-U", user, "-d", "cloud360", "-v", "ON_ERROR_STOP=1",
                 "-At", "-f", "-", stdin=sql.encode())
    return result.returncode, result.stdout.decode().strip(), result.stderr.decode(errors="replace").strip()


def grafana(method, path, body=None):
    password = lab.lab_secrets()["CLOUD360_GRAFANA_PASSWORD"]
    connection = HTTPConnection("127.0.0.1", GRAFANA, timeout=20)
    headers = {"Authorization": "Basic " + base64.b64encode(f"admin:{password}".encode()).decode(),
               "Content-Type": "application/json"}
    try:
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read() or b"null")
    finally:
        connection.close()


def frame_rows(payload, ref="A"):
    """Grafana /api/ds/query result -> list of rows (dicts) of the first frame."""
    frames = (payload.get("results", {}).get(ref) or {}).get("frames") or []
    if not frames:
        return []
    names = [field["name"] for field in frames[0]["schema"]["fields"]]
    columns = frames[0]["data"]["values"]
    return [dict(zip(names, values)) for values in zip(*columns)] if columns else []


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr27-bi-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str, ensure_ascii=False)[:300]}", flush=True)
        return status == "PASS"

    def execute(self):
        started, up = utc(), False
        try:
            lab.require_local_docker()
            busy = [port for port in (GRAFANA, 19090, 13100) if not lab.port_free(port)]
            if not self.check("preflight_ports_free", not busy, busy=busy):
                return self.finish(started)
            data = bi.collect(catalog.read_json(INDEX))
            self.facts["sources"] = data["sources"]
            self.facts["rows"] = {table: len(data[table]) for table in bi.COLUMNS}
            self.check("evidence_sources_verified", all(self.facts["rows"].values()), **self.facts["rows"])
            lab.stage()
            up = True
            lab.compose("up", "-d", "--wait", "--wait-timeout", "180", *SERVICES, profiles=PROFILES)
            code, _, err = psql(bi.load_sql(data, lab.lab_secrets()["CLOUD360_BI_READER_PASSWORD"]))
            if self.check("bi_schema_loaded", code == 0, error=err[-300:] if code else None):
                self.reader_is_read_only()
                self.dashboard(data)
        except Exception as error:  # record and tear down
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            self.teardown(up)
        return self.finish(started)

    def reader_is_read_only(self):
        psql("DROP TABLE IF EXISTS public.bi_probe; CREATE TABLE public.bi_probe(x int); INSERT INTO public.bi_probe VALUES (1);")
        attempts = {
            "insert_into_bi": "INSERT INTO bi.tenant_quota VALUES ('x', 1, 1);",
            "create_table_in_bi": "CREATE TABLE bi.x(y int);",
            "create_table_in_public": "CREATE TABLE public.x(y int);",
            "read_outside_bi": "SELECT * FROM public.bi_probe;",
            "disable_read_only": "SET default_transaction_read_only = off; INSERT INTO bi.tenant_quota VALUES ('x', 1, 1);",
        }
        refused = {name: psql(sql, user="bi_reader")[0] != 0 for name, sql in attempts.items()}
        code, count, _ = psql("SELECT count(*) FROM bi.activity_gold;", user="bi_reader")
        self.check("reader_reads_bi", code == 0 and int(count or 0) > 0, rows=count)
        self.check("reader_cannot_write_or_read_outside_bi", all(refused.values()), refused=refused)

    def wait_grafana(self):
        end = time.time() + 300  # first boot runs Grafana's own schema migrations (~2 min here)
        while time.time() < end:
            try:
                status, body = grafana("GET", "/api/dashboards/uid/cloud360-bi")
                if status == 200:
                    return body
            except OSError:
                pass
            time.sleep(2)
        return None

    def dashboard(self, data):
        provisioned = self.wait_grafana()
        panels = (provisioned or {}).get("dashboard", {}).get("panels", [])
        expected = json.loads(DASHBOARD.read_text(encoding="utf-8"))["panels"]
        self.check("dashboard_provisioned", len(panels) == len(expected) > 0, panels=len(panels))
        status, source = grafana("GET", "/api/datasources/uid/cloud360-bi")
        secret = lab.lab_secrets()["CLOUD360_BI_READER_PASSWORD"]
        self.check("datasource_uses_read_only_reader_and_hides_secret",
                   status == 200 and source.get("user") == "bi_reader" and secret not in json.dumps(source)
                   and source.get("secureJsonFields", {}).get("password") is True,
                   user=source.get("user") if isinstance(source, dict) else None)
        results = {}
        for panel in expected:
            target = panel["targets"][0]
            status, payload = grafana("POST", "/api/ds/query", {
                "queries": [{"refId": "A", "datasource": {"uid": "cloud360-bi"}, "rawSql": target["rawSql"],
                             "format": "table"}], "from": "now-180d", "to": "now"})
            rows = frame_rows(payload) if status == 200 else []
            error = (payload.get("results", {}).get("A") or {}).get("error") if isinstance(payload, dict) else None
            results[panel["title"]] = {"status": status, "rows": len(rows), "error": error, "sample": rows[:6]}
        self.facts["panels"] = results
        self.check("every_panel_returns_rows_through_grafana", all(r["status"] == 200 and r["rows"] > 0 and not r["error"]
                                                                   for r in results.values()),
                   panels={title: r["rows"] for title, r in results.items()})
        status, payload = grafana("POST", "/api/ds/query", {"queries": [{
            "refId": "A", "datasource": {"uid": "cloud360-bi"}, "format": "table",
            "rawSql": "SELECT sum(purchases) AS purchases, sum(amount_minor) AS amount_minor, count(*) AS groups "
                      "FROM bi.activity_gold"}], "from": "now-1h", "to": "now"})
        totals = (frame_rows(payload) or [{}])[0]
        expected_totals = data["gold_totals"]
        self.facts["reconciliation"] = {"grafana": totals, "gold_parquet": expected_totals}
        self.check("gold_totals_reconcile_with_parquet",
                   totals.get("purchases") == expected_totals["purchases"]
                   and str(int(totals.get("amount_minor") or -1)) == expected_totals["amount_minor"]
                   and totals.get("groups") == expected_totals["groups"], grafana=totals, parquet=expected_totals)
        recommendations = results.get("Recomendações calculadas em SQL", {}).get("sample", [])
        self.check("recommendations_cover_cost_architecture_recovery_revenue",
                   {row.get("Área") for row in recommendations} == {"Custo", "Arquitetura", "Recuperação", "Receita"},
                   recommendations=[row.get("Recomendação") for row in recommendations])
        cost = results.get("Custo mensal hipotético por arquitetura (US$, custo cobrado R$ 0)", {}).get("sample", [])
        self.check("cost_panel_shows_billed_zero", bool(cost) and all(float(row.get("Custo cobrado (R$)", 1)) == 0
                                                                      for row in cost))

    def teardown(self, up):
        left = []
        if up:
            for attempt in range(3):
                try:
                    lab.compose("rm", "-sf", *SERVICES, profiles=PROFILES)
                    break
                except RuntimeError as error:
                    left = [f"teardown error: {str(error)[-200:]}"]
                    time.sleep(3)
            left += [row["name"] for row in lab.status() if row["service"] in SERVICES]
        ports = [port for port in (GRAFANA, 19090, 13100) if not lab.port_free(port)]
        self.check("teardown_verified", not left and not ports, containers=left, ports=ports)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(r["status"] in ("PASS", "SKIP") for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "loopback; disposable PostgreSQL (tmpfs) schema bi loaded from verified evidence (Gold "
                           "Parquet, proof runs, hypothetical FinOps, quotas, chaos); Grafana 12.4.16 dashboard queried "
                           "through its API as a SELECT-only role",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(payload)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(payload).hexdigest(),
                          "passed": sum(r["status"] == "PASS" for r in self.checks), "total": len(self.checks)},
                         indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
