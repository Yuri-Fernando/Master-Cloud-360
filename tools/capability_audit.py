"""Capability and security audit of Cloud 360: what is real, emulated or synthetic, and whether it is proven.

  py -3.10 -B -m tools.capability_audit [--markdown docs/audit/CAPABILITY_AUDIT.md]

Per module it joins the integration audit (code, tests, API, MCP, evidence, catalog), the classification shown
on the dashboard, the nature of its data, the integrity of every indexed evidence artifact (SHA-256 against the
file kept under _private) and the result of the latest local re-execution (tools/reproof_all.py).
The security part scans tracked files and the git history for secret values, checks .gitignore coverage and
tracked sensitive file names, container hardening, image pins and the last external verification of the VPS.
It never prints a secret: findings carry file, line and kind only. Read-only; nothing is started or called.
Evidence: _private/cloud360/evidence/capability_audit/<run_id>.json. Exit 1 when a secret is found in tracked
files or history, or an indexed artifact does not match its hash.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud360 import catalog, clouds, platform, showcase  # noqa: E402
from tools import integration_audit  # noqa: E402

EVIDENCE = ROOT / "_private/cloud360/evidence/capability_audit"
REPROOF = ROOT / "_private/cloud360/evidence/reproof"
SECRET = showcase.LEAKS["secret_value"]
EMAIL = showcase.LEAKS["email"]
ALLOWED_EMAIL = re.compile(r"noreply@anthropic\.com|@example\.(?:com|org)|@users\.noreply\.github\.com|"
                           r"user@|test@|nobody@|a@b\.|@tenant-|@cloud360\.local|^git@github\.com$|\.invalid$", re.I)
REGEX_LINE = re.compile(r"\[[0-9A-Za-z_-]+\]\{\d+,?\d*\}|\[A-Z ]\*")  # a pattern definition, not a value
# Files that must never be tracked, and paths that must stay ignored.
SENSITIVE_NAME = re.compile(r"(?:^|/)(?:\.env(?:\.[^/]*)?|[^/]*\.pem|[^/]*\.key|id_rsa[^/]*|[^/]*credentials[^/]*"
                            r"\.json|oracle\.json|cloud_accounts\.json)$", re.I)
NOT_SENSITIVE = re.compile(r"\.env\.example$|\.example\.json$")
MUST_IGNORE = ("_private/cloud360/x.json", "_private/cloud360/cloud_accounts.json", "_private/cloud360/oracle.json",
               ".env", "deploy/oracle/.env", "secrets/x.pem", "handoff/inbox/x.json", "00_INBOX_REFERENCIAS/x.json")
TEXT_SUFFIXES = {".py", ".md", ".json", ".yml", ".yaml", ".toml", ".txt", ".sh", ".ps1", ".js", ".css", ".html",
                 ".cfg", ".ini", ".sql", ".tf", ".hcl", ".csv", ".env", ".example", ".conf", ".gitignore",
                 ".gitattributes", ".dockerignore", ""}
HARDENING = ("read_only: true", "cap_drop", "no-new-privileges", "user:", "mem_limit", "127.0.0.1:")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=300)
    return result.stdout.decode("utf-8", "replace")


def tracked():
    return [line for line in git("ls-files", "-z").split("\0") if line]


# ---------------------------------------------------------------- evidence and re-execution

def artifact_state(row):
    artifact, digest = row.get("artifact"), row.get("sha256")
    if not artifact or not digest:
        return "NO_ARTIFACT"
    relative = Path(artifact)
    if relative.is_absolute() or ".." in relative.parts:
        return "UNSAFE_PATH"
    path = ROOT / relative
    if not path.is_file():
        return "ABSENT"  # _private is not in git: on another machine this is expected
    return "OK" if sha256(path.read_bytes()).hexdigest() == digest else "MISMATCH"


def evidence_integrity(index, keys):
    out = {}
    for key in keys:
        entry = index.get(key)
        if not isinstance(entry, dict):
            out[key] = {"state": "MISSING_KEY"}
            continue
        states = Counter(artifact_state(row) for row in catalog._runs(entry))
        out[key] = {"state": entry.get("status", "UNKNOWN"), "artifacts": dict(states)}
    return out


def latest_reproof():
    """Latest result per proof across every reproof record."""
    best = {}
    for path in sorted(REPROOF.glob("cloud360-reproof-*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in record.get("results", []):
            if row["proof"] not in best or row["started_utc"] > best[row["proof"]]["started_utc"]:
                best[row["proof"]] = {**row, "record": record["run_id"]}
    return best


def reproof_by_module(registry, results):
    by_code = {}
    for row in results.values():
        path = row["module"].split()[0].replace(".", "/") + ".py"
        by_code.setdefault(path, []).append(row)
    out = {}
    for module in registry["modules"]:
        rows = [row for path in module["code"] for row in by_code.get(path, [])]
        if rows:
            out[module["id"]] = [{k: row[k] for k in ("proof", "status", "started_utc", "seconds")} for row in rows]
    return out


# ---------------------------------------------------------------- security

def scan_tracked(files):
    secrets, emails, scanned = [], [], 0
    for name in files:
        path = ROOT / name
        if path.suffix.lower() not in TEXT_SUFFIXES or not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        scanned += 1
        for number, line in enumerate(text.splitlines(), 1):
            if SECRET.search(line) and not REGEX_LINE.search(line):
                secrets.append({"file": name, "line": number, "kind": "secret_value"})
            for match in EMAIL.finditer(line):
                if not ALLOWED_EMAIL.search(match.group(0)):
                    emails.append({"file": name, "line": number, "domain": match.group(0).split("@")[-1]})
    return scanned, secrets, emails


SECRET_SCAN_LIMITS = (
    "Detecção por formato conhecido (regex): chaves AWS AKIA/ASIA, chave privada PEM, tokens GitHub, chave Google "
    "AIza, sk-, Supabase sbp_, segredo OAuth do Google (prefixo GOCSPX), segredo de webhook do Stripe (prefixo whsec), Slack xox* e JWT. Senha "
    "arbitrária, connection string sem prefixo e segredo de alta entropia sem formato não são detectados.",
    "Arquivos atuais: só extensões de texto conhecidas, até 2 MB e em UTF-8; binários, imagens, PDFs e arquivos em "
    "outra codificação ficam fora. Linhas que definem a própria regex são puladas.",
    "Histórico: commits alcançáveis por qualquer ref (`git log --all -G`). Stash, reflog, objetos órfãos e forks "
    "remotos ficam fora. Excluídos: cloud360/showcase.py e tools/capability_audit.py, que definem os "
    "próprios padrões (desde 08/12/2026 o histórico também cobre Slack, JWT e cloud360/tests/).",
    "Submódulos: só o ponteiro é varrido, não o conteúdo do repositório apontado.",
    "Não rastreados e ignorados (_private/, .env, inbox) não são varridos de propósito; a cobertura do .gitignore é "
    "conferida à parte.",
    "Zero achados não prova ausência de segredo; prova só que nenhum destes formatos aparece no escopo acima.",
)


def scan_history():
    """Commits (all refs) whose diff adds or removes a line matching a secret pattern; the pattern file is skipped."""
    pattern = (r"(AKIA|ASIA)[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[0-9A-Za-z]{30,}|"
               r"AIza[0-9A-Za-z_-]{35}|sk-[A-Za-z0-9_-]{20,}|sbp_[0-9a-f]{20,}|GOCSPX-[0-9A-Za-z_-]{10,}|"
               r"whsec_[0-9A-Za-z]{10,}|xox[abprs]-[0-9A-Za-z-]{10,}|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.")
    commits = [c for c in git("log", "--all", "--format=%h", "-G", pattern, "--", ".",
                              ":(exclude)cloud360/showcase.py",
                              ":(exclude)tools/capability_audit.py").split() if c]
    total = len(git("rev-list", "--all").split())
    return {"commits_scanned": total, "commits_with_secret_pattern": commits}


def ignore_coverage(files):
    checked = git("check-ignore", "--no-index", *MUST_IGNORE).split()
    sensitive = [f for f in files if SENSITIVE_NAME.search(f) and not NOT_SENSITIVE.search(f)]
    return {"must_ignore": {p: p in checked for p in MUST_IGNORE}, "sensitive_files_tracked": sensitive}


def containers(files):
    rows = {}
    for name in files:
        lower = name.lower()
        if not (lower.endswith(("compose.yml", "compose.yaml")) or "/compose/" in lower or "dockerfile" in lower):
            continue
        text = (ROOT / name).read_text(encoding="utf-8", errors="replace")
        if "dockerfile" in lower:
            froms = [line.split()[1] for line in text.splitlines() if line.strip().upper().startswith("FROM ")]
            rows[name] = {"kind": "dockerfile", "from": len(froms),
                          "pinned_by_digest": sum("@sha256:" in f for f in froms),
                          "non_root_user": bool(re.search(r"^USER\s+(?!root\b|0\b)\S+", text, re.M))}
        else:
            ports = re.findall(r'^\s*-\s*"?([0-9.:]+:[0-9]+)"?\s*$', text, re.M)
            images = re.findall(r"^\s*image:\s*(\S+)", text, re.M)
            rows[name] = {"kind": "compose", "images": len(images),
                          "images_pinned": sum(("@sha256:" in i) or (":" in i.split("/")[-1] and
                                                                      not i.endswith(":latest")) for i in images),
                          "ports": len(ports), "ports_on_loopback": sum(p.startswith("127.0.0.1:") for p in ports),
                          "hardening_terms": {term: text.count(term) for term in HARDENING}}
    return rows


def vps_verification(index):
    entry = index.get("oracle_showcase_2026_12_08", {})
    runs = [r for r in catalog._runs(entry) if str(r.get("run_id", "")).startswith("cloud360-oracle-verify-")]
    if not runs:
        return {"state": "NO_EVIDENCE"}
    ref = max(runs, key=lambda r: r.get("finished_utc", ""))
    if artifact_state(ref) != "OK":
        return {"state": artifact_state(ref), "run_id": ref["run_id"]}
    run = json.loads((ROOT / ref["artifact"]).read_text(encoding="utf-8"))
    return {"state": run["status"], "run_id": run["run_id"], "finished_utc": run.get("finished_utc"),
            "checks": {c["name"]: c["status"] for c in run["checks"]}}


# ---------------------------------------------------------------- audit

def catalog_summary(index):
    meta, payload = None, None
    try:
        from cloud360 import dashboard
        meta, payload = dashboard.catalog_view(index)
    except (OSError, ValueError, KeyError):
        pass
    services = payload["services"] if payload else []
    levels = Counter(s.get("proof_level", "NOT_VERIFIED") for s in services)
    by_provider = {}
    for s in services:
        by_provider.setdefault(s["provider"], Counter())[s.get("proof_level", "NOT_VERIFIED")] += 1
    return {"state": (meta or {}).get("state"), "services": len(services),
            "proof_levels": {k: levels.get(k, 0) for k in catalog.PROOF_LEVELS},
            "by_provider": {p: dict(c) for p, c in sorted(by_provider.items())}}


def audit():
    registry = platform.load_registry()
    index = platform.read_json(platform.INDEX)
    integration = integration_audit.audit()
    checks_by_id = {row["id"]: row["checks"] for row in integration["modules"]}
    results = latest_reproof()
    reproof = reproof_by_module(registry, results)
    modules = []
    for module in registry["modules"]:
        integrity = evidence_integrity(index, module["evidence"])
        modules.append({"id": module["id"], "layer": module["layer"], "status": module["status"],
                        "classification": platform.module_class(module), "data": module.get("data"),
                        "environments": module.get("environments", ["LOCAL"]),
                        "integration": checks_by_id.get(module["id"], {}), "evidence": integrity,
                        "reproof": reproof.get(module["id"], [])})
    files = tracked()
    scanned, secrets, emails = scan_tracked(files)
    history = scan_history()
    mismatches = [(m["id"], key) for m in modules for key, row in m["evidence"].items()
                  if row.get("artifacts", {}).get("MISMATCH")]
    security = {"scan_limits": list(SECRET_SCAN_LIMITS), "tracked_files": len(files), "text_files_scanned": scanned, "secrets_in_tracked_files": secrets,
                "emails_in_tracked_files": emails, "history": history, "gitignore": ignore_coverage(files),
                "containers": containers(files), "vps": vps_verification(index)}
    reproof_rows = sorted(results.values(), key=lambda r: r["proof"])
    summary = {
        "modules": len(modules),
        "classification": dict(Counter(m["classification"] for m in modules)),
        "data": dict(Counter(m["data"] for m in modules)),
        "integration": integration["summary"],
        "evidence_artifacts": dict(sum((Counter(row.get("artifacts", {})) for m in modules
                                        for row in m["evidence"].values()), Counter())),
        "evidence_mismatches": mismatches,
        "reproof": {"proofs": len(reproof_rows), "pass": sum(r["status"] == "PASS" for r in reproof_rows),
                    "fail": [r["proof"] for r in reproof_rows if r["status"] != "PASS"]},
        "secrets_found": len(secrets) + len(history["commits_with_secret_pattern"]),
        "sensitive_files_tracked": len(security["gitignore"]["sensitive_files_tracked"]),
        "gitignore_gaps": [p for p, ok in security["gitignore"]["must_ignore"].items() if not ok],
    }
    summary["verdict"] = "FAIL" if summary["secrets_found"] or mismatches or summary["sensitive_files_tracked"] \
        else ("PASS_WITH_FINDINGS" if summary["reproof"]["fail"] or summary["gitignore_gaps"] or emails else "PASS")
    return {"summary": summary, "modules": modules, "reproof": reproof_rows, "catalog": catalog_summary(index),
            "security": security, "findings": findings(index, integration, catalog_summary(index))}


def findings(index, integration, cat=None):
    """Known limits and findings, read from the index so the report never drifts from the evidence."""
    out = []
    rag = index.get("pr24", {}).get("regression_2026_12_08")
    if rag:
        out.append(("RAG", f"`{rag['run_id']}` {rag['status']} em `{rag['failed_check']}`. {rag['cause']} "
                           f"{rag['governed_path']} {rag['decision']}"))
    sweep = index.get("floci_sweep_2026_12_08", {})
    for service, reason in sweep.get("unsupported", {}).items():
        out.append(("Floci", f"`{service}` sem suporte no emulador: {reason}"))
    vps = index.get("oracle_showcase_2026_12_08", {}).get("vps_audit", {})
    if vps.get("finding"):
        out.append(("VPS Oracle", vps["finding"]))
    cat = cat or {}
    proven = cat.get("services", 0) - cat.get("proof_levels", {}).get("NOT_VERIFIED", 0)
    out.append(("Catálogo", f"Estado {cat.get('state')}: {proven} de {cat.get('services', 0)} serviços com prova "
                            "(execução PASS no índice e SHA-256 conferido); o resto fica NOT_VERIFIED."))
    for kind, label in (("GAP", "Lacunas abertas"), ("JUSTIFIED", "Lacunas justificadas por desenho")):
        gaps = Counter(k for row in integration["modules"] for k, v in row["checks"].items() if v == kind)
        if gaps:
            out.append(("Integração", f"{label}: " + ", ".join(f"{k} {v}" for k, v in sorted(gaps.items()))
                        + " (motivo de cada uma em docs/audit/INTEGRATION_AUDIT.md)."))
    for key in ("aiops_vps_2026_12_08", "oracle_showcase_2026_12_08", "floci_sweep_2026_12_08"):
        for row in index.get(key, {}).get("failed_then_fixed", []):
            out.append(("Falhou e foi corrigido", f"`{row['run_id']}`: {row['reason']}"))
    return out


# ---------------------------------------------------------------- report

CLASS_LABEL = {key: value[0] for key, value in clouds.CLASSES.items()}


def markdown(result, run_id, commit, dirty=False):
    s, sec, cat = result["summary"], result["security"], result["catalog"]
    out = ["# Auditoria de capacidades e segurança · Cloud 360", "",
           f"Gerado por [`tools/capability_audit.py`](../../tools/capability_audit.py) · execução `{run_id}` · "
           f"commit `{commit[:7]}`{' com mudanças não commitadas' if dirty else ''} · veredito **{s['verdict']}**.", "",
           "Este relatório diz, para cada módulo, se ele é real, emulado ou sintético, e se a prova dele foi "
           "reexecutada. Ele não inventa nada: cada linha sai do registro de módulos, do índice de evidências, "
           "dos arquivos de evidência conferidos pelo SHA-256 e da última reexecução local.", "",
           "## Resumo", "", "| Item | Valor |", "|---|---|",
           f"| Módulos | {s['modules']} |",
           "| Classificação | " + " · ".join(f"{CLASS_LABEL.get(k, k)} {v}" for k, v in
                                           sorted(s["classification"].items(), key=lambda x: -x[1])) + " |",
           "| Natureza dos dados | " + " · ".join(f"{k} {v}" for k, v in sorted(s["data"].items())) + " |",
           f"| Integração | {s['integration']['broken']} quebradas, {s['integration']['gaps']} lacunas abertas, "
           f"{s['integration'].get('justified_gaps', 0)} justificadas, "
           f"{s['integration']['orphans']} órfãos |",
           "| Artefatos de evidência | " + " · ".join(f"{k} {v}" for k, v in sorted(s["evidence_artifacts"].items()))
           + " |",
           f"| Reexecução local | {s['reproof']['pass']}/{s['reproof']['proofs']} PASS"
           + (f"; FAIL: {', '.join(s['reproof']['fail'])}" if s["reproof"]["fail"] else "") + " |",
           f"| Segredos em arquivos rastreados e no histórico | {s['secrets_found']} |",
           f"| Arquivos sensíveis rastreados | {s['sensitive_files_tracked']} |", ""]
    out += ["## Achados e limites conhecidos", ""]
    out += [f"- **{area}.** {text}" for area, text in result["findings"]]
    out += ["", "Os dados de clientes, eventos de AIOps, caos e carga são sintéticos. As nuvens AWS, Google Cloud e "
            "Azure subiram de verdade em 08/12/2026 e foram destruídas com verificação de zero; só a VPS Oracle fica "
            "no ar. Nada aqui é métrica de produção.", ""]
    out += ["## Módulos", "",
            "| Módulo | Classificação | Dados | Ambientes | Estado | Evidência (artefatos) | Reexecução |",
            "|---|---|---|---|---|---|---|"]
    for m in result["modules"]:
        evidence = "; ".join(f"{k}: " + (", ".join(f"{a} {n}" for a, n in sorted(v.get("artifacts", {}).items()))
                                         or v["state"]) for k, v in m["evidence"].items()) or "—"
        rerun = ", ".join(f"{r['proof']} {r['status']}" for r in m["reproof"]) or "—"
        envs = ", ".join(platform.ENVIRONMENT_LABELS.get(e, e) for e in m["environments"])
        out.append(f"| `{m['id']}` | {CLASS_LABEL.get(m['classification'], m['classification'])} | {m['data']} | "
                   f"{envs} | {m['status']} | {evidence} | {rerun} |")
    out += ["", "`ABSENT` quer dizer que o arquivo de evidência fica em `_private/` (fora do git) e não está nesta "
            "máquina. `OK` quer dizer que o arquivo existe e o SHA-256 confere com o índice.", ""]
    out += ["## Reexecução local de todas as provas", "", "| Prova | Resultado | Duração (s) | Início (UTC) |",
            "|---|---|---|---|"]
    out += [f"| `{r['proof']}` | {r['status']} | {r['seconds']} | {r['started_utc']} |" for r in result["reproof"]]
    out += ["", "## Catálogo de serviços: nível de prova", "",
            f"Fonte: {cat['state']} · {cat['services']} serviços.", "", "| Nível | Serviços |", "|---|---|"]
    out += [f"| {catalog.PROOF_LEVELS[k]} | {v} |" for k, v in cat["proof_levels"].items()]
    out += ["", "| Provedor | " + " | ".join(catalog.PROOF_LEVELS[k] for k in catalog.PROOF_LEVELS) + " |",
            "|---|" + "---|" * len(catalog.PROOF_LEVELS)]
    for provider, counts in cat["by_provider"].items():
        out.append(f"| {provider} | " + " | ".join(str(counts.get(k, 0)) for k in catalog.PROOF_LEVELS) + " |")
    out += ["", "## Segurança", "", "| Verificação | Resultado |", "|---|---|",
            f"| Arquivos rastreados / de texto varridos | {sec['tracked_files']} / {sec['text_files_scanned']} |",
            f"| Valores de segredo em arquivos rastreados | {len(sec['secrets_in_tracked_files'])} |",
            f"| Commits com padrão de segredo (todas as refs, {sec['history']['commits_scanned']} commits) | "
            f"{len(sec['history']['commits_with_secret_pattern'])} |",
            f"| E-mails fora da lista permitida | {len(sec['emails_in_tracked_files'])} |",
            f"| Arquivos sensíveis rastreados (.env, .pem, .key, credenciais) | "
            f"{len(sec['gitignore']['sensitive_files_tracked'])} |",
            "| Caminhos que precisam ficar ignorados | " + ", ".join(
                f"`{p}` {'ok' if ok else 'FALTA'}" for p, ok in sec["gitignore"]["must_ignore"].items()) + " |", ""]
    if sec["secrets_in_tracked_files"] or sec["emails_in_tracked_files"]:
        out += ["Achados (arquivo e linha, nunca o valor):", ""]
        out += [f"- `{f['file']}:{f['line']}` {f.get('kind', 'e-mail @' + f.get('domain', ''))}"
                for f in sec["secrets_in_tracked_files"] + sec["emails_in_tracked_files"]]
        out.append("")
    out += ["Abrangência e limites da varredura de segredos:", ""] + [f"- {x}" for x in SECRET_SCAN_LIMITS] + [""]
    out += ["Revisão de SBOM, licenças e endurecimento por serviço: [SUPPLY_CHAIN](SUPPLY_CHAIN.md).", ""]
    out += ["### Contêineres e imagens", "", "| Arquivo | Imagens / FROM | Fixadas | Portas em loopback | Endurecimento |",
            "|---|---|---|---|---|"]
    for name, row in sorted(sec["containers"].items()):
        if row["kind"] == "dockerfile":
            out.append(f"| `{name}` | {row['from']} FROM | {row['pinned_by_digest']} por digest | — | "
                       f"usuário não root: {'sim' if row['non_root_user'] else 'não'} |")
        else:
            terms = ", ".join(f"{k.rstrip(':')} {v}" for k, v in row["hardening_terms"].items() if v)
            out.append(f"| `{name}` | {row['images']} | {row['images_pinned']} | {row['ports_on_loopback']}/"
                       f"{row['ports']} | {terms or '—'} |")
    vps = sec["vps"]
    out += ["", "### VPS Oracle (última verificação externa)", ""]
    if vps.get("checks"):
        out += [f"Execução `{vps['run_id']}` · {vps['state']} · {vps['finished_utc']}.", "",
                "| Verificação | Resultado |", "|---|---|"]
        out += [f"| `{k}` | {v} |" for k, v in vps["checks"].items()]
    else:
        out.append(f"Sem verificação legível nesta máquina ({vps['state']}).")
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown", help="write the report (Portuguese) to this path")
    args = parser.parse_args(argv)
    run_id = f"cloud360-capability-audit-{uuid4().hex[:12]}"
    commit = git("rev-parse", "HEAD").strip()
    dirty = bool(git("status", "--porcelain", "--", "cloud360", "tools", "deploy").strip())
    result = audit()
    record = {"run_id": run_id, "finished_utc": utc(), "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
              "status": result["summary"]["verdict"], **result}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    data = json.dumps(record, indent=1, ensure_ascii=False, sort_keys=True, default=str).encode()
    path = EVIDENCE / f"{run_id}.json"
    path.write_bytes(data)
    if args.markdown:
        target = ROOT / args.markdown
        text = markdown(result, run_id, commit, dirty)
        leaked = [kind for kind in showcase.leaks(text) if kind != "account_id"]
        if leaked:
            raise SystemExit(f"report refused: sensitive content of kind {leaked}")
        target.write_text(text, encoding="utf-8")
    print(json.dumps({"run_id": run_id, "artifact": path.relative_to(ROOT).as_posix(),
                      "sha256": sha256(data).hexdigest(), **result["summary"]}, indent=1, ensure_ascii=False))
    return 1 if result["summary"]["verdict"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
