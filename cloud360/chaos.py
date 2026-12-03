"""Bounded chaos experiments for the Cloud 360 lab (PR-25).

An experiment names a hypothesis, the Compose services it may touch, a deadline and four steps:
``steady`` (must hold before anything is injected), ``inject``, ``rollback`` (always runs, even
when ``inject`` fails) and ``recovered`` (polled until it holds or the recovery budget ends).

Fail-closed blast radius: every target must be a container of the ``cloud360-lab`` Compose project
carrying the ``cloud360.lab`` label, and it must be listed in the experiment. Anything else raises
before the first fault, so an experiment can never reach other projects or the host.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Callable

LAB_LABELS = {"cloud360.lab": "true", "com.docker.compose.project": "cloud360-lab"}


class BlastRadiusError(RuntimeError):
    pass


def assert_in_blast_radius(service, labels, allowed):
    """Raise unless ``labels`` belong to a lab container of an allowed Compose service."""
    labels = labels or {}
    missing = [key for key, value in LAB_LABELS.items() if labels.get(key) != value]
    if missing:
        raise BlastRadiusError(f"{service}: not a cloud360 lab container ({', '.join(missing)})")
    if service not in allowed or labels.get("com.docker.compose.service") != service:
        raise BlastRadiusError(f"{service}: outside the experiment's declared targets")


@dataclass
class Experiment:
    name: str
    hypothesis: str
    targets: tuple
    max_seconds: float
    steady: Callable[[], tuple]
    inject: Callable[[], dict]
    rollback: Callable[[], None]
    recovered: Callable[[], tuple]
    recovery_seconds: float = 30.0
    details: dict = field(default_factory=dict)


def run(experiment, labels_of, clock=time.monotonic, sleep=time.sleep):
    """Run one experiment; returns a JSON-ready record. ``labels_of(service)`` reads container labels."""
    record = {"name": experiment.name, "hypothesis": experiment.hypothesis, "targets": list(experiment.targets),
              "max_seconds": experiment.max_seconds, "recovery_budget_s": experiment.recovery_seconds,
              "started_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}
    for service in experiment.targets:
        assert_in_blast_radius(service, labels_of(service), experiment.targets)
    ok, detail = experiment.steady()
    record["steady_before"] = {"ok": bool(ok), **(detail or {})}
    if not ok:
        record.update(status="ABORTED", reason="steady_state_not_met")
        return record
    started = clock()
    try:
        record["injection"] = experiment.inject() or {}
    except Exception as error:  # the fault itself failed: still roll back, then report
        record["injection"] = {"error": f"{type(error).__name__}: {str(error)[:300]}"}
    finally:
        experiment.rollback()
        record["rolled_back_after_s"] = round(clock() - started, 3)
    record["within_deadline"] = record["rolled_back_after_s"] <= experiment.max_seconds
    deadline, ok, detail = clock() + experiment.recovery_seconds, False, {}
    while True:
        ok, detail = experiment.recovered()
        if ok or clock() >= deadline:
            break
        sleep(0.5)
    record["recovered"] = {"ok": bool(ok), "after_rollback_s": round(clock() - started - record["rolled_back_after_s"], 3),
                           **(detail or {})}
    failed = "error" in record["injection"] or not record["within_deadline"] or not ok
    record["status"] = "FAIL" if failed else "PASS"
    return record


def parse_ts(text):
    """Docker RFC 3339 timestamp (nanoseconds, Z) -> seconds since the epoch, as float."""
    text = text.strip().rstrip("Z")
    whole, _, fraction = text.partition(".")
    seconds = datetime.fromisoformat(whole).replace(tzinfo=timezone.utc).timestamp()
    return seconds + (float("0." + fraction) if fraction else 0.0)


def probe_lines(log):
    """``docker logs -t`` output of the chaos probe -> [(epoch_s, "OK"|"FAIL", seq)]."""
    rows = []
    for line in log.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in ("OK", "FAIL") and parts[2].isdigit():
            rows.append((parse_ts(parts[0]), parts[1], int(parts[2])))
    return rows


def window(rows, start, end):
    """Summary of probe attempts between two instants."""
    inside = [row for row in rows if start <= row[0] <= end]
    return {"attempts": len(inside), "ok": sum(row[1] == "OK" for row in inside),
            "fail": sum(row[1] == "FAIL" for row in inside)}


def first_ok_after(rows, instant):
    return next((row for row in rows if row[0] > instant and row[1] == "OK"), None)


def recovery_point(rows, restored, disaster):
    """RPO from the probe's acknowledged writes: acknowledged before ``disaster`` but missing after restore."""
    acknowledged = [row for row in rows if row[1] == "OK" and row[0] < disaster]
    kept = [row for row in acknowledged if row[2] in restored]
    lost = [row[2] for row in acknowledged if row[2] not in restored]
    last = max(kept, key=lambda row: row[0]) if kept else None
    holes = [row[2] for row in acknowledged if last and row[0] <= last[0] and row[2] not in restored]
    return {"acknowledged": len(acknowledged), "restored": len(kept), "lost_rows": len(lost),
            "rpo_s": round(disaster - last[0], 3) if last else None, "holes_before_backup_point": holes}
