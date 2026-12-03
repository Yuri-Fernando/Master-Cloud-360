"""F3 · market and jobs matrix for Cloud 360.

  py -3.10 -B -m tools.market_matrix build   # writes docs/market/CLOUD360_MARKET_MATRIX.{json,md}
  py -3.10 -B -m tools.market_matrix check   # rebuilds in memory and fails if the committed files differ
  py -3.10 -B -m tools.market_matrix proof   # check + consistency checks, recorded under _private/cloud360/evidence/pr28

Crosses three sources, all deterministic:
  * the capability seed (62 rows, pinned by SHA-256, read from the private inbox by cloud360.catalog);
  * the job sample of the addendum (cloud360/labs/market/job_sample_2026-11-23.json, 10 postings, checked
    against the pinned addendum when the inbox is present) and the term dictionary (terms.json);
  * the platform registry (cloud360/platform_modules.json): which modules prove which capability.

Demand is a count over a selected sample, never a market frequency. The coverage level follows the
addendum: D0 catalogued, D1 documented upstream (Floci), D3 local proof with data or effect. Nothing
here is promoted from documentation to proof.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
MARKET = ROOT / "cloud360/labs/market"
SAMPLE = MARKET / "job_sample_2026-11-23.json"
TERMS = MARKET / "terms.json"
MODULES = ROOT / "cloud360/platform_modules.json"
OUT_JSON = ROOT / "docs/market/CLOUD360_MARKET_MATRIX.json"
OUT_MD = ROOT / "docs/market/CLOUD360_MARKET_MATRIX.md"
PROOF_STATUSES = {"LOCALLY_TESTED", "LOCAL_RUNTIME", "EMULATOR_API"}
FAMILIES = ("Cloud Engineer", "Cloud Architect", "Platform Engineer", "DevOps Engineer", "SRE", "Data Engineer",
            "Analytics Engineer", "Data Scientist", "Machine Learning Engineer", "AI Engineer", "MLOps Engineer",
            "LLMOps Engineer", "AIOps Engineer", "Backend Engineer", "Software Engineer", "FinOps Engineer",
            "Database Reliability Engineer", "Cloud Security Engineer")
# Open-source runtimes the lab really runs (cloud360/labs/compose.yml), per capability.
OSS_IN_LAB = {
    "CLOUD-001": "Floci 2.4.0, floci-az 0.17.0, floci-gcp 0.13.0, floci-oci 0.8.0",
    "CLOUD-013": "floci-oci 0.8.0 (OCI Queue com DLQ)",
    "CLOUD-014": "floci-gcp 0.13.0 (Pub/Sub)",
    "CLOUD-015": "PostgreSQL 16, Flyway 10.10",
    "CLOUD-018": "Prometheus 2.55, Alertmanager 0.27, Loki 3.2, Promtail 3.2, Grafana 11.3",
    "CLOUD-020": "Redpanda 24.2 (API Kafka)",
    "CLOUD-034": "HAProxy 3.0",
    "CLOUD-038": "Jaeger 1.62 (OpenTelemetry)",
    "CLOUD-045": "Grafana 11.3 sobre PostgreSQL 16",
    "C360-001": "k6 1.2, HAProxy 3.0",
    "C360-007": "Prometheus 2.55, Grafana 11.3",
}
WEIGHTS = {"demand": 0.35, "reuse": 0.25, "floci": 0.20, "proof": 0.10, "cost": 0.10}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def patterns(terms):
    return {key: [re.compile(rf"(?<![\w]){term}(?![\w])", re.IGNORECASE) for term in items]
            for key, items in terms.items()}


def demand(sample, compiled):
    """capability -> ids of postings whose requirement text matches any of its terms (one count per posting)."""
    return {key: [job["id"] for job in sample["postings"] if any(p.search(job["requirements"]) for p in pats)]
            for key, pats in compiled.items()}


def proof_modules(modules):
    """capability -> modules that hold a local proof (status, at least one evidence stage and one test)."""
    result = {}
    for module in modules:
        if module["status"] in PROOF_STATUSES and module["evidence"] and module["tests"]:
            for capability in module["capabilities"]:
                result.setdefault(capability, []).append(module)
    return result


def floci_score(text):
    text = text or ""
    if "EXEC" in text or "Docker" in text:
        return 5
    if "API" in text:
        return 3
    return 1


def level(capability_id, floci_text, proven):
    if proven.get(capability_id):
        return "D3"
    if capability_id.startswith("CLOUD-") and floci_score(floci_text) >= 3:
        return "D1"
    return "D0"


def repos(text):
    return sorted({part.strip() for part in re.split(r"[,/]", text or "") if part.strip()})


def score(demand_count, top_demand, repo_count, floci, proven):
    factors = {
        "demand": 5 * demand_count / top_demand if top_demand else 0,
        "reuse": min(5, 2.5 * repo_count),
        "floci": floci,
        "proof": 5 if proven else 0,
        "cost": 5 if proven or floci == 5 else 3 if floci == 3 else 1,
    }
    return round(sum(WEIGHTS[name] * value for name, value in factors.items()) / 5 * 100, 1), factors


def build(capabilities, extensions, modules, sample, terms):
    compiled = patterns(terms["terms"])
    ids = {row["id"] for row in capabilities} | {row["id"] for row in extensions}
    missing = sorted(ids - set(compiled))
    if missing:
        raise ValueError(f"capabilities without a term entry: {missing}")
    matched = demand(sample, compiled)
    proven = proof_modules(modules)
    jobs = {job["id"]: job for job in sample["postings"]}
    top = max(len(matched[key]) for key in ids)
    rows = []
    for row in [*capabilities, *({**e, "tier": None} for e in extensions)]:
        key, seed = row["id"], row["id"].startswith("CLOUD-")
        floci_text = row.get("floci_coverage") if seed else None
        floci = floci_score(floci_text) if seed else (5 if proven.get(key) else 1)
        planned = repos(row.get("repo_reuse")) if seed else ["AWS-Project"]
        value, factors = score(len(matched[key]), top, len(planned), floci, bool(proven.get(key)))
        modules_here = proven.get(key, [])
        rows.append({
            "id": key, "origin": "seed" if seed else "platform", "domain": row["domain"],
            "capability": row["capability"], "tier": row.get("tier"),
            "providers": {p: row[p] for p in ("aws", "azure", "gcp", "oci")} if seed else None,
            "demand": {"postings": matched[key], "count": len(matched[key]), "sample_size": sample["sample_size"],
                       "companies": sorted({jobs[j]["company"] for j in matched[key]}),
                       "families": sorted({jobs[j]["family"] for j in matched[key]})},
            "seed_job_evidence": row.get("job_evidence"),
            "floci_documented": floci_text,
            "oss_in_lab": OSS_IN_LAB.get(key),
            "proposed_lab": row.get("proposed_lab"),
            "planned_repos": planned,
            "modules": sorted(m["id"] for m in modules_here),
            "tests": sorted({t for m in modules_here for t in m["tests"]}),
            "evidence": sorted({e for m in modules_here for e in m["evidence"]}),
            "level": level(key, floci_text, proven),
            "score": value, "factors": {k: round(v, 2) for k, v in factors.items()},
        })
    rows.sort(key=lambda r: r["id"])
    covered = Counter(job["family"] for job in sample["postings"])
    seed_rows = [r for r in rows if r["origin"] == "seed"]
    levels = Counter(r["level"] for r in seed_rows)
    gaps = sorted((r for r in rows if r["level"] != "D3" and r["demand"]["count"]),
                  key=lambda r: (-r["score"], r["id"]))
    return {
        "schema_version": 1,
        "sample": {key: sample[key] for key in ("collected_on", "source", "method", "sample_size", "deduplication",
                                                "limitations")},
        "postings": sample["postings"],
        "families_in_sample": dict(sorted(covered.items())),
        "families_not_in_sample": [f for f in FAMILIES if f not in covered],
        "scoring": {"weights": WEIGHTS, "formula": "soma(peso * fator) / 5 * 100; cada fator de 0 a 5",
                    "factors": {
                        "demand": "5 * anúncios da amostra que casam / maior contagem entre as capacidades",
                        "reuse": "repositórios citados na semente (planejado, não verificado), 2,5 por repositório, até 5",
                        "floci": "5 se a semente declara EXEC ou Docker, 3 se só API, 1 se nada; nas capacidades da plataforma, 5 com prova local",
                        "proof": "5 se um módulo tem prova local indexada e teste",
                        "cost": "5 com prova local ou execução local declarada, 3 com API, 1 se depende de nuvem real"}},
        "levels": {"D0": "catalogado", "D1": "documentado no upstream (Floci); não testado aqui",
                   "D3": "prova local com dados ou efeito, indexada, com teste"},
        "summary": {
            "seed_capabilities": len(seed_rows), "platform_capabilities": len(rows) - len(seed_rows),
            "seed_levels": dict(sorted(levels.items())),
            "documented_coverage": f"{levels['D1'] + levels['D3']}/{len(seed_rows)}",
            "proven_coverage": f"{levels['D3']}/{len(seed_rows)}",
            "with_demand_in_sample": sum(1 for r in seed_rows if r["demand"]["count"]),
            "with_demand_and_proof": sum(1 for r in seed_rows if r["demand"]["count"] and r["level"] == "D3"),
        },
        "next_up": [{"id": r["id"], "capability": r["capability"], "score": r["score"],
                     "demand": r["demand"]["count"], "level": r["level"]} for r in gaps[:12]],
        "rows": rows,
    }


def cell(text):
    return str(text if text not in (None, "", []) else "—").replace("|", "\\|").replace("\n", " ")


def render(matrix):
    s, summary = matrix["sample"], matrix["summary"]
    lines = [
        "# Matriz de mercado e vagas · Cloud 360",
        "",
        "Gerado por `tools/market_matrix.py`; não edite à mão. Fontes: matriz semente de 62 capacidades",
        f"(SHA-256 fixado em `cloud360/catalog.py`), amostra de {s['sample_size']} vagas coletada em {s['collected_on']}",
        "(`cloud360/labs/market/job_sample_2026-11-23.json`), dicionário de termos",
        "(`cloud360/labs/market/terms.json`) e registro de módulos (`cloud360/platform_modules.json`).",
        "",
        "## Como ler",
        "",
        f"- **Demanda** é quantos dos {s['sample_size']} anúncios da amostra citam um termo da capacidade. É uma",
        "  seleção, não um censo: o número não estima frequência de mercado.",
        "- **Nível**: D0 catalogado; D1 o upstream (Floci) declara suporte, sem teste nosso; D3 há prova local com",
        "  dados ou efeito, indexada e com teste. Documentação nunca vira D3.",
        "- **Pontuação** (0–100) é a fórmula interna do adendo, não estatística: "
        + ", ".join(f"{k} {v:.2f}" for k, v in matrix["scoring"]["weights"].items()) + ".",
        "- **Repositório planejado** vem da semente e não foi verificado; o repositório que implementa os níveis D3",
        "  é este (AWS-Project), nos módulos listados.",
        "",
        "## Método e limites da amostra",
        "",
        s["method"],
        "",
        f"Deduplicação: {s['deduplication']}",
        "",
        *[f"- {item}" for item in s["limitations"]],
        "",
        "Famílias de cargo na amostra: " + ", ".join(f"{k} ({v})" for k, v in matrix["families_in_sample"].items()) + ".",
        "",
        "Famílias do plano fora da amostra: " + ", ".join(matrix["families_not_in_sample"]) + ".",
        "",
        "## Resumo",
        "",
        f"- Capacidades da semente: {summary['seed_capabilities']}; capacidades próprias da plataforma: "
        f"{summary['platform_capabilities']}.",
        f"- Níveis da semente: " + ", ".join(f"{k} {v}" for k, v in summary["seed_levels"].items()) + ".",
        f"- Cobertura documental (D1 ou mais): {summary['documented_coverage']}; funcionalidade comprovada (D3): "
        f"{summary['proven_coverage']}.",
        f"- Capacidades da semente citadas em ao menos um anúncio: {summary['with_demand_in_sample']}; dessas, com "
        f"prova local: {summary['with_demand_and_proof']}.",
        "",
        "## Próximas implementações sugeridas",
        "",
        "Capacidades citadas na amostra e ainda sem prova local, pela pontuação:",
        "",
        "| # | ID | Capacidade | Demanda | Nível | Pontuação |",
        "| --- | --- | --- | --- | --- | --- |",
        *[f"| {i} | {r['id']} | {cell(r['capability'])} | {r['demand']}/{s['sample_size']} | {r['level']} | {r['score']} |"
          for i, r in enumerate(matrix["next_up"], 1)],
        "",
        "## Matriz",
        "",
        "| ID | Capacidade | Prioridade (semente) | Demanda | Empresas | Provedores (AWS · Azure · GCP · OCI) | "
        "Suporte Floci (documental) | Alternativa open source no lab | Repositório planejado | Teste | Evidência | "
        "Nível | Pontuação |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in matrix["rows"]:
        providers = " · ".join(r["providers"].values()) if r["providers"] else "—"
        tests = ", ".join(f"`{Path(t).name}`" for t in r["tests"])
        lines.append(" | ".join([
            f"| {r['id']}", cell(r["capability"]), cell(r["tier"]), f"{r['demand']['count']}/{r['demand']['sample_size']}",
            cell(", ".join(r["demand"]["companies"])), cell(providers), cell(r["floci_documented"]),
            cell(r["oss_in_lab"]), cell(", ".join(r["planned_repos"])), cell(tests),
            cell(", ".join(r["evidence"])), r["level"], f"{r['score']} |"]))
    lines += ["", "## Vagas da amostra", "", "| ID | Empresa | Cargo | Família | Publicação | Requisitos (adendo) | URL |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for job in matrix["postings"]:
        lines.append(f"| {job['id']} | {cell(job['company'])} | {cell(job['role'])} | {cell(job['family'])} | "
                     f"{cell(job['published'])} | {cell(job['requirements'])} | <{job['url']}> |")
    return "\n".join(lines) + "\n"


def verify_sample(sample):
    """When the pinned addendum is available, every posting's requirement text and URL must appear in it."""
    name, digest = sample["source"]["file"], sample["source"]["sha256"]
    found = [p for inbox in (ROOT / "handoff/inbox", ROOT / "00_INBOX_REFERENCIAS") for p in inbox.rglob(name)]
    if not found:
        return False
    data = found[0].read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected SHA-256: {name}")
    text = data.decode("utf-8")
    for job in sample["postings"]:
        if job["requirements"] not in text or job["url"] not in text or job["company"] not in text:
            raise ValueError(f"posting {job['id']} does not match the addendum")
    return True


