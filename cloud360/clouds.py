"""Live clouds: what the deploy proofs left running, per account, for the dashboard and the MCP tools.

Read-only. This module never calls a cloud, never shells out and never reads credential files. It reads:
  - the accounts file (non-secret labels): _private/cloud360/cloud_accounts.json if present,
    otherwise the committed cloud360/cloud_accounts.example.json;
  - the live status files that `--action up` of a deploy proof writes and `--action down` removes:
    _private/cloud360/live/<provider>-<target>.json;
  - the newest deploy proof evidence: _private/cloud360/evidence/deploy_<provider>/*.json.
Field names that look like secrets are dropped, and AWS account ids and GUIDs are masked.
"""

from datetime import date, datetime, timezone
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "cloud360/cloud_accounts.example.json"
PRIVATE = ROOT / "_private/cloud360/cloud_accounts.json"
LIVE = ROOT / "_private/cloud360/live"
EVIDENCE = ROOT / "_private/cloud360/evidence"
PROVIDER_LABELS = {"aws": "AWS", "gcp": "Google Cloud", "azure": "Azure", "oci": "Oracle Cloud"}
MODES = ("real", "emulator")
TARGETS = ("floci", "local", "aws", "gcp", "azure", "oci")
ACCOUNT_FIELDS = ("id", "provider", "label", "mode", "target", "region", "profile", "project",
                  "subscription_alias", "service", "notes")
LIVE_REQUIRED = {"provider": str, "target": str, "service": str, "region": str, "status": str,
                 "since_utc": str, "expires_at": str, "run_id": str, "resources": list, "teardown": str}
LIVE_OPTIONAL = ("endpoint", "function", "live_version", "api_id", "latency_ms", "console")
SECRET_NAME = re.compile(r"key|token|secret|passw|credential|signature", re.I)
ACCOUNT_ID = re.compile(r"(?<![0-9])[0-9]{12}(?![0-9])")
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
LIMIT = 256 * 1024
PERMANENT = "9999-12-31"  # expires_at of a stack meant to stay up (the Oracle showcase), shown as "permanente"
CLASSES = {
    "ACTIVE_REAL": ("Infraestrutura real ativa",
                    "Recurso real no ar agora, verificado pelo próprio arquivo de status ou healthcheck."),
    "OFF_AFTER_VALIDATION": ("Nuvem real desligada após validação",
                             "Subiu numa conta real, passou na prova e foi destruída com verificação de zero."),
    "HISTORICAL_EVIDENCE": ("Evidência histórica de execução real",
                            "Registro de uma execução real que já terminou; não é recurso ativo."),
    "EMULATED": ("Emulado", "API compatível rodando em emulador ou contêiner local, nunca na nuvem real."),
    "SIMULATED": ("Simulado", "Dados ou eventos sintéticos gerados pelo laboratório, sem cliente nem tráfego real, "
                              "como a atividade de clientes da camada Gold e os eventos de AIOps, caos e carga. "
                              "Nenhum slot de nuvem é simulado."),
    "ON_DEMAND": ("Sob demanda", "Desligado agora; sobe com um comando do dono e é derrubado ao fim da prova."),
}
MODULE_CLASSES = {"AWS_REAL_HISTORICAL": "HISTORICAL_EVIDENCE", "E2E_VALIDATED": "OFF_AFTER_VALIDATION",
                  "EMULATOR_API": "EMULATED", "MOCKED": "SIMULATED", "STUBBED": "SIMULATED"}


def mask(value):
    """Mask AWS account ids and GUIDs in any string, recursively; keep the last 4 characters."""
    if isinstance(value, str):
        value = ACCOUNT_ID.sub(lambda m: "********" + m.group()[-4:], value)
        return GUID.sub(lambda m: "********-****-****-****-********" + m.group()[-4:], value)
    if isinstance(value, list):
        return [mask(item) for item in value]
    if isinstance(value, dict):
        return {key: mask(item) for key, item in value.items() if not SECRET_NAME.search(str(key))}
    return value


