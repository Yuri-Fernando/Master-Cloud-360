"""Governance of the lab lakehouse through Argus' own code at its pin (reuse, not duplication).

- Unity Catalog: Argus ``UnityCatalogProvider`` driven by a MOCK client with the databricks-sdk shape
  (catalogs/schemas/tables.list). The metadata it serves is REAL: schemas, counts, versions and TBLPROPERTIES
  exported from the local Delta tables (jobs/catalog_export.py). Label: MOCK CLIENT, REAL LOCAL METADATA.
- Metadata policy: Argus ``CatalogService.validate`` (owner, steward, classification, retention...).
- Lineage: Argus ``LineageGraph`` from OpenLineage-shaped events emitted for the medallion jobs.
- Grants: UC privilege model evaluated offline from governance/uc_grants.yaml (least privilege), plus a
  negative fixture that must fail. Nothing is applied to any workspace.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import yaml

ROOT = Path(__file__).resolve().parents[2]
GOV = Path(__file__).with_name("governance")
ARGUS_PATHS = ["governance"]


def argus_export(dest: Path) -> dict:
    """Read-only snapshot of Argus' governance package at the pinned commit (git archive)."""
    manifest = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))
    entry = manifest["repos"]["argus"]
    from tools import repo_pins
    folder, pin = repo_pins.resolve(entry), entry["ref"]
    if folder is None:
        raise RuntimeError("Argus worktree not found locally: governance reuse unavailable")
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    tar = subprocess.run(["git", "-C", str(folder), "archive", "--format=tar", pin, *ARGUS_PATHS], capture_output=True, timeout=120, check=True)
    (dest / "a.tar").write_bytes(tar.stdout)
    shutil.unpack_archive(dest / "a.tar", dest, "tar")
    (dest / "a.tar").unlink()
    return {"repo": "ArgusAI", "pin": pin, "paths": ARGUS_PATHS}


def metadata_json(work: Path) -> Path:
    meta = yaml.safe_load((GOV / "catalog_metadata.yaml").read_text(encoding="utf-8"))
    target = work / "governance" / "catalog_metadata.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(meta), encoding="utf-8")
    return target


class MockUnityClient:
    """databricks-sdk WorkspaceClient shape, serving facts exported from the local Delta lake."""

    def __init__(self, catalog: str, exported: dict, metadata: dict, deny_schemas: tuple[str, ...] = ()):
        self.catalog, self.deny = catalog, deny_schemas
        by_schema: dict[str, list] = {}
        for full, facts in exported["tables"].items():
            schema, name = full.split(".")
            m = metadata["tables"][full]
            by_schema.setdefault(schema, []).append(SimpleNamespace(
                full_name=f"{catalog}.{schema}.{name}", name=name, comment=m.get("comment", ""),
                owner=m.get("technical_owner"), properties=facts["properties"], updated_at=facts["last_commit_ms"],
                columns=[SimpleNamespace(name=c, type_text=t) for c, t in facts["columns"]]))
        self.catalogs = SimpleNamespace(list=lambda: [SimpleNamespace(name=catalog)])
        self.schemas = SimpleNamespace(list=lambda catalog_name: [SimpleNamespace(name=s) for s in [*by_schema, "information_schema"]])

        def tables_list(catalog_name, schema_name):
            if schema_name in self.deny:
                raise PermissionError(f"PERMISSION_DENIED on {schema_name}")
            return iter(by_schema.get(schema_name, []))

        self.tables = SimpleNamespace(list=tables_list)


def check_grants(spec: dict, classifications: dict[str, str]) -> dict:
    """Evaluate UC grants against least-privilege rules. ``classifications``: object -> classification."""
    violations = []
    grants = spec["grants"]
    kinds = {p: v["kind"] for p, v in spec["principals"].items()}

    def has(principal, on, privilege):
        return any(g["principal"] == principal and g["securable"] == on and privilege in g["privileges"] for g in grants)

    for g in grants:
        kind = kinds.get(g["principal"])
        target = g["securable"].split(":", 1)[1]
        if "ALL PRIVILEGES" in g["privileges"] and kind == "group":
            violations.append(("no_all_privileges_to_groups", g))
        if "MODIFY" in g["privileges"] and g["principal"] != "de-pipeline-sp":
            violations.append(("only_pipeline_modifies", g))
        parts = target.split(".")
        if len(parts) >= 2 and parts[1] == "bronze" and g["principal"] != "de-pipeline-sp" and set(g["privileges"]) & {"SELECT", "MODIFY"}:
            violations.append(("no_bronze_read_outside_pipeline", g))
        if g["securable"].startswith("table:") and g["principal"] == "risk-analysts" and "SELECT" in g["privileges"] \
                and classifications.get(".".join(parts[1:])) == "restricted":
            violations.append(("analysts_never_read_restricted_tables_directly", g))
        if g["securable"].startswith(("table:", "view:")) and "SELECT" in g["privileges"]:
            cat, schema = parts[0], parts[1]
            if not (has(g["principal"], f"catalog:{cat}", "USE CATALOG") and has(g["principal"], f"schema:{cat}.{schema}", "USE SCHEMA")):
                violations.append(("reachability_requires_use_catalog_and_schema", g))
    return {"grants": len(grants), "violations": [{"rule": r, "grant": g} for r, g in violations], "ok": not violations}


