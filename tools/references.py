"""F1 · repositories referenced by the megaprompt: license, consumer, pool presence and clone decision.

  py -3.10 -B -m tools.references collect   # reads GitHub metadata (read-only, gh CLI) and the local JARVIS pool
  py -3.10 -B -m tools.references render    # offline: ecosystem/references.json -> docs/integrations/CLOUD360_REFERENCES.md
  py -3.10 -B -m tools.references check     # offline: the committed Markdown is current and the invariants hold

Nothing is cloned, pulled or moved. ``collect`` only calls ``gh api repos/<owner>/<repo>`` and reads
``.git/config`` of the clones listed by the JARVIS repository cards. The license SPDX id is GitHub's
detection; licenses GitHub cannot classify were read by hand and carry a reviewed note.
"""

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MEGAPROMPT = "MEGAPROMPT — MASTER CLOUD 360 FULL.txt"
MEGAPROMPT_SHA256 = "112569dd1f6097dfc21da73cf2c85935816ca2acf6fbceef91e2842d3976433b"
OUT_JSON = ROOT / "ecosystem/references.json"
OUT_MD = ROOT / "docs/integrations/CLOUD360_REFERENCES.md"
COMPOSE = ROOT / "cloud360/labs/compose.yml"
MODULES = ROOT / "cloud360/platform_modules.json"
CARDS = Path.home() / ".claude/state/repositories"
WORKSPACE = ROOT / "_private/cloud360/jarvis-workspace/registry/REPOS.json"
GITHUB = re.compile(r"https?://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)")
AUTHOR_OWNER = "yuri-fernando"
AUTHOR_REPOS = {"dubbern/jarvis"}  # listed with the owner's repositories in section 4 of the megaprompt
PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "MPL-2.0"}
# Container images the lab pins, per reference (cloud360/labs/compose.yml).
IMAGES = {
    "floci-io/floci": "floci/floci:", "floci-io/floci-az": "floci/floci-az:", "floci-io/floci-gcp": "floci/floci-gcp:",
    "floci-io/floci-oci": "floci/floci-oci:", "grafana/grafana": "grafana/grafana:", "grafana/k6": "grafana/k6:",
    "grafana/loki": "grafana/loki:", "prometheus/prometheus": "prom/prometheus:",
    "prometheus/alertmanager": "prom/alertmanager:",
}
# Python import names, per reference; a module consumes it when one of its code files imports it.
IMPORTS = {
    "duckdb/duckdb": "duckdb", "scikit-learn/scikit-learn": "sklearn", "mlflow/mlflow": "mlflow",
    "river-ml/river": "river", "nixtla/statsforecast": "statsforecast", "facebook/prophet": "prophet",
    "evidentlyai/evidently": "evidently", "feast-dev/feast": "feast", "bentoml/bentoml": "bentoml",
    "onnx/onnxruntime": "onnxruntime", "locustio/locust": "locust",
}
# Modules that run an image or follow a specification, reviewed against the compose services they start
# and the code that talks to them (the test checks every module exists).
CONSUMERS = {
    "floci-io/floci": ["sandbox", "provider_storage", "inventory", "serverless_lab", "iac_postgres"],
    "floci-io/floci-az": ["sandbox", "provider_storage"],
    "floci-io/floci-gcp": ["sandbox", "provider_storage", "provider_pubsub", "customer_activity"],
    "floci-io/floci-oci": ["sandbox", "provider_storage", "provider_queue_oci"],
    "grafana/grafana": ["observability_stack", "bi_lab"],
    "grafana/k6": ["loadgen", "load_balancer_lab", "multi_tenant_lab", "finops_lab"],
    "grafana/loki": ["observability_stack"],
    "prometheus/prometheus": ["observability_stack", "aiops"],
    "prometheus/alertmanager": ["observability_stack"],
    "finops-open-cost-and-usage-spec/focus_spec": ["finops_lab"],
}
# Read by hand where GitHub reports NOASSERTION, NONE or a moved/missing repository.
REVIEWED = {
    "metabase/metabase": ("AGPL-3.0 + comercial", "AGPL fora de enterprise/, licença comercial dentro"),
    "modelcontextprotocol/servers": ("MIT → Apache-2.0", "em transição de MIT para Apache-2.0"),
    "awslabs/distributed-load-testing-on-aws": ("Apache-2.0", "arquivo LICENSE.txt é Apache 2.0; repositório movido para aws-solutions"),
    "finops-open-cost-and-usage-spec/focus_spec": ("CC-BY-4.0 (especificação)", "licença de uso do documento; o lab só segue as colunas"),
    "logpai/loghub": ("Uso acadêmico", "datasets livres para pesquisa ou trabalho acadêmico, com citação do repositório"),
    "yuri-fernando/argus": ("MIT", "arquivo LICENSE é MIT; o GitHub não classifica"),
    "onnx/onnxruntime": ("NÃO RESOLVIDO", "a URL do megaprompt não existe; o projeto público é publicado pela Microsoft"),
    "river-ml/river": ("BSD-3-Clause", "a URL do megaprompt não existe; o projeto está em online-ml/river"),
}


