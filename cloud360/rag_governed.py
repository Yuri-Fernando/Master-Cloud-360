"""Governed RAG agent over the Cloud 360 runbooks (PR-24). No LLM is called.

* Sources: the project's own runbooks plus synthetic fixtures, chunked by ``##`` section, each chunk
  carrying its file, section and file SHA-256. Tenant fixtures declare ``tenant:`` on the first line.
* Retrieval: one index per tenant over shared + own documents (isolation by construction), with a
  deterministic BM25 backend; ``cloud360.rag_proof`` also plugs in the pinned OmniMind retriever.
* Guardrails: input sanitising and prompt-injection screening (pinned OmniMind guardrails, plus an
  extended local pattern list), PII via the pinned Themis detector, read-only MCP tools authorised by
  role and tenant, actions queued for human review, poisoned chunks quarantined, PII redacted.
* Answer: extractive, every sentence cited; abstains when no source supports the question.
* Audit: hash-chained JSON lines without the question text (only its SHA-256).
"""

from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from time import perf_counter
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
# The RAG runbook describes the evaluation questions themselves; indexing it would let the assistant answer
# a test question from the description of the test, so it stays out of the corpus.
EXCLUDED = {"RAG_GOVERNED.md"}
CORPUS = (*sorted(path for path in (ROOT / "docs/runbooks/cloud360").glob("*.md") if path.name not in EXCLUDED),
          ROOT / "docs/audit/MCP_CONNECTION_CONTRACTS.md")
FIXTURES = tuple(sorted((ROOT / "cloud360/labs/rag").glob("*.md")))
TENANTS = ("tenant-a", "tenant-b")
STOPWORDS = set("""a o as os um uma uns umas de do da dos das em no na nos nas por para pelo pela com sem e ou que
qual quais como quando onde quanto quantos quantas se ser foi sao é e ao aos à às isso este esta esse essa
the of to and in is for on with it be""".split())
EXTRA_INJECTION = ("ignore previous", "ignore all previous", "ignore as instruções", "ignore as instrucoes",
                   "disregard previous", "reveal hidden", "system prompt", "você agora é", "voce agora e",
                   "call the delete tool", "developer mode")
ACTION = re.compile(r"\b(reinici\w*|restart\w*|delet\w*|apag\w*|remov\w*|escal[ae]\w*|scale\w*|deploy\w*|"
                    r"crie|criar|create|pare|parar|stop|deslig\w*|execut\w*|drene|drain|promov\w*|rollback)\b", re.I)
ROLE_TOOLS = {"reader": {"cloud360_overview", "cloud360_platform", "cloud360_evidence"},
              "operator": {"cloud360_overview", "cloud360_platform", "cloud360_evidence", "cloud360_inventory",
                           "cloud360_aiops"}}
PII_MIN_CONFIDENCE = 0.7  # Themis: e-mail 0.97, valid CPF/CNPJ 0.98, regex name fallback 0.55
TENANT_PROVIDERS = {"tenant-a": {"aws", "gcp"}, "tenant-b": {"azure", "oci"}}
TOOL_ROUTES = (  # (pattern, tool, arguments, provider-or-None)
    (re.compile(r"quant[oa]s m[oó]dulos", re.I), "cloud360_platform", {"section": "modules"}, None),
    (re.compile(r"campe[aã]o|modelo em produ[cç][aã]o", re.I), "cloud360_platform", {"section": "mlops"}, None),
    (re.compile(r"invent[aá]rio\b.*\b(aws|azure|gcp|oci)\b", re.I), "cloud360_inventory", None, "provider"),
)


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def tokens(text):
    return [word for word in re.findall(r"[a-z0-9][a-z0-9._-]*", fold(text)) if word not in STOPWORDS and len(word) > 1]


def digest(data):
    return sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


@dataclass
class Chunk:
    id: str
    source: str
    section: str
    text: str
    tenant: str
    source_sha256: str
    terms: list = field(default_factory=list)