def lineage_events(run_id: str) -> list[dict]:
    def ev(job, ins, outs):
        return {"eventType": "COMPLETE", "job": {"namespace": "cloud360-de-lab", "name": job}, "run": {"runId": run_id},
                "inputs": [{"namespace": "local", "name": n} for n in ins], "outputs": [{"namespace": "local", "name": n} for n in outs]}
    return [ev("adf.CopyApplicationsRest", ["rest:/v1/applications"], ["landing.applications"]),
            ev("medallion.bronze", ["landing.applications", "src.statements", "src.payments_cdc", "src.outcomes"],
               ["bronze.applications", "bronze.statements", "bronze.payments_cdc", "bronze.outcomes"]),
            ev("medallion.silver_applications", ["bronze.applications"], ["silver.applications", "silver.applications_quarantine"]),
            ev("medallion.silver_statements", ["bronze.statements"], ["silver.statements"]),
            ev("medallion.silver_payments", ["bronze.payments_cdc"], ["silver.payments"]),
            ev("medallion.gold", ["silver.applications", "silver.statements", "silver.payments", "bronze.outcomes"],
               ["gold.credit_features", "gold.credit_monitoring_monthly"]),
            ev("credit_bridge.score", ["gold.credit_features"], ["serving.credit_decisions", "monitoring.credit_windows"])]


def govern(work: Path, exported: dict, staging: Path) -> dict:
    pin = argus_export(staging / "argus-governance")
    sys.path.insert(0, str(staging / "argus-governance"))
    try:
        from governance.control_plane.catalog.service import CatalogService
        from governance.control_plane.catalog.unity import UnityCatalogProvider
        from governance.control_plane.lineage.graph import LineageGraph
    finally:
        sys.path.pop(0)
    meta = yaml.safe_load((GOV / "catalog_metadata.yaml").read_text(encoding="utf-8"))
    provider = UnityCatalogProvider(catalog=meta["catalog"], client=MockUnityClient(meta["catalog"], exported, meta))
    assets = provider.list_assets()
    issues = {a.asset_id: [i.code for i in CatalogService.validate(a)] for a in assets}
    denied = UnityCatalogProvider(catalog=meta["catalog"], client=MockUnityClient(meta["catalog"], exported, meta, deny_schemas=("bronze",)))
    denied_assets = denied.list_assets()
    from dataclasses import replace  # register catalog assets under the lineage ids (schema.table) so alerts know owners
    graph = LineageGraph().add_openlineage_events(lineage_events("lab-run")).add_assets(
        [replace(a, asset_id=a.asset_id.split(".", 1)[1]) for a in assets])
    classifications = {k: v["classification"] for k, v in meta["tables"].items()}
    spec = yaml.safe_load((GOV / "uc_grants.yaml").read_text(encoding="utf-8"))
    bad = copy.deepcopy(spec)
    bad["grants"] += [{"principal": "risk-analysts", "securable": "table:cloud360_dev.gold.credit_features", "privileges": ["SELECT"]},
                      {"principal": "ml-engineers", "securable": "schema:cloud360_dev.bronze", "privileges": ["USE SCHEMA", "SELECT"]},
                      {"principal": "platform-admins", "securable": "catalog:cloud360_dev", "privileges": ["ALL PRIVILEGES"]}]
    good_eval, bad_eval = check_grants(spec, classifications), check_grants(bad, classifications)
    out = {
        "argus": pin, "label": "Argus UnityCatalogProvider + MOCK client (SDK shape) over REAL local Delta metadata",
        "assets": [{"asset_id": a.asset_id, "classification": a.classification.value if a.classification else None,
                    "data_owner": a.data_owner, "data_steward": a.data_steward, "columns": len(a.columns),
                    "last_updated": a.last_updated} for a in assets],
        "metadata_issues": {k: v for k, v in issues.items() if v},
        "permission_denied_drill": {"assets_visible": len(denied_assets), "warnings": denied.last_warnings},
        "lineage": {"upstream_of_gold": sorted(graph.upstream("gold.credit_features")),
                    "downstream_of_silver_statements": sorted(graph.downstream("silver.statements")),
                    "alert_propagation_from_bronze_payments": graph.propagate_alert("bronze.payments_cdc")},
        "grants": good_eval, "grants_negative_fixture": {"violations": sorted({v["rule"] for v in bad_eval["violations"]}), "ok": bad_eval["ok"]},
        "masking": exported.get("masking")}
    out["checks"] = {
        "all_tables_listed": len(assets) == len(meta["tables"]),
        "steward_gap_reported": "NO_STEWARD" in issues.get(f"{meta['catalog']}.bronze.payments_cdc", []),
        "permission_denied_is_warning_not_silence": len(denied.last_warnings) == 1 and len(denied_assets) < len(assets),
        "gold_lineage_reaches_rest_source": "rest:/v1/applications" in graph.upstream("gold.credit_features"),
        "grants_least_privilege": good_eval["ok"],
        "negative_fixture_caught": not bad_eval["ok"] and len({v["rule"] for v in bad_eval["violations"]}) >= 3,
        "masking_hides_identifier": exported.get("masking", {}).get("raw_identifier_exposed") is False,
        "alert_reaches_gold_owner": graph.propagate_alert("bronze.payments_cdc")["notify"].get("gold.credit_features", {}).get("data_owner") == "credit-risk-team"}
    out["ok"] = all(out["checks"].values())
    return out
