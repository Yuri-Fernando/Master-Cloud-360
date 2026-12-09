"""Credit Risk Lifecycle Lab proof: E00-E13 end to end, offline, with private evidence and sanitised outputs.

  py -3.10 -B -m cloud360.credit_risk_proof              # full run (about 3-4 minutes)
  py -3.10 -B -m cloud360.credit_risk_proof --shap-rows 400   # smaller SHAP sample for a quick check

Runs in process: no container, no cloud SDK call, and every socket connection attempt raises during the
run (the check ``no_network_attempted`` records any attempt). The RiskCredit champion stays
PendingManualApproval; only the synthetic lab family is served, approved and rolled back.
Public outputs (docs/labs/credit_risk/) are an allowlist of aggregates and pass a privacy scan.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from cloud360 import showcase

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/credit_risk"
PUBLIC = ROOT / "docs/labs/credit_risk"
STAGING = Path("D:/Claude Temp/staging")
PUBLIC_FIELDS = ("id", "title", "status", "seed", "model_version", "hypothesis", "intervention", "baseline", "sample",
                 "expected", "obtained", "conclusion", "limitations", "result_sha256")
# Never in a public output: the private work repository, its folder, local drive paths, private evidence paths.
FORBIDDEN = [re.compile(p, re.I) for p in (r"dduas", r"jack\s*dduas", r"[A-Z]:\\", r"Outros computadores",
                                            r"_private/", r"github\.com/Yuri-Fernando/DDuas")]


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def git(*args):
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else None


def privacy_findings(text: str) -> list[str]:
    hits = [p.pattern for p in FORBIDDEN if p.search(text)]
    hits += [kind for kind in showcase.leaks(text) if kind != "account_id"]
    return hits


def public_results(results: list[dict]) -> list[dict]:
    return [{key: row[key] for key in PUBLIC_FIELDS if key in row} for row in results]


def health_report(record: dict) -> str:
    lines = ["# Relatório de saúde do modelo · Credit Risk Lifecycle Lab", "",
             f"Execução `{record['run_id']}` · status **{record['status']}** · commit `{(record['source_commit'] or '')[:7]}`"
             f"{' (árvore com alterações)' if record['worktree_dirty'] else ''} · {record['finished_utc']}", "",
             "Gerado por `py -3.10 -B -m cloud360.credit_risk_proof`. Dois objetos, nunca misturados: o champion público "
             "do RiskCredit (UCI Taiwan 2005, PD de mês seguinte), só em avaliação offline e mantido em "
             "`PendingManualApproval`; e a família sintética `lab-scorecard` (PD de 12 meses), a única servida, aprovada "
             "por identidade de laboratório, promovida e revertida. Nenhum dado de cliente real.", "",
             "| Cenário | Status | Conclusão |", "|---|---|---|"]
    cell = lambda text: str(text).replace("|", "\\|")
    for row in record["results"]:
        lines.append(f"| {row['id']} · {cell(row['title'])} | {row['status']} | {cell(row['conclusion'])} |")
    lines += ["", "## Verificações da prova", "", "| Verificação | Resultado |", "|---|---|"]
    lines += [f"| `{c['name']}` | {c['status']} |" for c in record["checks"]]
    lines += ["", "## Notas de método (declaradas, não escondidas)", "",
              "- **E06 foi redesenhado antes da execução de evidência.** Na primeira versão (execução de desenvolvimento, "
              "não registrada como evidência), o ganho do vazamento ficou em 0,049, abaixo do limiar de 0,05 fixado antes, "
              "e o drift temporal estava confundido com a mudança de regime. O desenho mudou (vazamento = proxy do alvo "
              "observado na maturação, com 10% de ruído; conceito que se afasta do modelo antigo); os critérios não mudaram.",
              "- **E08 com proxy moderado não sinalizou (AIR ≈ 0,95).** O resultado foi mantido; a variante com proxy forte "
              "exige revisão humana. Ausência de alerta num cenário não prova ausência de viés.",
              "- **O lab-scorecard v1.0.0 superestima a PD** (O/E ≈ 0,81, ECE ≈ 0,06 na referência), achado registrado no E00.",
              "- **E12 é PARTIAL:** latência medida em processo local, sem rede, fila nem concorrência real; não é SLO de produção.",
              "- O RiskCredit prevê inadimplência **no mês seguinte**; qualquer comparação com PD de 12 meses exige conversão "
              "de horizonte explícita (1-(1-p)^t sob hazard constante), nunca multiplicar por 12."]
    lines += ["", "Resultados completos e limitações por cenário: [SCENARIO_RESULTS.json](SCENARIO_RESULTS.json). "
              "Leitura guiada: material de estudo local, fora do repositório público.", ""]
    return "\n".join(lines)


class Proof:
    def __init__(self, shap_rows: int):
        self.run_id = f"cloud360-credit-risk-{uuid4().hex[:12]}"
        self.shap_rows = shap_rows
        self.checks, self.network_attempts = [], []

    def check(self, name, ok, **detail):
        status = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append({"name": name, "status": status, **detail})
        print(f"[{status}] {name} {json.dumps(detail, default=str)[:240]}", flush=True)

    def _deny(self, *args, **kwargs):
        self.network_attempts.append(str(args[1:2])[:80])
        raise OSError("network disabled during the credit risk proof")

    def execute(self) -> dict:
        from cloud360.credit_risk import scenarios

        started = utc()
        plots_dir = EVIDENCE / self.run_id
        outcome = None
        base = STAGING if STAGING.is_dir() else None
        try:
            with TemporaryDirectory(prefix="credit-risk-", dir=base) as folder, \
                    patch.object(socket.socket, "connect", self._deny), patch.object(socket.socket, "connect_ex", self._deny):
                outcome = scenarios.run(Path(folder), plots_dir, self.shap_rows)
        except Exception as error:
            self.check("unexpected_error", False, error=f"{type(error).__name__}: {str(error)[:400]}")
        results = outcome["results"] if outcome else []
        by_id = {row["id"]: row for row in results}
        failed = [row["id"] for row in results if row["status"] in ("FAIL", "BLOCKED")]
        self.check("scenarios_executed", len(by_id) == 14, executed=sorted(by_id))
        self.check("no_scenario_failed", not failed, failed=failed)
        self.check("no_network_attempted", not self.network_attempts, attempts=self.network_attempts[:5])
        if outcome:
            self.check("monitoring_windows_match_contract", outcome["windows_valid"], windows=len(outcome["windows"]))
            self.check("riskcredit_stays_pending_manual_approval",
                       outcome["champion"]["approval_status"] == "PendingManualApproval"
                       and by_id.get("E10", {}).get("obtained", {}).get("riskcredit_refusal", {}).get("refused_reason") == "out_of_scope_model")
            e00 = by_id.get("E00", {}).get("obtained", {})
            self.check("frozen_baseline_reproduced", bool(e00.get("golden_parity", {}).get("passed"))
                       and max(v["abs_delta"] for v in e00.get("reproduced_vs_reported", {"x": {"abs_delta": 1}}).values()) < 1e-6)
            manifests = outcome.get("manifests", [])
            rc_manifest = next((m for m in manifests if not m["family"].startswith("lab")), {})
            self.check("model_manifests_match_contract", bool(manifests) and not outcome.get("manifest_errors"),
                       manifests=len(manifests), errors=outcome.get("manifest_errors"),
                       riskcredit=[rc_manifest.get("approval_status"), rc_manifest.get("risk_tier"), rc_manifest.get("horizon_months")])
            audit = outcome["audit"]
            self.check("registry_audit_chain_has_rollback", any(e["event"] == "rolled_back" for e in audit), entries=len(audit))
        plots = sorted(p.name for p in plots_dir.glob("*.png")) if plots_dir.exists() else []
        self.check("shap_plots_rendered", len(plots) >= 6, plots=plots)
        public_rows = public_results(results)
        public_text = json.dumps(public_rows, ensure_ascii=False)
        leaks = privacy_findings(public_text)
        self.check("public_outputs_pass_privacy_scan", not leaks, findings=leaks)
        statuses = {row["status"] for row in results}
        hard = [c for c in self.checks if c["status"] == "FAIL"]
        status = "FAIL" if hard else "PASS_WITH_FINDINGS" if statuses - {"PASS"} else "PASS"
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain"))
        record = {"run_id": self.run_id, "started_utc": started, "finished_utc": utc(), "source_commit": commit,
                  "worktree_dirty": dirty, "status": status, "real_cloud_spend_brl": 0, "network": "socket connect disabled",
                  "scope": "offline evaluation of the public RiskCredit champion + synthetic lab-scorecard lifecycle",
                  "checks": self.checks, "results": results, "plots": plots,
                  "windows": outcome["windows"] if outcome else [],
                  "manifests": outcome.get("manifests", []) if outcome else [], "audit": outcome["audit"] if outcome else [],
                  "explainer": outcome["explainer"] if outcome else None, "uci": outcome["uci"] if outcome else None,
                  "split": outcome["split"] if outcome else None, "champion": outcome["champion"] if outcome else None}
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        data = json.dumps(record, indent=1, ensure_ascii=False, sort_keys=True, default=str).encode()
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_bytes(data)
        if results and not leaks:
            PUBLIC.mkdir(parents=True, exist_ok=True)
            public = {"run_id": self.run_id, "status": status, "source_commit": commit, "finished_utc": record["finished_utc"],
                      "evidence_sha256": sha256(data).hexdigest(), "visibility": "PUBLIC_PORTFOLIO (synthetic + UCI public data)",
                      "checks": [{k: c[k] for k in ("name", "status")} for c in self.checks], "scenarios": public_rows}
            (PUBLIC / "SCENARIO_RESULTS.json").write_text(json.dumps(public, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            (PUBLIC / "MODEL_HEALTH_REPORT.md").write_text(health_report(record), encoding="utf-8")
            figures = PUBLIC / "figures"
            figures.mkdir(exist_ok=True)
            for name in plots:
                shutil.copyfile(plots_dir / name, figures / name)
        return {"run_id": self.run_id, "status": status, "artifact": path.relative_to(ROOT).as_posix(),
                "sha256": sha256(data).hexdigest(), "passed": sum(c["status"] == "PASS" for c in self.checks),
                "total": len(self.checks), "scenarios": {row["id"]: row["status"] for row in results}}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shap-rows", type=int, default=1500)
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    summary = Proof(args.shap_rows).execute()
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0 if summary["status"] != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
