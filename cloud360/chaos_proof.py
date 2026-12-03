"""Chaos and recovery proof (PR-25), on disposable lab containers only.

  py -3.10 -B -m cloud360.chaos_proof

Experiments (profiles ``dbre`` + ``chaos``; no host ports, tmpfs database, nothing outside the
``cloud360-lab`` Compose project is touched):

1. dependency loss: pg-dbre is paused for a few seconds while the probe keeps writing. The client
   must fail fast, recover within seconds of the unpause, and lose no acknowledged write.
2. memory pressure: a 48 MiB container without swap or network allocates 256 MiB. The kernel must
   kill only that container, the restart policy must give up after two retries, and the database
   next to it must stay healthy. A control run with 8 MiB exits cleanly.
3. backup and restore drill: the database is destroyed (tmpfs, so every row is gone) and restored
   from the latest logical backup, once with a single backup and once with a backup every 2 s.
   RTO and RPO are measured from the probe's acknowledged writes and the Docker event clock.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from uuid import uuid4

from cloud360 import chaos
from tools import lab

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr25"
DB, CHAOS = ("dbre",), ("dbre", "chaos")
PG = "pg-dbre"
PAUSE_S = 6
PERIODIC_S = 2
DISASTER_AT_S = 15
PROBE_S = {"dependency": 28, "drill": 42}
RTO_LIMIT_S = 30


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def command(*args):
    return ["docker", "compose", "-f", str(lab.COMPOSE), "-p", lab.PROJECT,
            *[item for profile in CHAOS for item in ("--profile", profile)], *args]


def run(*args, stdin=None, stdout=subprocess.PIPE, timeout=120):
    return subprocess.run(command(*args), cwd=ROOT, env=lab.environment(), stdin=stdin, stdout=stdout,
                          stderr=subprocess.PIPE, timeout=timeout)


def compose(*args, timeout=240):
    return lab.compose(*args, profiles=CHAOS, timeout=timeout)


def psql(sql):
    result = run("exec", "-T", PG, "psql", "-X", "-q", "-U", "postgres", "-d", "cloud360", "-v", "ON_ERROR_STOP=1",
                 "-Atc", sql)
    if result.returncode:
        raise RuntimeError(f"psql failed: {result.stderr.decode(errors='replace').strip()[-300:]}")
    return result.stdout.decode().strip()


def pg_ready():
    return run("exec", "-T", PG, "pg_isready", "-q", "-U", "postgres", "-d", "cloud360", timeout=20).returncode == 0


def container(service):
    return compose("ps", "-a", "-q", service).strip()


def inspect(service, template):
    return lab.docker("inspect", container(service), "--format", template, timeout=30)


def labels_of(service):
    cid = container(service)
    return json.loads(lab.docker("inspect", cid, "--format", "{{json .Config.Labels}}", timeout=30)) if cid else {}


def events(service, since):
    """Docker daemon events of one service since ``since`` (host epoch), on the daemon's clock."""
    out = lab.docker("events", "--since", str(int(since) - 120), "--until", str(int(time.time()) + 1),
                     "--filter", f"container={lab.PROJECT}-{service}-1", "--format", "{{.TimeNano}} {{.Action}}",
                     timeout=60)
    rows = [(int(stamp) / 1e9, action.split(":")[0]) for stamp, action in (line.split(" ", 1)
                                                                             for line in out.splitlines() if " " in line)]
    return [row for row in rows if row[0] >= since - 1]  # the query window is wide; keep this experiment's only


def start_probe(table, seconds):
    os.environ.update({"CLOUD360_PROBE_TABLE": table, "CLOUD360_PROBE_SECONDS": str(seconds)})
    compose("up", "-d", "--no-deps", "--force-recreate", "chaos-probe")
    return time.time()


def probe_rows():
    cid = container("chaos-probe")
    return chaos.probe_lines(lab.docker("logs", "-t", cid, timeout=30)) if cid else []


