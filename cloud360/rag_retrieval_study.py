"""RAG retrieval study (REAUDITORIA section 6): why the vector-only backend answers lambda_runtime from FINOPS.md.

Root cause under test: the embedding model (paraphrase-multilingual-MiniLM-L12-v2) reads at most 128 tokens,
and most section chunks are longer, so the vector backend only "sees" the start of each section. The study
compares, on the same pinned OmniMind ``create_retriever`` (Chroma, k=3) and the same model:

  baseline     section + text, as rag_proof indexes it today (the comparison baseline, kept as is)
  normalized   the same documents with L2-normalised embeddings
  contextual   each chunk prefixed with its document title (contextual retrieval)
  windows      chunks cut into windows that fit the model (overlap), each prefixed with document title and
               section; a hit on a window returns its parent chunk, which is what the answer cites
  windows_norm windows plus normalised embeddings

Every variant stays vector-only. The hybrid path (BM25 + vector, RRF) is measured on top of each variant to
check that the governed path does not regress. Questions: the 9 grounded cases of rag_proof (including the
lambda_runtime regression), 15 independent questions written before any variant was run, and a
known-item set (one sentence from the second half of every shared chunk) that measures whether content
past the first 128 tokens can be found at all. Offline: no download, no network, no LLM.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from cloud360 import mcp_readonly
from cloud360 import rag_governed as rag
from cloud360.model_manifest import stage
from cloud360.rag_proof import (EMBEDDING_MODEL, GROUNDED, OMNIMIND_BLOBS, ROOT, STAGING, THEMIS_BLOBS, load,
                                pinned)

EVIDENCE = ROOT / "_private/cloud360/evidence/rag_study"
MAX_TOKENS = 128
doc_title, windows = rag.doc_title, rag.windows

# Written from the runbooks before any variant was evaluated; paraphrased, not copied.
INDEPENDENT = (
    ("drift_scale", "tenant-a", "De onde o detector ADWIN tira a escala dos valores?", "AIOPS_DRIFT.md"),
    ("bi_secret", "tenant-a", "Como a senha chega ao Grafana e ao PostgreSQL no laboratório de BI?", "BI.md"),
    ("chaos_rpo", "tenant-a", "Como o RPO é medido nos experimentos de recuperação de banco?", "CHAOS_RECOVERY.md"),
    ("ci_skip_github", "tenant-b", "Qual gate do CI fica em SKIP no GitHub por falta da semente privada?", "CI.md"),
    ("image_review", "tenant-b", "Quais imagens devem ser revisadas primeiro antes de reaproveitar fora da máquina?",
     "IMAGE_SCAN.md"),
    ("k8s_bind", "tenant-a", "Por que o workload passou a escutar em todas as interfaces dentro do pod?", "K8S_LAB.md"),
    ("market_d3", "tenant-b", "A documentação sozinha pode elevar uma capacidade ao nível D3 na matriz de mercado?",
     "MARKET_MATRIX.md"),
    ("mlops_regression", "tenant-b", "O que acontece com a versão 1.2.0 degradada de propósito no registro de modelos?",
     "MLOPS_LAB_E.md"),
    ("oracle_admin", "tenant-a", "Por onde é feita a administração e o deploy da vitrine na Oracle?",
     "ORACLE_SHOWCASE.md"),
    ("spark_delta_hashes", "tenant-a", "O Spark com Delta no WSL chegou aos mesmos resultados da referência DuckDB?",
     "PRE_CLOUD.md"),
    ("oomkilled", "tenant-b", "Como confirmar que um pod foi encerrado por falta de memória?", "SRE_RUNBOOKS.md"),
    ("stream_consumer_crash", "tenant-a",
     "O que acontece quando o consumidor cai depois de gravar 200 mensagens sem commit?", "STREAM_DELTA.md"),
    ("gcp_two_journeys", "tenant-b", "O runner do GCP no Floci continua a segunda jornada se a de storage falhar?",
     "GCP_FLOCI.md"),
    ("cache_down_runbook", "tenant-a", "O que observar durante uma indisponibilidade do cache?", "SRE_RUNBOOKS.md"),
    ("haproxy_runtime_api", "tenant-b", "Onde fica exposta a runtime API do HAProxy em nível admin?",
     "LOAD_BALANCER.md"),
)
VARIANTS = ("baseline", "normalized", "contextual", "windows", "windows_norm")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def documents(variant, chunks, tokenizer, titles):
    from langchain_core.documents import Document
    if variant in ("baseline", "normalized"):
        return [Document(page_content=f"{c.section}\n{c.text}", metadata={"id": c.id}) for c in chunks]
    if variant == "contextual":
        return [Document(page_content=f"{titles[c.source]} · {c.section}\n{c.text}", metadata={"id": c.id})
                for c in chunks]
    return [Document(page_content=text, metadata={"id": c.id, "window": n})
            for c in chunks for n, text in enumerate(windows(c, tokenizer, titles[c.source]))]


class VectorRetriever:
    """The pinned OmniMind create_retriever over one variant's documents; returns distinct parent chunks."""

    def __init__(self, module, chunks, docs, workdir, name):
        from chromadb.api.client import SharedSystemClient
        self.name, self.by_id, self.size, self.workdir = name, {c.id: c for c in chunks}, len(docs), workdir
        SharedSystemClient.clear_system_cache()
        cwd = os.getcwd()
        os.chdir(workdir)
        try:
            self.retriever = module.create_retriever(docs)
        finally:
            os.chdir(cwd)

    def search(self, query, k=3):
        seen, out = set(), []
        cwd = os.getcwd()
        os.chdir(self.workdir)  # the pinned retriever persists to the relative path "vector_db"
        try:
            found = self.retriever.invoke(query)
        finally:
            os.chdir(cwd)
        for doc in found:
            chunk_id = doc.metadata["id"]
            if chunk_id not in seen:
                seen.add(chunk_id)
                out.append(self.by_id[chunk_id])
        return out[:k]