def megaprompt_refs(text):
    """(owner/repo, heading of the section that cites it), first citation wins; order of appearance."""
    heading, seen = None, {}
    for line in text.splitlines():
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        for match in GITHUB.finditer(line):
            name = re.sub(r"\.git$", "", match.group(1).rstrip(".,)"))
            seen.setdefault(name.lower(), (name, heading))
    return seen


def gh_repo(name):
    result = subprocess.run(["gh", "api", f"repos/{name}", "--jq",
                             "[.full_name, (.license.spdx_id // \"NONE\"), .archived] | @tsv"],
                            capture_output=True, text=True, timeout=60)
    if result.returncode:
        return {"found": False}
    full, spdx, archived = result.stdout.strip().split("\t")
    return {"found": True, "full_name": full, "spdx": spdx, "archived": archived == "true"}


def pool_remotes(cards=CARDS):
    remotes = {}
    for card in sorted(cards.glob("*.json")):
        data = json.loads(card.read_text(encoding="utf-8"))
        config = Path(data.get("local_path") or "") / ".git/config"
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for url in re.findall(r"url\s*=\s*(\S+)", text):
            match = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", url)
            if match:
                remotes.setdefault(match.group(1).lower(), []).append(data["id"])
    return remotes


def workspace_refs():
    if not WORKSPACE.exists():
        return set()
    data = json.loads(WORKSPACE.read_text(encoding="utf-8"))
    return {re.sub(r"\.git$", "", re.sub(r"^https://github\.com/", "", row["url"])).lower()
            for group in ("references", "authored") for row in (data.get(group) or {}).values()}


def lab_usage(key, modules):
    usage, consumers = [], set()
    compose = COMPOSE.read_text(encoding="utf-8")
    image = IMAGES.get(key)
    if image:
        pinned = re.findall(rf"image:\s*({re.escape(image)}[^\s@]+)", compose)
        usage += [f"imagem {tag}" for tag in sorted(set(pinned))]
    module_code = {m["id"]: "\n".join((ROOT / path).read_text(encoding="utf-8", errors="replace")
                                      for path in m["code"] if (ROOT / path).is_file()) for m in modules}
    package = IMPORTS.get(key)
    if package:
        pattern = re.compile(rf"^\s*(import|from)\s+{package}\b", re.MULTILINE)
        hits = sorted(mid for mid, code in module_code.items() if pattern.search(code))
        if hits:
            usage.append(f"pacote Python {package}")
            consumers.update(hits)
    if key in CONSUMERS:
        consumers.update(CONSUMERS[key])
        if not image and not package:
            usage.append("especificação seguida pelo módulo")
    return usage, sorted(consumers)


def classify(key, spdx, author):
    reviewed = REVIEWED.get(key)
    license_id, note = (reviewed if reviewed else (spdx, None))
    if author:
        risk = "PRÓPRIO" if license_id != "NONE" else "PRÓPRIO_SEM_LICENÇA"
    elif license_id in PERMISSIVE:
        risk = "PERMISSIVA"
    elif license_id.startswith("AGPL"):
        risk = "COPYLEFT_REDE"
    elif license_id in ("NONE", "NÃO RESOLVIDO"):
        risk = "SEM_LICENÇA" if license_id == "NONE" else "NÃO_RESOLVIDO"
    else:
        risk = "REVISAR"
    return license_id, note, risk