def wait_exited(service, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if inspect(service, "{{.State.Status}}") == "exited":
            return True
        time.sleep(0.5)
    return False


def steady_probe(min_ok=10):
    time.sleep(5)
    rows = probe_rows()
    ok = sum(row[1] == "OK" for row in rows)
    return ok >= min_ok and ok / max(len(rows), 1) >= 0.95, {"attempts": len(rows), "ok": ok}


class Proof:
    def __init__(self):
        self.run_id = f"cloud360-pr25-chaos-{uuid4().hex[:12]}"
        self.checks, self.facts = [], {"experiments": {}}
        self.backups = lab.lab_dir() / "chaos" / "backups"

    def check(self, name, status, **detail):
        status = status if isinstance(status, str) else ("PASS" if status else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str, ensure_ascii=False)[:300]}", flush=True)
        return status == "PASS"

    def execute(self):
        started = utc()
        try:
            lab.require_local_docker()
            lab.stage()
            self.backups.mkdir(parents=True, exist_ok=True)
            compose("up", "-d", "--wait", "--wait-timeout", "120", PG)
            if self.check("dbre_profile_up", pg_ready()):
                self.dependency_loss()
                self.memory_pressure()
                single = self.drill("single", None)
                periodic = self.drill("periodic", PERIODIC_S)
                self.compare(single, periodic)
        except Exception as error:  # record, then always tear down
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        finally:
            self.teardown()
        return self.finish(started)

    # 1 ------------------------------------------------------------------------------------------
    def dependency_loss(self):
        psql("DROP TABLE IF EXISTS chaos_probe; CREATE TABLE chaos_probe(seq int NOT NULL, "
             "created_at timestamptz NOT NULL DEFAULT clock_timestamp())")
        since = start_probe("chaos_probe", PROBE_S["dependency"])

        def inject():
            compose("pause", PG)
            time.sleep(PAUSE_S)
            return {"paused_s": PAUSE_S}

        def rollback():
            if inspect(PG, "{{.State.Paused}}") == "true":
                compose("unpause", PG)

        def recovered():
            rows = probe_rows()
            return bool(rows) and rows[-1][1] == "OK" and any(row[1] == "FAIL" for row in rows), {}

        record = chaos.run(chaos.Experiment(
            "dependency_loss", "With the database paused the client fails fast, it recovers within 3 s of the "
            "unpause, and no acknowledged write is lost.", (PG, "chaos-probe"), PAUSE_S + 5,
            steady_probe, inject, rollback, recovered, recovery_seconds=15), labels_of)
        wait_exited("chaos-probe", PROBE_S["dependency"] + 15)
        rows = probe_rows()
        stamps = dict((action, t) for t, action in reversed(events(PG, since)) if action in ("pause", "unpause"))
        paused, unpaused = stamps.get("pause"), stamps.get("unpause")
        outage = chaos.window(rows, paused, unpaused) if paused and unpaused else {}
        first = chaos.first_ok_after(rows, unpaused) if unpaused else None
        attempts = [row[0] for row in rows if paused and unpaused and paused <= row[0] <= unpaused + 1]
        gaps = [round(b - a, 3) for a, b in zip(attempts, attempts[1:])]
        stored = {int(value) for value in psql("SELECT seq FROM chaos_probe").split()}
        acknowledged = {row[2] for row in rows if row[1] == "OK"}
        record["measured"] = {"outage": outage, "pause_s": round(unpaused - paused, 3) if paused and unpaused else None,
                              "recovery_s": round(first[0] - unpaused, 3) if first else None,
                              "max_attempt_gap_s": max(gaps, default=None), "acknowledged": len(acknowledged),
                              "lost_acknowledged": sorted(acknowledged - stored),
                              "committed_without_ack": len(stored - acknowledged)}
        self.facts["experiments"]["dependency_loss"] = record
        m = record["measured"]
        self.check("dependency_loss_bounded_and_recovered", record["status"] == "PASS",
                   rolled_back_after_s=record["rolled_back_after_s"], steady=record["steady_before"])
        self.check("client_fails_during_outage", outage.get("fail", 0) >= 1 and outage.get("ok", 1) <= 1, **outage)
        self.check("client_fails_fast", m["max_attempt_gap_s"] is not None and m["max_attempt_gap_s"] <= 3.6,
                   max_attempt_gap_s=m["max_attempt_gap_s"])
        self.check("recovers_within_3s_of_unpause", m["recovery_s"] is not None and m["recovery_s"] <= 3,
                   recovery_s=m["recovery_s"])
        self.check("no_acknowledged_write_lost", not m["lost_acknowledged"] and m["acknowledged"] > 0,
                   acknowledged=m["acknowledged"], committed_without_ack=m["committed_without_ack"])

    # 2 ------------------------------------------------------------------------------------------
    def memory_pressure(self):
        os.environ["CLOUD360_CHAOS_ALLOC_MB"] = "8"
        compose("up", "-d", "--no-deps", "--force-recreate", "chaos-memory")
        wait_exited("chaos-memory", 30)
        control = inspect("chaos-memory", "{{.State.OOMKilled}} {{.State.ExitCode}} {{.RestartCount}}").split()
        neighbour = []

        def inject():
            os.environ["CLOUD360_CHAOS_ALLOC_MB"] = "256"
            compose("up", "-d", "--no-deps", "--force-recreate", "chaos-memory")
            began = time.time()
            end, seen, cycles = began + 90, [], []
            while time.time() < end:
                neighbour.append(pg_ready())
                state = inspect("chaos-memory", "{{.State.Status}} {{.State.OOMKilled}} {{.State.ExitCode}} "
                                "{{.RestartCount}}").split()
                if not seen or state[3] != seen[-1][3] or (state[0] == "exited") != (seen[-1][0] == "exited"):
                    cycles.append({"at_s": round(time.time() - began, 1), "state": state[0], "restarts": state[3]})
                seen.append(state)
                if state[0] == "exited" and state[3] == "2":
                    break
                time.sleep(0.5)
            limits = inspect("chaos-memory", "{{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} "
                             "{{.HostConfig.NetworkMode}} {{.HostConfig.PidsLimit}} {{.HostConfig.NanoCpus}}").split()
            return {"final": dict(zip(("state", "oom_killed", "exit_code", "restarts"), seen[-1])), "cycles": cycles,
                    "oom_observations": sum(row[1] == "true" for row in seen),
                    "limits": dict(zip(("memory_bytes", "memory_swap_bytes", "network", "pids", "nano_cpus"), limits))}

        def rollback():
            compose("rm", "-sf", "chaos-memory")

        record = chaos.run(chaos.Experiment(
            "memory_pressure", "A container that exceeds its 48 MiB limit is killed by the kernel, retried twice "
            "and then left stopped, while the database next to it stays healthy.", (PG, "chaos-memory"), 120,
            lambda: (pg_ready(), {}), inject, rollback,
            lambda: (pg_ready() and not container("chaos-memory"), {}), recovery_seconds=15), labels_of)
        injection = record.get("injection", {})
        final, limits = injection.get("final", {}), injection.get("limits", {})
        record["measured"] = {"control": dict(zip(("oom_killed", "exit_code", "restarts"), control)),
                              "neighbour_checks": len(neighbour), "neighbour_healthy": sum(neighbour)}
        self.facts["experiments"]["memory_pressure"] = record
        self.check("memory_control_run_exits_cleanly", control[:2] == ["false", "0"], control=control)
        self.check("memory_pressure_bounded_and_recovered", record["status"] == "PASS",
                   rolled_back_after_s=record.get("rolled_back_after_s"))
        self.check("kernel_kills_only_the_offender", final.get("oom_killed") == "true" and final.get("exit_code") == "137",
                   **final)
        self.check("restart_policy_gives_up_after_two", final.get("restarts") == "2" and final.get("state") == "exited",
                   cycles=injection.get("cycles"))
        self.check("offender_is_capped_without_swap_or_network",
                   limits.get("memory_bytes") == str(48 * 1024 * 1024) and limits.get("memory_swap_bytes") == limits.get(
                       "memory_bytes") and limits.get("network") == "none", **limits)
        self.check("neighbour_database_stays_healthy", bool(neighbour) and all(neighbour),
                   checks=len(neighbour), healthy=sum(neighbour))

    # 3 ------------------------------------------------------------------------------------------
    def backup(self, policy, number, store):
        path = self.backups / f"{self.run_id}-{policy}-{number}.dump"
        with path.open("wb") as handle:
            result = run("exec", "-T", PG, "pg_dump", "-U", "postgres", "-d", "cloud360", "-Fc", "-t", "drill_events",
                         stdout=handle, timeout=60)
        if result.returncode == 0:
            data = path.read_bytes()
            store.append({"path": path, "sha256": sha256(data).hexdigest(), "bytes": len(data), "taken": time.time()})

    def drill(self, policy, interval):
        if not pg_ready():
            compose("up", "-d", "--wait", "--wait-timeout", "120", PG)
        psql("DROP TABLE IF EXISTS drill_events; CREATE TABLE drill_events(seq int NOT NULL, "
             "created_at timestamptz NOT NULL DEFAULT clock_timestamp())")
        backups, stop, state = [], threading.Event(), {}
        since = start_probe("drill_events", PROBE_S["drill"])

        def schedule():
            stop.wait(3)
            number = 0
            while not stop.is_set():
                self.backup(policy, number, backups)
                number += 1
                if interval is None:
                    return
                stop.wait(interval)

        worker = threading.Thread(target=schedule, daemon=True)
        worker.start()

        def inject():
            time.sleep(max(0.0, since + DISASTER_AT_S - time.time()))
            stop.set()
            worker.join(timeout=60)
            compose("rm", "-sf", PG)  # tmpfs storage: every row is gone
            return {"backups_taken": len(backups)}

        def rollback():
            stop.set()
            compose("up", "-d", "--wait", "--wait-timeout", "120", PG)
            if not backups:
                state["restore"] = {"error": "no backup"}
                return
            latest = backups[-1]
            verified = sha256(latest["path"].read_bytes()).hexdigest() == latest["sha256"]
            with latest["path"].open("rb") as handle:
                result = run("exec", "-T", PG, "pg_restore", "-U", "postgres", "-d", "cloud360", "--exit-on-error",
                             stdin=handle, timeout=120)
            state["restore"] = {"checksum_verified": verified, "exit_code": result.returncode,
                                "backup_bytes": latest["bytes"], "backup_number": len(backups) - 1}

        def recovered():
            rows = probe_rows()
            return bool(rows) and rows[-1][1] == "OK" and any(row[1] == "FAIL" for row in rows), {}

        record = chaos.run(chaos.Experiment(
            f"restore_drill_{policy}", "After the database is destroyed, it is restored from the latest verified "
            "backup and accepts writes again within 30 s; every acknowledged write up to the backup point is back.",
            (PG, "chaos-probe"), 90, steady_probe, inject, rollback, recovered, recovery_seconds=30), labels_of)
        wait_exited("chaos-probe", PROBE_S["drill"] + 30)
        rows = probe_rows()
        stamps = [t for t, action in events(PG, since) if action in ("kill", "die", "stop")]
        disaster = min(stamps) if stamps else None
        restored = {int(value) for value in psql("SELECT seq FROM drill_events").split()}
        first = chaos.first_ok_after(rows, disaster) if disaster else None
        point = chaos.recovery_point(rows, restored, disaster) if disaster else {}
        record["measured"] = {"restore": state.get("restore"), "backups": len(backups),
                              "backup_interval_s": interval, "rto_s": round(first[0] - disaster, 3) if first else None,
                              **point}
        self.facts["experiments"][record["name"]] = record
        m = record["measured"]
        restore = m["restore"] or {}
        self.check(f"drill_{policy}_restored_and_accepting_writes", record["status"] == "PASS"
                   and restore.get("exit_code") == 0, restore=restore)
        self.check(f"drill_{policy}_backup_checksum_verified", restore.get("checksum_verified") is True)
        self.check(f"drill_{policy}_rto_under_{RTO_LIMIT_S}s", m["rto_s"] is not None and m["rto_s"] <= RTO_LIMIT_S,
                   rto_s=m["rto_s"])
        self.check(f"drill_{policy}_no_hole_before_backup_point", point.get("restored", 0) > 0
                   and not point.get("holes_before_backup_point"), restored=point.get("restored"),
                   lost_rows=point.get("lost_rows"), rpo_s=point.get("rpo_s"))
        if policy == "periodic" and backups:
            self.corrupted(backups[-1])
        return m

    def corrupted(self, latest):
        data = latest["path"].read_bytes()
        broken = latest["path"].with_name(latest["path"].stem + "-truncated.dump")
        broken.write_bytes(data[: len(data) // 2])
        mismatch = sha256(broken.read_bytes()).hexdigest() != latest["sha256"]
        with broken.open("rb") as handle:
            listed = run("exec", "-T", PG, "pg_restore", "--list", stdin=handle, timeout=60)
        with broken.open("rb") as handle:
            restored = run("exec", "-T", PG, "pg_restore", "-U", "postgres", "-d", "cloud360", "--exit-on-error",
                           "--clean", "--if-exists", stdin=handle, timeout=60)
        self.check("truncated_backup_detected", mismatch and restored.returncode != 0,
                   checksum_mismatch=mismatch, list_exit=listed.returncode, restore_exit=restored.returncode)

    def compare(self, single, periodic):
        rpo_single, rpo_periodic = single.get("rpo_s"), periodic.get("rpo_s")
        self.facts["rpo_comparison"] = {"single_backup_rpo_s": rpo_single, "periodic_backup_rpo_s": rpo_periodic,
                                        "periodic_interval_s": PERIODIC_S,
                                        "single_lost_rows": single.get("lost_rows"),
                                        "periodic_lost_rows": periodic.get("lost_rows")}
        self.check("periodic_backup_rpo_within_interval", rpo_periodic is not None
                   and rpo_periodic <= PERIODIC_S + 2.0, rpo_s=rpo_periodic, interval_s=PERIODIC_S)
        self.check("periodic_backup_loses_less_than_single", None not in (rpo_single, rpo_periodic)
                   and rpo_periodic < rpo_single, single_rpo_s=rpo_single, periodic_rpo_s=rpo_periodic)

    # --------------------------------------------------------------------------------------------
    def teardown(self):
        for attempt in range(3):
            try:
                if container(PG) and inspect(PG, "{{.State.Paused}}") == "true":
                    compose("unpause", PG)
                compose("rm", "-sf", "chaos-probe", "chaos-memory", PG)
                break
            except Exception as error:  # transient Docker errors: retry, then record
                if attempt == 2:
                    self.check("teardown", False, error=str(error)[:300])
                time.sleep(2)
        for path in self.backups.glob(f"{self.run_id}-*.dump"):
            path.unlink()  # this run's own disposable dumps (outside the repository)
        left = [row for row in lab.status() if row["service"] in ("chaos-probe", "chaos-memory", PG)]
        self.check("teardown_leaves_no_chaos_container", not left, left=left)

    def finish(self, started):
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools"], cwd=ROOT,
                                    capture_output=True, text=True).stdout.strip())
        status = "PASS" if self.checks and all(r["status"] in ("PASS", "SKIP") for r in self.checks) else "FAIL"
        record = {"run_id": self.run_id, "status": status, "started_utc": started, "finished_utc": utc(),
                  "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
                  "scope": "bounded chaos experiments on disposable cloud360-lab containers (tmpfs PostgreSQL, "
                           "probe and memory-capped allocator): dependency loss, memory pressure, destroy-and-restore "
                           "drills with two backup policies; no host ports, nothing outside the lab project",
                  "checks": self.checks, "facts": self.facts}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, sort_keys=True, default=str, ensure_ascii=False).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(),
                          "sha256": sha256(data).hexdigest(),
                          "passed": sum(r["status"] == "PASS" for r in self.checks),
                          "total": len(self.checks)}, indent=2))
        return record


if __name__ == "__main__":
    raise SystemExit(0 if Proof().execute()["status"] == "PASS" else 1)