def generate():
    from cloud360 import catalog
    sample = read(SAMPLE)
    verify_sample(sample)
    registry = read(MODULES)
    matrix = build(catalog.source("capabilities")["capabilities"], registry["capability_extensions"],
                   registry["modules"], sample, read(TERMS))
    return json.dumps(matrix, indent=1, ensure_ascii=False) + "\n", render(matrix)


def proof():
    """Record a PR-28 run: sources pinned, committed files current, demand and levels consistent."""
    from datetime import datetime, timezone
    import subprocess
    from uuid import uuid4

    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    checks = []

    def check(name, ok, **detail):
        checks.append({"name": name, "status": "PASS" if ok else "FAIL", **detail})

    sample = read(SAMPLE)
    try:
        check("sample_matches_pinned_addendum", verify_sample(sample), postings=len(sample["postings"]))
    except ValueError as error:
        check("sample_matches_pinned_addendum", False, error=str(error))
    payload, markdown = generate()  # raises if the pinned capability seed is missing or altered
    from cloud360 import catalog
    check("capability_seed_pinned", True, sha256=catalog.SOURCES["capabilities"][1])
    stale = [p.name for p, body in ((OUT_JSON, payload), (OUT_MD, markdown))
             if not p.exists() or p.read_text(encoding="utf-8") != body]
    check("committed_matrix_is_current", not stale, stale=stale)
    matrix = json.loads(payload)
    matched = demand(sample, patterns(read(TERMS)["terms"]))
    check("demand_counts_only_sample_postings",
          all(r["demand"]["postings"] == matched[r["id"]] and r["demand"]["count"] <= sample["sample_size"]
              for r in matrix["rows"]))
    proven = proof_modules(read(MODULES)["modules"])
    check("d3_only_with_indexed_proof_and_test", all((r["level"] == "D3") == bool(proven.get(r["id"]))
                                                     for r in matrix["rows"]))
    check("sample_limits_declared", bool(matrix["sample"]["limitations"]) and bool(matrix["families_not_in_sample"]),
          families_not_in_sample=len(matrix["families_not_in_sample"]))
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "tools", "docs/market"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip())
    status = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
    run_id = f"cloud360-pr28-market-{uuid4().hex[:12]}"
    record = {"run_id": run_id, "status": status, "started_utc": started,
              "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source_commit": commit,
              "worktree_dirty": dirty, "real_cloud_spend_brl": 0,
              "scope": "offline; pinned capability seed x addendum job sample (10 postings, selection not census) x "
                       "platform module registry; no network, no cloud account",
              "checks": checks,
              "facts": {"summary": matrix["summary"], "next_up": matrix["next_up"],
                        "matrix_sha256": sha256(payload.encode()).hexdigest()}}
    target = ROOT / "_private/cloud360/evidence/pr28" / f"{run_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False).encode()
    target.write_bytes(body)
    print(json.dumps({"status": status, "artifact": target.relative_to(ROOT).as_posix(),
                      "sha256": sha256(body).hexdigest(), "passed": sum(c["status"] == "PASS" for c in checks),
                      "total": len(checks)}, indent=1))
    return 0 if status == "PASS" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("build", "check", "proof"))
    args = parser.parse_args(argv)
    if args.command == "proof":
        return proof()
    payload, markdown = generate()
    if args.command == "build":
        OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
        OUT_JSON.write_text(payload, encoding="utf-8", newline="\n")
        OUT_MD.write_text(markdown, encoding="utf-8", newline="\n")
        summary = json.loads(payload)["summary"]
        print(json.dumps({"written": [OUT_JSON.relative_to(ROOT).as_posix(), OUT_MD.relative_to(ROOT).as_posix()],
                          **summary}, ensure_ascii=False, indent=1))
        return 0
    stale = [p.name for p, body in ((OUT_JSON, payload), (OUT_MD, markdown))
             if not p.exists() or p.read_text(encoding="utf-8") != body]
    print(json.dumps({"stale": stale}))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