def decision(row):
    if row["author"]:
        return "repositório próprio; consumido por referência e pin (ecosystem/repos.json)"
    if row["lab_usage"]:
        return "não clonar: o lab usa a imagem ou o pacote publicado, com versão fixada"
    if row["in_jarvis_pool"] or row["in_contingency_workspace"]:
        return "não clonar de novo: já existe localmente"
    if row["license_risk"] == "SEM_LICENÇA":
        return "não clonar: sem licença, somente leitura no GitHub; não copiar código"
    return "não clonar agora: referência para a fase que a usar"


def collect(fetched_on):
    path = ROOT / MEGAPROMPT
    data = path.read_bytes()
    if sha256(data).hexdigest() != MEGAPROMPT_SHA256:
        raise ValueError("unexpected SHA-256 of the megaprompt")
    refs = megaprompt_refs(data.decode("utf-8"))
    modules = json.loads(MODULES.read_text(encoding="utf-8"))["modules"]
    pool, workspace = pool_remotes(), workspace_refs()
    rows = []
    for key, (name, heading) in refs.items():
        meta = gh_repo(name)
        author = key.split("/")[0] == AUTHOR_OWNER or key in AUTHOR_REPOS
        spdx = meta.get("spdx", "NÃO RESOLVIDO") if meta["found"] else "NÃO RESOLVIDO"
        license_id, note, risk = classify(key, spdx, author)
        usage, consumers = lab_usage(key, modules)
        row = {"repo": name, "url": f"https://github.com/{name}", "megaprompt_section": heading,
               "github_found": meta["found"], "github_full_name": meta.get("full_name"),
               "archived": meta.get("archived"), "github_spdx": spdx, "license": license_id, "license_note": note,
               "license_risk": risk, "author": author, "lab_usage": usage, "consumers": consumers,
               "in_jarvis_pool": sorted(set(pool.get(key, []) + pool.get((meta.get("full_name") or "").lower(), []))),
               "in_contingency_workspace": key in workspace}
        row["decision"] = decision(row)
        rows.append(row)
    rows.sort(key=lambda r: r["repo"].lower())
    return {"schema_version": 1, "fetched_on": fetched_on,
            "source": {"file": MEGAPROMPT, "sha256": MEGAPROMPT_SHA256},
            "method": "URLs github.com do megaprompt; licença pela detecção do GitHub (gh api, somente leitura); "
                      "licenças não classificadas lidas à mão; presença no pool pelos remotes dos clones listados nos "
                      "cards do JARVIS; uso no lab pelas imagens fixadas no compose e pelos imports dos módulos.",
            "cloned": 0, "references": rows}


def summary(data):
    rows = data["references"]
    count = lambda pred: sum(1 for r in rows if pred(r))  # noqa: E731
    return {"total": len(rows), "author": count(lambda r: r["author"]),
            "third_party": count(lambda r: not r["author"]),
            "used_in_lab": count(lambda r: r["lab_usage"]),
            "in_jarvis_pool": count(lambda r: r["in_jarvis_pool"]),
            "in_contingency_workspace": count(lambda r: r["in_contingency_workspace"]),
            "by_risk": {risk: count(lambda r, risk=risk: r["license_risk"] == risk)
                        for risk in sorted({r["license_risk"] for r in rows})},
            "cloned": data["cloned"]}


def cell(value):
    if value in (None, "", [], False):
        return "—"
    if value is True:
        return "sim"
    if isinstance(value, list):
        value = ", ".join(value)
    return str(value).replace("|", "\\|")