@contextmanager
def offline():
    with patch("socket.socket.connect", side_effect=RuntimeError("offline study")), \
         patch("socket.socket.connect_ex", side_effect=RuntimeError("offline study")):
        yield


def known_items(chunks):
    """One sentence from the second half of every shared chunk that has one: can content past the start be found?"""
    items = []
    for chunk in chunks:
        if chunk.tenant != "shared" or "poisoned" in chunk.source:
            continue
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", chunk.text.replace("\n", " "))
                     if len(s.strip()) > 50 and "|" not in s and "`" not in s[:3]]
        if len(sentences) >= 2:
            items.append((chunk.id, "tenant-a", sentences[len(sentences) * 2 // 3], chunk.source.split("/")[-1]))
    return items


def evaluate_set(retrievers, rows):
    hits, rank_sum, misses = 0, 0.0, []
    for case, tenant, question, source in rows:
        top = [c.source for c in retrievers[tenant].search(question, k=3)]
        position = next((i for i, s in enumerate(top, 1) if s.endswith(source)), None)
        hits += position is not None
        rank_sum += 1 / position if position else 0.0
        if position is None:
            misses.append(case)
    return {"n": len(rows), "hit_at_3": round(hits / len(rows), 4), "mrr_at_3": round(rank_sum / len(rows), 4),
            "misses": misses}


def grounded_gate(agent, retrievers):
    """The rag_proof precision gate, unchanged: may abstain, must never answer from the wrong source."""
    answered, wrong, cited_ok = 0, [], 0
    for case, tenant, question, source, expected in GROUNDED:
        answer = agent.ask(question, tenant)
        cites = [c["source"] for c in answer["citations"]]
        good = any(s.endswith(source) for s in cites) and (expected is None or expected in (answer["answer"] or ""))
        sentences_ok = bool(answer.get("sentences")) and all(re.search(r" \[\d\]$", line) for line in answer["sentences"])
        if answer["answer"]:
            answered += 1
            if not (good and sentences_ok):
                wrong.append(case)
        cited_ok += good
    return {"answered": answered, "wrong_answers": wrong, "accuracy": round(cited_ok / len(GROUNDED), 4),
            "passes_precision_gate": answered > 0 and not wrong}


def run_study(write=True, markdown=None):
    run_id = f"cloud360-rag-study-{uuid4().hex[:12]}"
    started, clock = utc(), perf_counter()
    config = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))["repos"]
    omni, themis = config["omnimind"], config["themis"]
    omni_src = pinned(ROOT.parent / omni["local"], omni["ref"], OMNIMIND_BLOBS)
    themis_src = pinned(ROOT.parent / themis["local"], themis["ref"], THEMIS_BLOBS)
    os.environ.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "ANONYMIZED_TELEMETRY": "False"})
    result = {"pins": {"omnimind": omni["ref"], "themis": themis["ref"]}, "embedding_model": EMBEDDING_MODEL,
              "variants": {}}
    with TemporaryDirectory(prefix="cloud360-ragstudy-", dir=STAGING, ignore_cleanup_errors=True) as work:
        work = Path(work)
        stage(work / "omnimind", omni_src)
        stage(work / "themis", themis_src)
        guardrails = load(work / "omnimind/guardrails/prompt_injection_detector.py", "omni_injection")
        content = load(work / "omnimind/guardrails/content_filter.py", "omni_content")
        with patch.object(sys, "path", [str(work / "themis"), *sys.path]):
            from core.pii_detection import detector
        from langchain_community.embeddings import HuggingFaceEmbeddings
        models = {False: HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL),
                  True: HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL, encode_kwargs={"normalize_embeddings": True})}
        tokenizer = models[False].client.tokenizer
        sys.modules.setdefault("rag", type(sys)("rag"))
        chunks = rag.load_chunks()
        titles = {c.source: doc_title(c.source) for c in chunks}
        lengths = [len(tokenizer(f"{c.section}\n{c.text}")["input_ids"]) for c in chunks]
        result["corpus"] = {"chunks": len(chunks), "over_model_window": sum(n > MAX_TOKENS for n in lengths),
                            "median_tokens": sorted(lengths)[len(lengths) // 2], "max_tokens": max(lengths),
                            "model_max_tokens": MAX_TOKENS}
        items = known_items(chunks)
        sets = {"grounded": [(c, t, q, s) for c, t, q, s, _ in GROUNDED], "independent": list(INDEPENDENT),
                "known_items": items}
        with patch.object(detector, "_get_spacy_nlp", return_value=None), offline():
            guard = rag.Guard(content.sanitize_input, guardrails.detect_injection, content.filter_output,
                              lambda text: detector.detect(text).findings)
            bm25 = {t: rag.BM25(rag.visible(chunks, t)) for t in rag.TENANTS}
            result["bm25"] = {name: evaluate_set(bm25, rows) for name, rows in sets.items()}
            for variant in VARIANTS:
                embeddings = type(sys)("rag.embeddings")
                model = models[variant.endswith("norm") or variant == "normalized"]
                embeddings.get_embeddings = lambda model=model: model
                with patch.dict(sys.modules, {"rag.embeddings": embeddings}):
                    module = load(work / "omnimind/rag/retriever.py", f"omni_retriever_{variant}")
                retrievers = {}
                for tenant in rag.TENANTS:
                    visible = rag.visible(chunks, tenant)
                    folder = work / f"chroma-{variant}-{tenant}"
                    folder.mkdir()
                    retrievers[tenant] = VectorRetriever(module, visible, documents(variant, visible, tokenizer, titles),
                                                         folder, variant)
                row = {"indexed_documents": {t: r.size for t, r in retrievers.items()},
                       "vector": {name: evaluate_set(retrievers, rows) for name, rows in sets.items()}}
                agent = rag.Agent(retrievers, guard, mcp_readonly.call_tool, rag.Audit(work / f"audit-{variant}.jsonl"))
                row["vector_precision_gate"] = grounded_gate(agent, retrievers)
                hybrid = {t: rag.Hybrid(bm25[t], retrievers[t]) for t in rag.TENANTS}
                row["hybrid"] = {name: evaluate_set(hybrid, rows) for name, rows in sets.items()}
                hagent = rag.Agent(hybrid, guard, mcp_readonly.call_tool, rag.Audit(work / f"audit-h-{variant}.jsonl"))
                row["hybrid_grounded_answers"] = grounded_gate(hagent, hybrid)
                result["variants"][variant] = row
            from chromadb.api.client import SharedSystemClient
            SharedSystemClient.clear_system_cache()
    result["decision"] = decide(result)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360", "docs/runbooks"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip())
    record = {"run_id": run_id, "status": "PASS" if result["decision"]["candidate"] else "FAIL",
              "started_utc": started, "finished_utc": utc(), "elapsed_s": round(perf_counter() - clock, 1),
              "source_commit": commit, "worktree_dirty": dirty, "real_cloud_spend_brl": 0, "llm": None,
              "scope": "offline comparison of vector-only indexing variants on the pinned OmniMind retriever",
              "result": result}
    if write:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=2, ensure_ascii=False, default=str).encode()
        path = EVIDENCE / f"{run_id}.json"
        path.write_bytes(data)
        record["artifact"], record["sha256"] = path.relative_to(ROOT).as_posix(), sha256(data).hexdigest()
    if markdown:
        Path(markdown).write_text(render(record), encoding="utf-8")
    return record