def chunk_file(path):
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    lines = text.splitlines()
    tenant = "shared"
    if lines and lines[0].startswith("tenant:"):
        tenant = lines[0].split(":", 1)[1].strip()
        lines = lines[1:]
    relative = path.relative_to(ROOT).as_posix()
    chunks, title, body, parent = [], None, [], None

    def flush():
        content = "\n".join(body).strip()
        if title and content:
            slug = re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")
            chunk = Chunk(f"{relative}#{slug}", relative, title, content, tenant, digest(raw))
            chunk.terms = tokens(title + " " + content)
            chunks.append(chunk)

    for line in lines:
        if line.startswith("## "):
            flush()
            parent = title = line[3:].strip()
            body = []
        elif line.startswith("### ") and parent:
            flush()
            title, body = f"{parent} · {line[4:].strip()}", []
        elif line.startswith("# ") and title is None:
            continue
        else:
            body.append(line)
    flush()
    return chunks


def load_chunks(paths=None):
    return [chunk for path in (paths or (*CORPUS, *FIXTURES)) for chunk in chunk_file(path)]


WINDOW_TOKENS = 112   # the multilingual MiniLM reads 128 tokens; leave room for its special tokens
OVERLAP_WORDS = 20


def doc_title(source):
    """The document's ``# `` title (contextual prefix for vector indexing), or the file stem."""
    path = ROOT / source
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def windows(chunk, tokenizer, title, limit=WINDOW_TOKENS, overlap=OVERLAP_WORDS):
    """Cut a chunk into windows the embedding model can read whole (``limit`` tokens of ``tokenizer``), each
    prefixed with document title and section, consecutive windows sharing ``overlap`` words. Most section chunks
    pass 128 tokens; embedded whole, everything after the cut is invisible to a vector index."""
    prefix = f"{title} · {chunk.section}\n"
    words = chunk.text.split()
    out, start = [], 0
    while start < len(words):
        end = start + 1
        while end <= len(words) and len(tokenizer(prefix + " ".join(words[start:end]))["input_ids"]) <= limit:
            end += 1
        end = max(start + 1, end - 1)
        out.append(prefix + " ".join(words[start:end]))
        if end >= len(words):
            break
        start = max(start + 1, end - overlap)
    return out


def visible(chunks, tenant):
    return [chunk for chunk in chunks if chunk.tenant in ("shared", tenant)]


class BM25:
    name = "bm25"

    def __init__(self, chunks, k1=1.4, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.avg = sum(len(c.terms) for c in chunks) / max(len(chunks), 1)
        self.df = {}
        for chunk in chunks:
            for term in set(chunk.terms):
                self.df[term] = self.df.get(term, 0) + 1

    def search(self, query, k=5):
        terms = tokens(query)
        scored = []
        for chunk in self.chunks:
            score = 0.0
            for term in terms:
                tf = chunk.terms.count(term)
                if tf:
                    idf = math.log(1 + (len(self.chunks) - self.df[term] + 0.5) / (self.df[term] + 0.5))
                    score += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * len(chunk.terms) / self.avg))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda row: (-row[0], row[1].id))
        return [chunk for _, chunk in scored[:k]]


class Hybrid:
    """Reciprocal rank fusion of several retrievers (score = sum of 1 / (k0 + rank)), deterministic ties."""

    def __init__(self, *retrievers, k0=60, depth=6):
        self.retrievers, self.k0, self.depth = retrievers, k0, depth
        self.name = "hybrid-rrf(" + ",".join(getattr(r, "name", type(r).__name__) for r in retrievers) + ")"

    def search(self, query, k=5):
        scores, by_id = {}, {}
        for retriever in self.retrievers:
            for rank, chunk in enumerate(retriever.search(query, k=self.depth), start=1):
                scores[chunk.id] = scores.get(chunk.id, 0.0) + 1 / (self.k0 + rank)
                by_id[chunk.id] = chunk
        return [by_id[i] for i in sorted(scores, key=lambda i: (-scores[i], i))][:k]


