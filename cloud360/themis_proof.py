"""Run a local Themis proof against a synthetic downstream consumer."""

from datetime import datetime, timezone
from hashlib import sha1, sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from cloud360.governance_gate import decide_policy, route_decision
from cloud360.model_manifest import git, stage
from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
THEMIS_BLOBS = {
    "core/policy_engine/engine.py": "f378272d9edc4dc14f56a2ea2e6b5e3b6d3a5b41",
    "core/policy_engine/policies.yaml": "642ac92591d1d815fc63a676f14f2697b116b472",
    "core/pii_detection/detector.py": "6ef235e7527ffe4de8736fdb3616d44567ee6df9",
    "core/audit_logs/logger.py": "c56c6c151d46fdc49e52082215345a85c4444a73",
    "shared/schemas.py": "8fad3393daa4c95d24093e44f5c7a11bd9785f59",
}
FIXTURES = (
    ("nonpersonal", "resumo da fila de eventos", "not_personal", "not_determined", {},
     "allow", True),
    ("synthetic_email", "contato lab@example.com", "not_personal", "not_determined", {},
     "requires_human_review", False),
    ("biometric_automated", "cenario sintetico 1", "sensitive", "consent",
     {"data_subtype": "biometric", "automated_decision": True}, "deny", False),
    ("health_review", "cenario sintetico 2", "sensitive", "not_determined",
     {"data_subtype": "health"}, "requires_human_review", False),
    ("health_mitigation", "cenario sintetico 3", "sensitive", "consent",
     {"data_subtype": "health", "ripd_conducted": True}, "allow_with_mitigation", False),
)


def exercise(snapshot, evidence):
    with patch.object(sys, "path", [str(snapshot), *sys.path]), \
         patch("socket.socket.connect", side_effect=RuntimeError("offline proof")), \
         patch("socket.socket.connect_ex", side_effect=RuntimeError("offline proof")):
        from core.audit_logs.logger import AuditLogger
        from core.pii_detection.detector import detect
        from core.policy_engine.engine import evaluate
        from shared.schemas import AuditEventType

        ledger = AuditLogger(evidence / "audit.jsonl")

        def record(decision):
            ledger.record_event(AuditEventType.POLICY_EVALUATION, "cloud360-lab", decision)

        deliveries = []
        cases = {}
        with patch("core.pii_detection.detector._get_spacy_nlp", return_value=None):
            for name, text, category, basis, context, expected, forwarded in FIXTURES:
                decision = decide_policy(evaluate, detect(text).findings, category, basis, context)
                if decision["decision"] != expected or route_decision(decision, record, deliveries.append) != forwarded:
                    raise ValueError(f"unexpected governance result for {name}: {decision}")
                cases[name] = {**decision, "forwarded": forwarded}

    if cases["synthetic_email"]["pii_count"] != 1 or len(deliveries) != 1 or len(ledger.read_events()) != len(FIXTURES):
        raise ValueError("unexpected governance or audit counts")
    raw = ledger.log_path.read_bytes()
    if b"lab@example.com" in raw or not ledger.verify_chain():
        raise ValueError("unexpected audit content or invalid chain")
    altered = raw.replace(b'"decision": "allow"', b'"decision": "deny"', 1)
    if altered == raw:
        raise ValueError("audit tamper fixture did not change")
    tampered = AuditLogger(snapshot / "tampered.jsonl")
    tampered.log_path.write_bytes(altered)
    if tampered.verify_chain():
        raise ValueError("tampered audit passed")
    return cases, sha256(raw).hexdigest()


def main():
    config = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))["repos"]
    ref = config["themis"]
    repo = ROOT.parent / ref["local"]
    sources = {}
    source_hashes = {}
    for name, expected in THEMIS_BLOBS.items():
        data = git(repo, "cat-file", "blob", f"{ref['ref']}:{name}")
        blob = sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if blob != expected:
            raise ValueError(f"unreviewed Themis blob: {name}")
        sources[name] = data
        source_hashes[name] = sha256(data).hexdigest()

    folder = ROOT / "_private/cloud360/evidence/pr10" / f"cloud360-pr10-{uuid4().hex[:12]}"
    if not safe_tree_path(folder, ROOT):
        raise ValueError("linked evidence path")
    folder.mkdir(parents=True)
    with TemporaryDirectory(prefix="cloud360-pr10-") as work:
        snapshot = Path(work)
        stage(snapshot, sources)
        cases, audit_digest = exercise(snapshot, folder)
    report = {
        "schema_version": 1,
        "status": "PASS",
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_commit": git(ROOT, "rev-parse", "HEAD").decode().strip(),
        "scope": "pinned Themis to a synthetic in-process consumer",
        "themis": {"pin": ref["ref"], "source_sha256": source_hashes},
        "cases": cases,
        "checks": {"contract_and_routing": "PASS", "audit_chain_and_tamper": "PASS",
                   "synthetic_email_absent_from_audit": "PASS", "omnimind_runtime": "SKIP", "mcp": "SKIP"},
        "audit_sha256": audit_digest,
        "real_cloud_spend_brl": 0,
    }
    output = folder / "report.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(output.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