def render(data):
    s = summary(data)
    lines = [
        "# Referências do megaprompt · licença, consumidor e decisão de clone",
        "",
        "Gerado por `tools/references.py render` a partir de `ecosystem/references.json`; não edite à mão.",
        f"Coleta em {data['fetched_on']}. Nenhum repositório foi clonado, atualizado ou movido nesta etapa.",
        "",
        "## Método",
        "",
        data["method"],
        "",
        "A licença é uma triagem. Antes de copiar código de terceiros para o repositório, leia o arquivo de licença no",
        "commit que for usado.",
        "",
        "## Resumo",
        "",
        f"- {s['total']} repositórios citados: {s['author']} próprios e {s['third_party']} de terceiros.",
        f"- Usados pelo lab (imagem ou pacote com versão fixada): {s['used_in_lab']}.",
        f"- Presentes no pool do JARVIS: {s['in_jarvis_pool']}; no workspace de contingência: "
        f"{s['in_contingency_workspace']}.",
        "- Por licença: " + ", ".join(f"{k} {v}" for k, v in s["by_risk"].items()) + ".",
        "",
        "## Pontos de atenção",
        "",
    ]
    for r in data["references"]:
        if r["license_risk"] in ("COPYLEFT_REDE", "SEM_LICENÇA", "NÃO_RESOLVIDO", "REVISAR", "PRÓPRIO_SEM_LICENÇA") \
                or r["license_note"]:
            what = {"COPYLEFT_REDE": "AGPL: o lab roda a imagem publicada, sem modificar; as obrigações da licença "
                                     "entram ao modificar e oferecer como serviço em rede",
                    "SEM_LICENÇA": "sem licença: somente leitura; não copiar código",
                    "NÃO_RESOLVIDO": "não resolvido",
                    "PRÓPRIO_SEM_LICENÇA": "repositório próprio sem licença declarada: decisão do dono",
                    "REVISAR": "revisar o texto da licença"}.get(r["license_risk"], "")
            detail = "; ".join(x for x in (what, r["license_note"]) if x)
            lines.append(f"- `{r['repo']}` ({r['license']}): {detail}.")
    lines += ["", "## Repositórios", "",
              "| Repositório | Seção do megaprompt | Licença | Classe | Uso no lab | Módulos consumidores | Pool JARVIS | "
              "Decisão |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in data["references"]:
        pool = r["in_jarvis_pool"] or ("workspace de contingência" if r["in_contingency_workspace"] else None)
        lines.append(f"| [{r['repo']}]({r['url']}) | {cell(r['megaprompt_section'])} | {cell(r['license'])} | "
                     f"{r['license_risk']} | {cell(r['lab_usage'])} | {cell(r['consumers'])} | {cell(pool)} | "
                     f"{cell(r['decision'])} |")
    return "\n".join(lines) + "\n"


def invariants(data, modules):
    """Offline checks that hold for the committed registry; returns a list of problems."""
    problems = []
    ids = {m["id"] for m in modules}
    compose = COMPOSE.read_text(encoding="utf-8")
    for r in data["references"]:
        if set(r["consumers"]) - ids:
            problems.append(f"{r['repo']}: unknown consumer {sorted(set(r['consumers']) - ids)}")
        for usage in r["lab_usage"]:
            if usage.startswith("imagem ") and usage.split(" ", 1)[1] not in compose:
                problems.append(f"{r['repo']}: image not pinned in compose: {usage}")
        if r["license_risk"] == "SEM_LICENÇA" and r["lab_usage"]:
            problems.append(f"{r['repo']}: unlicensed third-party code used by the lab")
        if r["license_risk"] == "COPYLEFT_REDE" and any(u.startswith("pacote") for u in r["lab_usage"]):
            problems.append(f"{r['repo']}: AGPL package linked into lab code")
    if data["cloned"] != 0:
        problems.append("this step must not clone")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("collect", "render", "check"))
    parser.add_argument("--fetched-on", default=date.today().isoformat())
    args = parser.parse_args(argv)
    modules = json.loads(MODULES.read_text(encoding="utf-8"))["modules"]
    if args.command == "collect":
        data = collect(args.fetched_on)
        OUT_JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    else:
        data = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    markdown = render(data)
    problems = invariants(data, modules)
    if args.command == "check":
        stale = not OUT_MD.exists() or OUT_MD.read_text(encoding="utf-8") != markdown
        print(json.dumps({"stale": stale, "problems": problems}, ensure_ascii=False))
        return 1 if stale or problems else 0
    OUT_MD.write_text(markdown, encoding="utf-8", newline="\n")
    print(json.dumps({**summary(data), "problems": problems}, ensure_ascii=False, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