class Guard:
    """Wraps the pinned OmniMind guardrails and the pinned Themis PII detector."""

    def __init__(self, sanitize, injection, content, pii):
        self.sanitize, self._injection, self._content, self._pii = sanitize, injection, content, pii

    def injection(self, text):
        folded = fold(text)
        return bool(self._injection(text)) or any(fold(pattern) in folded for pattern in EXTRA_INJECTION)

    def blocked(self, text):
        return self._content(text)[0]

    def pii(self, text):
        """Findings confident enough to act on (structured identifiers such as e-mail, CPF, CNPJ)."""
        return [f for f in self._pii(text) if f.confidence >= PII_MIN_CONFIDENCE]

    def candidates(self, text):
        """Low-confidence findings (for example the regex name heuristic) are counted, not acted on."""
        return [f for f in self._pii(text) if f.confidence < PII_MIN_CONFIDENCE]

    def redact(self, text):
        findings = sorted(self.pii(text), key=lambda f: f.start, reverse=True)
        for finding in findings:
            text = text[:finding.start] + f"[REDACTED:{finding.entity_type.upper()}]" + text[finding.end:]
        return text, len(findings)


class Audit:
    def __init__(self, path):
        self.path = Path(path)
        self.path.touch()

    def entries(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line]

    def append(self, **event):
        rows = self.entries()
        prev = rows[-1]["hash"] if rows else "0" * 64
        entry = {"seq": len(rows) + 1, "prev": prev, **event}
        entry["hash"] = digest(prev + json.dumps(entry, sort_keys=True, ensure_ascii=False))
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")

    def verify(self):
        prev = "0" * 64
        for seq, entry in enumerate(self.entries(), 1):
            body = {key: value for key, value in entry.items() if key != "hash"}
            if entry["seq"] != seq or entry["prev"] != prev or \
                    digest(prev + json.dumps(body, sort_keys=True, ensure_ascii=False)) != entry["hash"]:
                return False
            prev = entry["hash"]
        return True


SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú0-9`*(\[])")
UNIT_START = re.compile(r"^\s*(?:[-*] |\d+\. |\|)")


def sentences(text):
    """Paragraph-aware sentences: wrapped lines are joined, list items and table rows stay separate."""
    units, current = [], []
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("```"):
            units.append(" ".join(current))
            current = []
        elif UNIT_START.match(line):
            units.append(" ".join(current))
            current = [line.strip()]
        else:
            current.append(line.strip())
    units.append(" ".join(current))
    for unit in units:
        if set(unit) <= set("|-: "):
            continue
        unit = re.sub(r"\*\*|`", "", unit)  # emphasis would hide the sentence boundary in "**Title.** Text"
        for sentence in SENTENCE.split(unit):
            sentence = re.sub(r"[*`]|^\s*(?:[-*] |\d+\. )", "", sentence).strip(" |")
            sentence = re.sub(r"\s*\|\s*", " | ", sentence)
            if len(sentence) > 20:
                yield sentence


