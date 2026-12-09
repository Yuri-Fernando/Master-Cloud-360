"""Local runner for a SUBSET of Azure Data Factory pipeline JSON (semantic equivalence: PARTIAL).

What it interprets (the parts that decide whether a pipeline is correct):
- activities: Lookup, Copy, GetMetadata, IfCondition, ForEach (isSequential / batchCount), ExecutePipeline,
  DatabricksNotebook, Web, Wait, Until, SetVariable, AppendVariable, Fail;
- ``dependsOn`` with Succeeded / Failed / Completed / Skipped conditions (AND across dependencies);
- activity ``policy``: retry, retryIntervalInSeconds, timeout ("d.hh:mm:ss");
- expressions: ``@pipeline().parameters.x``, ``@activity('A').output...``, ``@variables('v')``, ``@item()``,
  string interpolation ``@{...}``, and functions (concat, equals, greater, less, and, or, not, if, length,
  empty, string, int, add, sub, coalesce, utcNow, formatDateTime, addDays, convertFromUtc, json, contains);
- pipeline status like ADF: a failure is "handled" when a dependent with a Failed/Completed condition ran
  (try/catch pattern); otherwise any failed activity fails the pipeline;
- schedule trigger: next fire times for a recurrence in a Windows time zone id (e.g. 02:00
  "E. South America Standard Time" -> America/Sao_Paulo), computed with zoneinfo.

What it does NOT do: integration runtimes, linked services/datasets resolution, data flows, ARM deployment,
monitoring APIs, billing. Activity *effects* are provided by handlers (local functions), declared per run.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import re
import threading
import time
from typing import Any, Callable
from zoneinfo import ZoneInfo

WINDOWS_TZ = {"E. South America Standard Time": "America/Sao_Paulo", "UTC": "UTC"}


class AdfError(RuntimeError):
    pass


# ------------------------------------------------------------------ expression language
_TOKEN = re.compile(r"\s*(?:(?P<num>-?\d+(?:\.\d+)?)|(?P<str>'(?:[^']|'')*')|(?P<name>[A-Za-z_][A-Za-z0-9_]*)|(?P<op>[().,\[\]]))")


def _tokens(text: str) -> list[tuple[str, str]]:
    pos, out = 0, []
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            if text[pos:].strip() == "":
                break
            raise AdfError(f"bad expression near: {text[pos:pos + 20]!r}")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, text: str, ctx: "Context"):
        self.toks, self.i, self.ctx = _tokens(text), 0, ctx

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, value=None):
        tok = self.peek()
        if value is not None and tok[1] != value:
            raise AdfError(f"expected {value!r}, got {tok[1]!r}")
        self.i += 1
        return tok

    def parse(self):
        value = self.expr()
        if self.i != len(self.toks):
            raise AdfError(f"trailing tokens in expression: {self.toks[self.i:]}")
        return value

    def expr(self):
        kind, tok = self.take()
        if kind == "num":
            value = float(tok) if "." in tok else int(tok)
        elif kind == "str":
            value = tok[1:-1].replace("''", "'")
        elif kind == "name":
            if tok in ("true", "false") and self.peek()[1] != "(":
                value = tok == "true"
            elif tok == "null" and self.peek()[1] != "(":
                value = None
            else:
                self.take("(")
                args = []
                while self.peek()[1] != ")":
                    args.append(self.expr())
                    if self.peek()[1] == ",":
                        self.take(",")
                self.take(")")
                value = self.ctx.call(tok, args)
        else:
            raise AdfError(f"unexpected token {tok!r}")
        while self.peek()[1] in (".", "["):
            if self.take()[1] == ".":
                _, key = self.take()
                value = _get(value, key)
            else:
                key = self.expr()
                self.take("]")
                value = _get(value, key)
        return value


def _get(obj, key):
    try:
        return obj[key]
    except (KeyError, IndexError, TypeError) as error:
        raise AdfError(f"property {key!r} not found") from error


@dataclass
class Context:
    parameters: dict
    variables: dict
    outputs: dict = field(default_factory=dict)
    item: Any = None
    now: datetime = field(default_factory=lambda: datetime(2025, 6, 30, 5, 0, tzinfo=timezone.utc))

    def call(self, name, args):
        f = {
            "pipeline": lambda: {"parameters": self.parameters, "RunId": "local-run", "TriggerTime": self.now.isoformat()},
            "trigger": lambda: {"scheduledTime": self.now.isoformat(), "startTime": self.now.isoformat()},
            "activity": lambda a: {"output": self.outputs[a]} if a in self.outputs else _missing(a),
            "variables": lambda v: self.variables[v], "item": lambda: self.item,
            "concat": lambda *a: "".join(str(x) for x in a), "equals": lambda a, b: a == b,
            "greater": lambda a, b: a > b, "less": lambda a, b: a < b, "and": lambda *a: all(a), "or": lambda *a: any(a),
            "not": lambda a: not a, "if": lambda c, a, b: a if c else b, "length": lambda a: len(a),
            "empty": lambda a: not a, "string": lambda a: a if isinstance(a, str) else json.dumps(a),
            "int": lambda a: int(a), "add": lambda a, b: a + b, "sub": lambda a, b: a - b,
            "coalesce": lambda *a: next((x for x in a if x is not None), None), "contains": lambda a, b: b in a,
            "json": lambda a: json.loads(a), "utcNow": lambda *fmt: _fmt(self.now, fmt[0] if fmt else None),
            "formatDateTime": lambda ts, fmt="yyyy-MM-ddTHH:mm:ssZ": _fmt(_parse_ts(ts), fmt),
            "addDays": lambda ts, n, fmt=None: _fmt(_parse_ts(ts) + timedelta(days=n), fmt),
            "convertFromUtc": lambda ts, tz, fmt=None: _fmt(_parse_ts(ts).astimezone(ZoneInfo(WINDOWS_TZ.get(tz, tz))), fmt),
        }.get(name)
        if f is None:
            raise AdfError(f"function {name}() is not supported by the local runner")
        return f(*args)


def _missing(name):
    raise AdfError(f"activity('{name}') has no output (not run yet, skipped or failed)")


def _parse_ts(ts) -> datetime:
    if isinstance(ts, datetime):
        return ts
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _fmt(ts: datetime, fmt: str | None):
    if not fmt:
        return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ") if ts.tzinfo else ts.isoformat()
    py = fmt.replace("yyyy", "%Y").replace("MM", "%m").replace("dd", "%d").replace("HH", "%H").replace("mm", "%M").replace("ss", "%S")
    return ts.strftime(py)


def evaluate(value, ctx: Context):
    """Evaluate ADF dynamic content recursively (dicts/lists), ``@expr`` strings and ``@{...}`` interpolation."""
    if isinstance(value, dict):
        if value.get("type") == "Expression" and "value" in value:
            return evaluate(value["value"], ctx)
        return {k: evaluate(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [evaluate(v, ctx) for v in value]
    if isinstance(value, str):
        if value.startswith("@@"):
            return value[1:]
        if value.startswith("@") and not value.startswith("@{"):
            return _Parser(value[1:], ctx).parse()
        if "@{" in value:
            return re.sub(r"@\{(.*?)\}", lambda m: str(_Parser(m.group(1), ctx).parse()), value)
    return value


# ------------------------------------------------------------------ execution
def _timeout_s(text: str | None) -> float | None:
    """ADF timespan ``d.hh:mm:ss`` or ``hh:mm:ss`` -> seconds."""
    if not text:
        return None
    head, m, s = text.split(":")
    days, h = head.split(".") if "." in head else ("0", head)
    return int(days) * 86400 + int(h) * 3600 + int(m) * 60 + int(s)


class Runner:
    """Executes pipelines; ``handlers[type](activity, typeProperties_evaluated, ctx) -> output dict``."""

    def __init__(self, pipelines: dict[str, dict], handlers: dict[str, Callable] | None = None, sleep=time.sleep):
        self.pipelines, self.handlers, self.sleep = pipelines, dict(handlers or {}), sleep
        self.log: list[dict] = []
        self._lock = threading.Lock()

    def _record(self, **entry):
        with self._lock:
            self.log.append(entry)

    def run(self, name: str, parameters: dict | None = None, now: datetime | None = None) -> dict:
        spec = self.pipelines[name]["properties"]
        params = {k: v.get("defaultValue") for k, v in spec.get("parameters", {}).items()}
        params.update(parameters or {})
        missing = [k for k, v in params.items() if v is None]
        if missing:
            raise AdfError(f"{name}: missing pipeline parameters {missing}")
        variables = {k: v.get("defaultValue") for k, v in spec.get("variables", {}).items()}
        ctx = Context(params, variables, now=now or datetime(2025, 6, 30, 5, 0, tzinfo=timezone.utc))
        statuses = self._run_activities(name, spec["activities"], ctx)
        return {"pipeline": name, "status": self._pipeline_status(spec["activities"], statuses),
                "activities": statuses, "variables": ctx.variables, "outputs": ctx.outputs}

    def _run_activities(self, pipeline: str, activities: list[dict], ctx: Context) -> dict:
        statuses: dict[str, str] = {}
        pending = list(activities)
        while pending:
            progressed = False
            for act in list(pending):
                deps = act.get("dependsOn", [])
                if any(d["activity"] not in statuses for d in deps):
                    continue
                pending.remove(act)
                progressed = True
                ok = all(statuses[d["activity"]] in d["dependencyConditions"]
                         or ("Completed" in d["dependencyConditions"] and statuses[d["activity"]] in ("Succeeded", "Failed"))
                         for d in deps)
                if not ok:
                    statuses[act["name"]] = "Skipped"
                    self._record(pipeline=pipeline, activity=act["name"], type=act["type"], status="Skipped")
                    continue
                statuses[act["name"]] = self._run_one(pipeline, act, ctx)
            if not progressed:
                raise AdfError(f"{pipeline}: dependency cycle or unknown activity in {[a['name'] for a in pending]}")
        return statuses

    @staticmethod
    def _pipeline_status(activities: list[dict], statuses: dict) -> str:
        failed = [n for n, s in statuses.items() if s == "Failed"]
        for name in failed:
            handled = any(statuses.get(a["name"]) in ("Succeeded", "Failed")
                          and any(d["activity"] == name and set(d["dependencyConditions"]) & {"Failed", "Completed"} for d in a.get("dependsOn", []))
                          for a in activities)
            if not handled:
                return "Failed"
        return "Succeeded"

    def _run_one(self, pipeline: str, act: dict, ctx: Context) -> str:
        policy = act.get("policy", {})
        retries, interval = int(policy.get("retry", 0)), float(policy.get("retryIntervalInSeconds", 30))
        timeout = _timeout_s(policy.get("timeout"))
        for attempt in range(retries + 1):
            started = time.perf_counter()
            try:
                output = self._execute(pipeline, act, ctx)
                elapsed = time.perf_counter() - started
                if timeout is not None and elapsed > timeout:
                    raise AdfError(f"timeout after {elapsed:.1f}s > {timeout}s")
                ctx.outputs[act["name"]] = output
                self._record(pipeline=pipeline, activity=act["name"], type=act["type"], status="Succeeded",
                             attempt=attempt + 1, seconds=round(elapsed, 3))
                return "Succeeded"
            except Exception as error:
                self._record(pipeline=pipeline, activity=act["name"], type=act["type"], status="Failed",
                             attempt=attempt + 1, error=f"{type(error).__name__}: {str(error)[:200]}")
                if attempt < retries:
                    self.sleep(interval)
        ctx.outputs[act["name"]] = {"error": self.log[-1]["error"]}
        return "Failed"

    def _execute(self, pipeline: str, act: dict, ctx: Context) -> dict:
        kind, tp = act["type"], act.get("typeProperties", {})
        if kind == "IfCondition":
            branch = "ifTrueActivities" if evaluate(tp["expression"], ctx) else "ifFalseActivities"
            sub = self._run_activities(f"{pipeline}/{act['name']}", tp.get(branch, []), ctx)
            if self._pipeline_status(tp.get(branch, []), sub) == "Failed":
                raise AdfError(f"branch {branch} failed: {sub}")
            return {"branch": branch, "activities": sub}
        if kind == "ForEach":
            items = evaluate(tp["items"], ctx)
            workers = 1 if tp.get("isSequential") else int(tp.get("batchCount", 20))

            def one(item):
                local = Context(ctx.parameters, ctx.variables, ctx.outputs.copy(), item, ctx.now)
                sub = self._run_activities(f"{pipeline}/{act['name']}[{item}]", tp["activities"], local)
                return self._pipeline_status(tp["activities"], sub)

            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(one, items))
            if "Failed" in results:
                raise AdfError(f"{results.count('Failed')} of {len(items)} iterations failed")
            return {"iterations": len(items), "batchCount": workers}
        if kind == "Until":
            limit = _timeout_s(tp.get("timeout")) or 3600
            started, loops = time.perf_counter(), 0
            while True:
                sub = self._run_activities(f"{pipeline}/{act['name']}#{loops}", tp["activities"], ctx)
                loops += 1
                if self._pipeline_status(tp["activities"], sub) == "Failed":
                    raise AdfError("Until body failed")
                if evaluate(tp["expression"], ctx):
                    return {"iterations": loops}
                if time.perf_counter() - started > limit:
                    raise AdfError(f"Until timeout after {loops} iterations")
        if kind == "ExecutePipeline":
            child = evaluate(tp.get("parameters", {}), ctx)
            out = self.run(tp["pipeline"]["referenceName"], child, ctx.now)
            if out["status"] != "Succeeded" and tp.get("waitOnCompletion", True):
                raise AdfError(f"child pipeline {tp['pipeline']['referenceName']} {out['status']}")
            return {"pipelineRunStatus": out["status"], "pipelineReturnValue": out["variables"]}
        if kind == "SetVariable":
            ctx.variables[tp["variableName"]] = evaluate(tp["value"], ctx)
            return {"value": ctx.variables[tp["variableName"]]}
        if kind == "AppendVariable":
            with self._lock:
                ctx.variables.setdefault(tp["variableName"], []).append(evaluate(tp["value"], ctx))
            return {}
        if kind == "Wait":
            self.sleep(float(evaluate(tp.get("waitTimeInSeconds", 0), ctx)))
            return {}
        if kind == "Fail":
            raise AdfError(f"Fail activity: {evaluate(tp.get('message', ''), ctx)} ({evaluate(tp.get('errorCode', ''), ctx)})")
        handler = self.handlers.get(kind)
        if handler is None:
            raise AdfError(f"no local handler for activity type {kind}")
        return handler(act, evaluate(tp, ctx), ctx) or {}


# ------------------------------------------------------------------ triggers
def schedule_fire_times(trigger: dict, start_utc: datetime, count: int) -> list[dict]:
    """Next ``count`` fire times of a ScheduleTrigger (Day/Week recurrence with hours/minutes)."""
    rec = trigger["properties"]["typeProperties"]["recurrence"]
    tz = ZoneInfo(WINDOWS_TZ.get(rec.get("timeZone", "UTC"), rec.get("timeZone", "UTC")))
    hours = rec.get("schedule", {}).get("hours", [0])
    minutes = rec.get("schedule", {}).get("minutes", [0])
    weekdays = rec.get("schedule", {}).get("weekDays")
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    local = start_utc.astimezone(tz)
    day = local.date()
    out = []
    while len(out) < count:
        if rec["frequency"] == "Day" or (weekdays and names[day.weekday()] in weekdays):
            for h in sorted(hours):
                for m in sorted(minutes):
                    fire = datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
                    if fire.astimezone(timezone.utc) >= start_utc and len(out) < count:
                        out.append({"local": fire.isoformat(), "utc": fire.astimezone(timezone.utc).isoformat()})
        day += timedelta(days=1)
    return out