def _read(path):
    data = Path(path).read_bytes()
    if len(data) > LIMIT:
        raise ValueError("file exceeds the size limit")
    return json.loads(data.decode("utf-8-sig"))


def load_accounts(path=None):
    """Validated, non-secret account list. Raises ValueError on a malformed file."""
    path = Path(path) if path else (PRIVATE if PRIVATE.exists() else EXAMPLE)
    rows, seen = _read(path).get("accounts"), set()
    if not isinstance(rows, list) or not rows:
        raise ValueError("accounts must be a non-empty list")
    accounts = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("each account must be an object")
        bad = [key for key in row if SECRET_NAME.search(key)]
        if bad:
            raise ValueError(f"secret-like field names are not allowed in the accounts file: {bad}")
        key = row.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9-]{2,40}", key) or key in seen:
            raise ValueError(f"invalid or duplicate account id: {key!r}")
        seen.add(key)
        if row.get("provider") not in PROVIDER_LABELS or row.get("mode") not in MODES or row.get("target") not in TARGETS:
            raise ValueError(f"{key}: provider, mode or target is invalid")
        accounts.append(mask({field: row[field] for field in ACCOUNT_FIELDS if isinstance(row.get(field), str)}))
    return {"source": path.relative_to(ROOT).as_posix(), "accounts": accounts}


def validate_live(data, provider, target):
    """Return the problems of a live status file; an empty list means it follows the contract."""
    if not isinstance(data, dict):
        return ["not an object"]
    problems = [f"{key} missing or not {kind.__name__}" for key, kind in LIVE_REQUIRED.items()
                if not isinstance(data.get(key), kind)]
    if problems:
        return problems
    if (data["provider"], data["target"]) != (provider, target):
        problems.append("provider/target do not match the file name")
    if data["status"] != "running":
        problems.append("status must be running")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", data["expires_at"]):
        problems.append("expires_at must be YYYY-MM-DD")
    try:
        datetime.fromisoformat(data["since_utc"])
    except ValueError:
        problems.append("since_utc is not ISO-8601")
    return problems