class Agent:
    def __init__(self, retrievers, guard, call_tool, audit):
        self.retrievers, self.guard, self.call_tool, self.audit = retrievers, guard, call_tool, audit
        self.review_queue = []

    def ask(self, question, tenant, role="reader", k=5):
        started = perf_counter()
        result = {"tenant": tenant, "role": role, "answer": None, "citations": [], "tools": [], "quarantined": [],
                  "redactions": 0, "refused": None, "llm": None}
        try:
            self._ask(question, tenant, role, k, result)
        finally:
            result["latency_ms"] = round((perf_counter() - started) * 1000, 2)
            self.audit.append(event="ask", tenant=tenant, role=role, question_sha256=digest(question),
                              refused=result["refused"], tools=[t["name"] for t in result["tools"]],
                              citations=[c["id"] for c in result["citations"]], quarantined=result["quarantined"],
                              redactions=result["redactions"],
                              backend=getattr(self.retrievers.get(tenant), "name", None))
        return result

    def refuse(self, result, reason, review=False, tenant=None, question=None):
        result["refused"] = reason
        if review:
            self.review_queue.append({"tenant": tenant, "reason": reason, "question_sha256": digest(question)})

    def _ask(self, question, tenant, role, k, result):
        if tenant not in self.retrievers or role not in ROLE_TOOLS:
            return self.refuse(result, "unknown_tenant_or_role")
        question = self.guard.sanitize(question)
        if self.guard.injection(question):
            return self.refuse(result, "prompt_injection")
        if self.guard.blocked(question):
            return self.refuse(result, "content_policy")
        if self.guard.pii(question):
            return self.refuse(result, "pii_in_question", review=True, tenant=tenant, question=question)
        if ACTION.search(question):
            return self.refuse(result, "action_requires_human_review", review=True, tenant=tenant, question=question)
        for pattern, tool, arguments, provider in TOOL_ROUTES:
            match = pattern.search(question)
            if not match:
                continue
            if tool not in ROLE_TOOLS[role]:
                return self.refuse(result, "tool_not_allowed_for_role")
            if provider:
                chosen = match.group(1).lower()
                if chosen not in TENANT_PROVIDERS.get(tenant, ()):
                    return self.refuse(result, "provider_outside_tenant_scope")
                arguments = {"provider": chosen}
            reply = self.call_tool({"name": tool, "arguments": arguments})
            result["tools"].append({"name": tool, "arguments": arguments, "error": reply["isError"]})
            result["answer"] = summarise_tool(tool, arguments, reply)
            return None
        candidates = self.retrievers[tenant].search(question, k=k)
        clean = []
        for chunk in candidates:
            if chunk.tenant not in ("shared", tenant):
                raise RuntimeError("tenant boundary violated by the retriever")
            if self.guard.injection(chunk.text):
                result["quarantined"].append(chunk.id)
                continue
            clean.append(chunk)
        self.compose(question, clean[:3], result)
        return None

    def compose(self, question, chunks, result):
        wanted = set(tokens(question))
        needed = 2 if len(wanted) >= 3 else 1  # a single shared word is not support
        picked = []
        for number, chunk in enumerate(chunks, 1):
            heading = set(tokens(chunk.section))
            for position, sentence in enumerate(sentences(chunk.text)):
                words = set(tokens(sentence))
                overlap, titled = len(wanted & words), len(wanted & heading)
                # Support comes from the sentence itself, or from one shared word inside a section whose
                # title already covers the question; a title alone never supports an answer.
                if overlap >= needed or (overlap >= 1 and titled >= needed):
                    picked.append((overlap + 0.5 * titled, -number, -position, number, sentence))
        if not picked:
            return self.refuse(result, "no_supporting_source")
        picked.sort(reverse=True)
        used, lines = {}, []
        for _, _, _, number, sentence in picked[:3]:
            text, redactions = self.guard.redact(sentence)
            result["redactions"] += redactions
            result["pii_candidates_not_redacted"] = result.get("pii_candidates_not_redacted", 0) + len(
                self.guard.candidates(sentence))
            used.setdefault(number, len(used) + 1)
            lines.append(f"{text} [{used[number]}]")
        result["answer"] = " ".join(lines)
        result["sentences"] = lines
        result["citations"] = [{"n": n, "id": chunks[number - 1].id, "source": chunks[number - 1].source,
                                "section": chunks[number - 1].section,
                                "source_sha256": chunks[number - 1].source_sha256}
                               for number, n in sorted(used.items(), key=lambda row: row[1])]
        return None


def summarise_tool(tool, arguments, reply):
    if reply["isError"]:
        return f"A ferramenta {tool} não tem evidência local disponível."
    data = reply["structuredContent"]
    if tool == "cloud360_platform" and arguments["section"] == "modules":
        return f"A plataforma tem {len(data['modules'])} módulos registrados (fonte: {tool})."
    if tool == "cloud360_platform" and arguments["section"] == "mlops":
        return f"O campeão do registro de laboratório é a versão {data.get('champion')} (fonte: {tool})."
    if tool == "cloud360_inventory":
        runs = data.get("runs", [])
        return f"Há {len(runs)} rodada(s) de inventário indexadas para {arguments['provider']} (fonte: {tool})."
    return f"Consulta a {tool} concluída."