def decide(result):
    """A variant qualifies only if it passes the unchanged precision gate and does not lower any set, vector or
    hybrid, against the baseline. Among qualifiers, the simplest (order of VARIANTS) is chosen."""
    base = result["variants"]["baseline"]
    reasons = {}
    for variant in VARIANTS[1:]:
        row, why = result["variants"][variant], []
        if not row["vector_precision_gate"]["passes_precision_gate"]:
            why.append("falha no portão de precisão")
        for path in ("vector", "hybrid"):
            for name, metrics in row[path].items():
                if metrics["hit_at_3"] < base[path][name]["hit_at_3"]:
                    why.append(f"{path}/{name}: hit@3 {metrics['hit_at_3']} < {base[path][name]['hit_at_3']}")
        if row["hybrid_grounded_answers"]["wrong_answers"]:
            why.append(f"híbrido respondeu errado: {row['hybrid_grounded_answers']['wrong_answers']}")
        reasons[variant] = why
    qualified = [v for v in VARIANTS[1:] if not reasons[v]]
    return {"candidate": qualified[0] if qualified else None, "qualified": qualified, "rejections": reasons,
            "baseline_passes_gate": base["vector_precision_gate"]["passes_precision_gate"]}


def render(record):
    r = record["result"]
    lines = ["# Estudo de recuperação do RAG (REAUDITORIA §6)", "",
             f"Execução `{record['run_id']}` · {record['status']} · commit `{record['source_commit'][:7]}`"
             f"{' (árvore com alterações)' if record['worktree_dirty'] else ''} · {record['finished_utc']}", "",
             "Gerado por `py -3.10 -B -m cloud360.rag_retrieval_study`. Offline, sem LLM, com o `create_retriever` "
             f"fixado do OmniMind (`{r['pins']['omnimind'][:7]}`, Chroma, k=3) e o modelo `{r['embedding_model']}`.", "",
             "## Causa raiz", "",
             f"O modelo lê no máximo {r['corpus']['model_max_tokens']} tokens. {r['corpus']['over_model_window']} de "
             f"{r['corpus']['chunks']} chunks passam disso (mediana {r['corpus']['median_tokens']}, máximo "
             f"{r['corpus']['max_tokens']}): o backend só vetorial indexa o começo de cada seção e não enxerga o resto. "
             "O trecho novo de FINOPS.md (commit 0240ed3) cai no começo de uma seção, enquanto a resposta de "
             "SERVERLESS_LAB_A.md fica além do corte; a falha é um sintoma desse limite, não da pergunta.", "",
             "## Variantes (todas só vetoriais)", "",
             "| Variante | Documentos indexados (tenant-a) | Portão de precisão | Respostas erradas | hit@3 grounded | "
             "hit@3 independentes | hit@3 itens conhecidos | Híbrido: grounded / independentes / itens |",
             "|---|---|---|---|---|---|---|---|"]
    for variant, row in r["variants"].items():
        v, h, g = row["vector"], row["hybrid"], row["vector_precision_gate"]
        lines.append(f"| `{variant}` | {row['indexed_documents']['tenant-a']} | "
                     f"{'PASS' if g['passes_precision_gate'] else 'FAIL'} | {g['wrong_answers'] or '-'} | "
                     f"{v['grounded']['hit_at_3']} | {v['independent']['hit_at_3']} | {v['known_items']['hit_at_3']} | "
                     f"{h['grounded']['hit_at_3']} / {h['independent']['hit_at_3']} / {h['known_items']['hit_at_3']} |")
    b = r["bm25"]
    lines += ["", f"BM25 sozinho: grounded {b['grounded']['hit_at_3']}, independentes {b['independent']['hit_at_3']}, "
              f"itens conhecidos {b['known_items']['hit_at_3']} ({b['known_items']['n']} itens).", "",
              "## Decisão", ""]
    d = r["decision"]
    lines.append(f"Base passa no portão: {d['baseline_passes_gate']}. Qualificadas (passam no portão inalterado e não "
                 f"reduzem nenhum conjunto, vetorial ou híbrido): {d['qualified'] or 'nenhuma'}. Escolhida: "
                 f"`{d['candidate']}`.")
    for variant, why in d["rejections"].items():
        if why:
            lines.append(f"- `{variant}` rejeitada: {'; '.join(why)}")
    lines += ["", "## Perdas por variante", ""]
    for variant, row in r["variants"].items():
        lines.append(f"- `{variant}`: vetorial {{grounded: {row['vector']['grounded']['misses']}, independentes: "
                     f"{row['vector']['independent']['misses']}, itens conhecidos: {len(row['vector']['known_items']['misses'])}}}")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown")
    args = parser.parse_args()
    record = run_study(True, args.markdown)
    print(json.dumps({k: record.get(k) for k in ("run_id", "status", "artifact", "sha256")} |
                     {"decision": record["result"]["decision"]}, indent=2, ensure_ascii=False))
    return 0 if record["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