def _live_stack(path, today, now):
    provider, _, target = path.stem.partition("-")
    base = {"file": path.name, "provider": provider, "target": target}
    if provider not in PROVIDER_LABELS or target not in TARGETS:
        return {**base, "state": "INVALID", "problems": ["unexpected file name"]}
    try:
        data = _read(path)
    except (ValueError, OSError):
        return {**base, "state": "INVALID", "problems": ["unreadable JSON"]}
    problems = validate_live(data, provider, target)
    if problems:
        return {**base, "state": "INVALID", "problems": problems}
    since = datetime.fromisoformat(data["since_utc"])
    since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    expired = data["expires_at"] != PERMANENT and today > date.fromisoformat(data["expires_at"])
    stack = {key: data[key] for key in (*LIVE_REQUIRED, *LIVE_OPTIONAL) if key in data}
    stack["resources"] = len(data["resources"])
    return mask({**base, **stack, "state": "EXPIRED" if expired else "RUNNING",
                 "age_minutes": max(0, int((now - since).total_seconds() // 60)), "expired": expired})


def _evidence_target(run):
    target = run.get("target")
    if isinstance(target, str):
        return target
    parts = str(run.get("run_id", "")).split("-")  # cloud360-deploy-<provider>-<target>-...
    return parts[3] if len(parts) > 3 else None


def latest_proofs(evidence=EVIDENCE):
    """Newest deploy proof per provider and target (status, passed/total, run id)."""
    latest = {}
    for provider in PROVIDER_LABELS:
        folder = Path(evidence) / f"deploy_{provider}"
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
            try:
                run = _read(path)
            except (ValueError, OSError):
                continue
            target, finished = _evidence_target(run), str(run.get("finished_utc", ""))
            slot = f"{provider}-{target}"
            if target in TARGETS and finished > latest.get(slot, {}).get("finished_utc", ""):
                checks = [row for row in run.get("checks", []) if isinstance(row, dict)]
                latest[slot] = mask({"run_id": run.get("run_id"), "status": run.get("status"),
                                     "finished_utc": finished, "action": run.get("action"),
                                     "passed": sum(row.get("status") == "PASS" for row in checks),
                                     "total": len(checks), "spend_brl": run.get("real_cloud_spend_brl")})
    return latest


def classify(account, stack, proof):
    """One of CLASSES for a slot. A switched-off or emulated slot is never ACTIVE_REAL."""
    real = account.get("mode") == "real"
    if stack and stack.get("state") in ("RUNNING", "EXPIRED"):
        return "ACTIVE_REAL" if real else "EMULATED"
    if real and proof and proof.get("status") == "PASS":
        return "OFF_AFTER_VALIDATION"
    return "ON_DEMAND"


def legend():
    return [{"id": key, "label": label, "description": text} for key, (label, text) in CLASSES.items()]


def view(account=None, *, accounts_path=None, live=LIVE, evidence=EVIDENCE, today=None, now=None, proofs=None,
         deployment=None):
    now = now or datetime.now(timezone.utc)
    today = today or now.date()
    registry = load_accounts(accounts_path)
    accounts = registry["accounts"]
    if account is not None and account not in {row["id"] for row in accounts}:
        raise ValueError("unknown account")
    selected = [row for row in accounts if account is None or row["id"] == account]
    stacks = [_live_stack(path, today, now) for path in sorted(Path(live).glob("*.json"))] if Path(live).is_dir() else []
    proofs = latest_proofs(evidence) if proofs is None else proofs
    wanted = {(row["provider"], row["target"]) for row in selected}
    stacks = [row for row in stacks if account is None or (row["provider"], row["target"]) in wanted]
    by_slot = {(row["provider"], row["target"]): row for row in stacks if row["state"] != "INVALID"}
    providers = {}
    for row in selected:
        slot = (row["provider"], row["target"])
        stack = by_slot.get(slot)
        proof = proofs.get(f"{slot[0]}-{slot[1]}")
        cls = classify(row, stack, proof)
        providers.setdefault(row["provider"], {"name": PROVIDER_LABELS[row["provider"]], "accounts": []})["accounts"].append(
            {**row, "live": stack, "state": stack["state"] if stack else "OFF", "latest_proof": proof,
             "classification": cls, "classification_label": CLASSES[cls][0],
             "evidence_class": "HISTORICAL_EVIDENCE" if proof and row["mode"] == "real" else None})
    target_mode = {(row["provider"], row["target"]): row["mode"] for row in accounts}
    running = [row for row in stacks if row["state"] in ("RUNNING", "EXPIRED")]
    summary = {"running_real": sum(target_mode.get((r["provider"], r["target"])) == "real" for r in running),
               "running_emulator": sum(target_mode.get((r["provider"], r["target"])) == "emulator" for r in running),
               "expired": sum(row["state"] == "EXPIRED" for row in stacks),
               "invalid": sum(row["state"] == "INVALID" for row in stacks),
               "by_class": {key: sum((a["evidence_class"] if key == "HISTORICAL_EVIDENCE" else a["classification"]) == key
                                     for v in providers.values() for a in v["accounts"]) for key in CLASSES}}
    return {"state": "LIVE_STACKS" if running else "NO_LIVE_STACKS", "account": account,
            "accounts_source": registry["source"], "accounts": accounts, "providers": providers,
            "invalid": [row for row in stacks if row["state"] == "INVALID"], "summary": summary,
            "legend": legend(), "deployment": deployment or {"mode": "local", "label": "Painel local do dono (loopback)"},
            "generated_utc": now.isoformat(timespec="seconds"),
            "note": "Leitura local dos arquivos de status gravados pelas provas de deploy. "
                    "O painel não chama nuvem nem guarda credenciais."}
