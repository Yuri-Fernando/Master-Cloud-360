"""DBRE proof: versioned Flyway migrations on an ephemeral PostgreSQL 16 lab.

  py -3.10 -B -m cloud360.flyway_proof

Scenarios (all inside the ``dbre`` Compose profile, tmpfs storage, no host ports):
empty base -> V1; populate 40,000 synthetic rows; EXPLAIN before/after the index;
upgrade a populated base to the latest version with rows preserved; re-run applies
nothing; an edited migration is detected by checksum validation; an invalid migration
fails atomically and leaves data and history intact; pg_dump/pg_restore keeps rows and
the migration history; a rebuild from scratch reaches the same schema. Teardown removes
the containers. Nothing here talks to a cloud account.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr17"
MIGRATIONS = ROOT / "cloud360/labs/dbre/migrations"
ROWS = 40000
LOOKUP = "SELECT SUM(amount_minor) FROM purchases WHERE tenant_id = 'tenant-0' AND customer_id = 44"
DATA_HASH = "SELECT md5(string_agg(concat_ws(',', tenant_id, event_id, customer_id, amount_minor), ';' " \
            "ORDER BY tenant_id, event_id)) FROM purchases"
SCHEMA = ("SELECT string_agg(concat_ws(':', table_name, column_name, data_type, is_nullable, column_default), ';' "
          "ORDER BY table_name, column_name) FROM information_schema.columns WHERE table_name = 'purchases'")
INDEXES = "SELECT string_agg(indexdef, ';' ORDER BY indexname) FROM pg_indexes WHERE tablename = 'purchases'"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(*args, timeout=300):
    return subprocess.run(["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT, *args], cwd=ROOT,
                          env=lab.environment(), capture_output=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


def psql(database, sql):
    result = run("--profile", "dbre", "exec", "-T", "pg-dbre", "psql", "-X", "-q", "-U", "postgres", "-d", database,
                 "-v", "ON_ERROR_STOP=1", "-Atc", sql)
    if result.returncode:
        raise RuntimeError(f"psql failed: {result.stderr.strip()[-300:]}")
    return result.stdout.strip()


def flyway(database, command, *extra, locations="filesystem:/flyway/sql"):
    result = run("--profile", "dbre", "--profile", "migrate", "run", "--rm", "--no-deps", "flyway",
                 f"-url=jdbc:postgresql://pg-dbre:5432/{database}", f"-locations={locations}",
                 "-outputType=json", command, *extra)
    try:
        start = result.stdout.index("{")
        payload = json.loads(result.stdout[start:result.stdout.rindex("}") + 1])
    except ValueError:
        payload = {"raw": (result.stdout + result.stderr).strip()[-400:]}
    return result.returncode, payload


def history(database):
    rows = psql(database, "SELECT version, success, checksum FROM flyway_schema_history WHERE version IS NOT NULL "
                          "ORDER BY installed_rank")
    return [row.split("|") for row in rows.splitlines() if row]


def plan_node(database):
    """Node types and index names used by the per-customer lookup."""
    plan = json.loads(psql(database, f"EXPLAIN (FORMAT JSON) {LOOKUP}"))[0]["Plan"]
    nodes, stack = [], [plan]
    while stack:
        node = stack.pop()
        nodes.append(node["Node Type"] + (f":{node['Index Name']}" if "Index Name" in node else ""))
        stack.extend(node.get("Plans", []))
    return nodes


def valid(payload):
    """Flyway 10 with -outputType=json exits 0 on failed validation; read the result instead."""
    return payload.get("validationSuccessful") is True


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr17-dbre-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {}

    def check(self, name, ok, **detail):
        self.checks.append({"name": name, "status": "PASS" if ok else "FAIL", **detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {json.dumps(detail, default=str)[:300]}", flush=True)
        return ok

    def execute(self):
        started = utc()
        try:
            lab.require_local_docker()
            lab.stage()
            result = run("--profile", "dbre", "up", "-d", "--wait", "--wait-timeout", "120", "pg-dbre")
            if not self.check("dbre_profile_up", result.returncode == 0, stderr=result.stderr.strip()[-200:]):
                return self.finish(started)
            self.scenarios()
        except Exception as error:  # record and continue to teardown
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:300]}")
        finally:
            self.teardown()
        return self.finish(started)

    def scenarios(self):
        code, out = flyway("cloud360", "migrate", "-target=1")
        self.check("empty_base_migrates_to_v1", code == 0 and [row[0] for row in history("cloud360")] == ["1"],
                   executed=out.get("migrationsExecuted"))
        psql("cloud360", f"INSERT INTO purchases SELECT 'tenant-' || (n % 4), n, n % 5000, n % 3000 "
                         f"FROM generate_series(1, {ROWS}) AS g(n); ANALYZE purchases")
        before_hash = psql("cloud360", DATA_HASH)
        before_plan = plan_node("cloud360")

        code, out = flyway("cloud360", "migrate")
        rows = int(psql("cloud360", "SELECT count(*) FROM purchases"))
        after_hash = psql("cloud360", DATA_HASH)
        brl = int(psql("cloud360", "SELECT count(*) FROM purchases WHERE currency = 'BRL'"))
        self.check("populated_base_upgrades_to_latest",
                   code == 0 and [row[0] for row in history("cloud360")] == ["1", "2", "3"],
                   executed=out.get("migrationsExecuted"), target=out.get("targetSchemaVersion"))
        self.check("rows_preserved_after_upgrade", rows == ROWS and after_hash == before_hash and brl == ROWS,
                   rows=rows, currency_backfilled=brl)
        psql("cloud360", "ANALYZE purchases")
        after_plan = plan_node("cloud360")
        uses = lambda nodes: any(node.endswith(":purchases_customer") for node in nodes)  # noqa: E731
        self.check("index_migration_changes_plan", not uses(before_plan) and uses(after_plan),
                   before=before_plan, after=after_plan)

        code, out = flyway("cloud360", "migrate")
        self.check("rerun_applies_nothing", code == 0 and out.get("migrationsExecuted") == 0 and
                   len(history("cloud360")) == 3, executed=out.get("migrationsExecuted"))

        code, out = flyway("cloud360", "validate")
        self.check("validate_passes_on_untouched_scripts", code == 0 and valid(out),
                   valid=out.get("validationSuccessful"))
        staged = lab.lab_dir() / "dbre/migrations/V2__index_purchases_customer.sql"
        original = staged.read_bytes()
        try:
            staged.write_bytes(original + b"\n-- edited after being applied\n")
            code, out = flyway("cloud360", "validate")
            errors = [row.get("errorDetails", {}).get("errorCode") for row in out.get("invalidMigrations", [])]
            self.check("edited_migration_detected_by_checksum", not valid(out) and "CHECKSUM_MISMATCH" in errors,
                       errors=errors)
        finally:
            staged.write_bytes(original)

        code, out = flyway("cloud360", "migrate", locations="filesystem:/flyway/sql,filesystem:/flyway/negative")
        intact = (int(psql("cloud360", "SELECT count(*) FROM purchases")) == ROWS and
                  psql("cloud360", DATA_HASH) == before_hash and
                  [row[0] for row in history("cloud360")] == ["1", "2", "3"] and
                  psql("cloud360", "SELECT count(*) FROM pg_constraint WHERE conname = 'purchases_amount_cap'") == "0")
        self.check("invalid_migration_fails_atomically", code != 0 and intact, exit_code=code)

        dump = run("--profile", "dbre", "exec", "-T", "pg-dbre", "sh", "-c",
                   "pg_dump -U postgres -Fc -d cloud360 -f /tmp/cloud360.dump && "
                   "createdb -U postgres restored && pg_restore -U postgres --exit-on-error -d restored /tmp/cloud360.dump")
        restored_ok = dump.returncode == 0
        same = restored_ok and psql("restored", DATA_HASH) == before_hash and \
            [row[:2] for row in history("restored")] == [row[:2] for row in history("cloud360")]
        code, out = flyway("restored", "validate") if restored_ok else (1, {})
        self.check("backup_restore_keeps_rows_and_history", same and code == 0 and valid(out),
                   restore_exit=dump.returncode)

        psql("cloud360", "SELECT 1")
        psql("postgres", "CREATE DATABASE rebuild")
        code, out = flyway("rebuild", "migrate")
        equal = (psql("rebuild", SCHEMA) == psql("cloud360", SCHEMA) and
                 psql("rebuild", INDEXES) == psql("cloud360", INDEXES))
        self.check("rebuild_from_scratch_matches_schema", code == 0 and equal, executed=out.get("migrationsExecuted"))
        self.facts["history"] = history("cloud360")
        self.facts["data_md5"] = before_hash
        self.facts["migrations_sha256"] = {path.name: sha256(path.read_bytes()).hexdigest()
                                           for path in sorted(MIGRATIONS.glob("V*.sql"))}
        self.facts["engine"] = psql("cloud360", "SHOW server_version")

    def teardown(self):
        result = run("--profile", "dbre", "--profile", "migrate", "rm", "--stop", "--force", "-v", "pg-dbre",
                     "flyway")
        remaining = [row["name"] for row in lab.status() if row["service"] in ("pg-dbre", "flyway")]
        self.check("teardown_verified", result.returncode == 0 and not remaining, remaining=remaining)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(row["status"] == "PASS" for row in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "ephemeral PostgreSQL 16 + Flyway 10.10.0 in the local dbre profile; synthetic rows",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(row["status"] == "PASS" for row in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
