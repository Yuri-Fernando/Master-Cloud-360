"""Public, read-only showcase of the Cloud 360 dashboard: the permanent deployment on the Oracle VPS.

  py -3.10 -B -m cloud360.showcase export   # owner machine: freeze every API answer into a reviewed snapshot
  py -3.10 -B -m cloud360.showcase bundle   # owner machine: snapshot + only the modules the server imports
  python -m cloud360.showcase serve         # inside the container on the VPS

The showcase never reads evidence, credentials or cloud CLIs. It serves the same page and the same API
routes as the local dashboard, but every answer comes from a snapshot exported on the owner's machine and
checked for secrets, e-mails, unmasked account ids/GUIDs and local paths before it can be bundled. The
provisioning kits are not in the bundle, so no visitor can create or destroy anything: the server only
answers GET/HEAD. The one live fact is the Oracle slot itself, written at startup by the process that is
serving the page, so "Infraestrutura real ativa" is true for exactly as long as the page answers.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http import HTTPStatus
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from cloud360 import clouds, dashboard

ROOT = clouds.ROOT
SCHEMA = 1
OUT = ROOT / "_private/cloud360/showcase"
ACCOUNTS = ROOT / "cloud360/cloud_accounts.showcase.json"
SKIPPED = {"/api/v1/clouds", "/api/v1/catalog/services", "/api/v1/inventory"}
NOT_IN_SHOWCASE = {"/api/v1/platform/storage"}  # disks of the owner's workstation: private, not a cloud fact
UNAVAILABLE = {"__unavailable": True}
LEAKS = {
    "secret_value": re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[0-9A-Za-z]{30,}"
                               r"|xox[abprs]-[0-9A-Za-z-]{10,}|AIza[0-9A-Za-z_-]{35}|sk-[A-Za-z0-9_-]{20,}"
                               r"|sbp_[0-9a-f]{20,}|GOCSPX-|whsec_|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "account_id": re.compile(r"(?<![0-9A-Za-z*])[0-9]{12}(?![0-9A-Za-z])"),
    "guid": re.compile(r"(?<![*-])[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
    "local_path": re.compile(r"[A-Za-z]:\\\\(?:Users|Outros)|C:/Users|Yuri_|Meu computador", re.I),
}


def leaks(text):
    """Kinds of sensitive content found in a serialized snapshot (empty list means clean)."""
    return sorted(kind for kind, pattern in LEAKS.items() if pattern.search(text))


def git_sha():
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=20)
        return result.stdout.strip()[:40] or None
    except OSError:
        return None


def _answer(path):
    if path in NOT_IN_SHOWCASE:
        return {"state": "NOT_IN_SHOWCASE", "note": "Dado da estação do dono; fica fora da vitrine pública."}
    try:
        return dashboard.api_view(path, "")
    except (OSError, KeyError, TypeError, ValueError):
        return UNAVAILABLE


def oracle_proof(evidence=ROOT / "_private/cloud360/evidence/oracle_showcase"):
    """Newest verification of the Oracle deployment, in the latest_proofs shape (empty before the first one)."""
    runs = []
    for path in Path(evidence).glob("cloud360-oracle-verify-*.json") if Path(evidence).is_dir() else ():
        try:
            runs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    if not runs:
        return {}
    run = max(runs, key=lambda r: str(r.get("finished_utc", "")))
    return {"oci-oci": {"run_id": run.get("run_id"), "status": run.get("status"), "action": "verify",
                        "finished_utc": run.get("finished_utc"), "passed": run.get("passed"),
                        "total": run.get("total"), "spend_brl": 0}}


def export(out=OUT, now=None):
    """Freeze every API answer of the local dashboard into a snapshot; refuse to write it if anything leaks."""
    now = now or datetime.now(timezone.utc)
    index = dashboard.catalog.read_json(dashboard.INDEX)
    snapshot = {
        "schema": SCHEMA, "generated_utc": now.isoformat(timespec="seconds"), "git_sha": git_sha(),
        "routes": {path: _answer(path) for path in dashboard.API_ROUTES if path not in SKIPPED},
        "catalog_state": list(dashboard.catalog_view(index)),
        "inventory": {stage: {provider or "all": dashboard.inventory_view(index, provider, stage)
                              for provider in (None, *dashboard.catalog.PROVIDERS)} for stage in dashboard.STAGES},
        "proofs": {**clouds.latest_proofs(), **oracle_proof()},
    }
    text = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
    found = leaks(text)
    if found:
        raise ValueError(f"snapshot refused, sensitive content found: {found}")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    (out / "snapshot.json").write_bytes(data)
    return {"file": (out / "snapshot.json").as_posix(), "sha256": sha256(data).hexdigest(), "bytes": len(data),
            "routes": len(snapshot["routes"]), "unavailable": sorted(p for p, v in snapshot["routes"].items()
                                                                       if v == UNAVAILABLE)}


def import_closure():
    """Repository source files the showcase server imports, computed by importing it in a clean interpreter."""
    code = ("import json, os, sys; sys.path.insert(0, '.'); import cloud360.showcase; "
            "root = os.path.normcase(os.path.abspath('.')) + os.sep; "
            "print(json.dumps(sorted(os.path.abspath(m.__file__)[len(root):] for m in list(sys.modules.values()) "
            "if getattr(m, '__file__', None) and os.path.normcase(os.path.abspath(m.__file__)).startswith(root))))")
    result = subprocess.run([sys.executable, "-S", "-B", "-c", code], cwd=ROOT, capture_output=True, timeout=60,
                            check=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    files = [Path(name) for name in json.loads(result.stdout.decode("utf-8"))]
    banned = [f for f in files if re.search(r"deploy|proof|capture|iac|serverless|tests", f.as_posix())]
    if banned:
        raise ValueError(f"provisioning or test code would enter the bundle: {banned}")
    return files


def bundle(out=OUT / "bundle", snapshot=OUT / "snapshot.json"):
    """Build the container context: Dockerfile, the import closure, the page, the accounts and the snapshot."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    files = [*import_closure(), *[p.relative_to(ROOT) for p in sorted((ROOT / "cloud360/web").iterdir())],
             ACCOUNTS.relative_to(ROOT)]
    for relative in files:
        (out / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, out / relative)
    data = Path(snapshot).read_bytes()
    found = leaks(data.decode("utf-8"))
    if found:
        raise ValueError(f"snapshot refused, sensitive content found: {found}")
    (out / "snapshot").mkdir()
    (out / "snapshot/snapshot.json").write_bytes(data)
    shutil.copy2(ROOT / "deploy/oracle/Dockerfile", out / "Dockerfile")
    manifest = {relative.as_posix(): sha256((out / relative).read_bytes()).hexdigest()
                for relative in [*files, Path("snapshot/snapshot.json"), Path("Dockerfile")]}
    (out / "MANIFEST.json").write_text(json.dumps({"git_sha": git_sha(), "files": manifest}, indent=1, sort_keys=True),
                                       encoding="utf-8")
    return {"dir": out.as_posix(), "files": len(manifest), "snapshot_sha256": manifest["snapshot/snapshot.json"]}


def oracle_live(started, region, public_url, version):
    """The live status of the Oracle slot, in the same contract the deploy proofs use."""
    return {"provider": "oci", "target": "oci", "service": "Painel Cloud 360 · vitrine pública somente leitura",
            "region": region, "status": "running", "since_utc": started.isoformat(timespec="seconds"),
            "expires_at": clouds.PERMANENT, "run_id": f"cloud360-showcase-oci-{version}",
            "endpoint": public_url, "resources": ["contêiner cloud360-showcase (ARM64, Always Free)",
                                                  "job cloud360 no Prometheus já existente",
                                                  "logs pelo Alloy e Loki já existentes",
                                                  "Tailscale Funnel na porta 8443 (HTTPS)"],
            "teardown": "Só o dono, pela rede privada: docker compose -p cloud360 down"}


class ShowcaseHandler(dashboard.DashboardHandler):
    snapshot, live_dir, deployment = {}, None, {}
    extra_headers = (("Strict-Transport-Security", "max-age=31536000"), ("X-Frame-Options", "DENY"),
                     ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"))

    def host_allowed(self):
        values = self.headers.get_all("Host") or []
        return len(values) == 1 and values[0].lower() in self.server.allowed_hosts

    def log_message(self, fmt, *args):  # no client address, no headers: only method, status and route
        args = tuple(int(a) if isinstance(a, int) else a for a in args)
        sys.stderr.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {fmt % args} "
                         f"route={getattr(self, 'metric_route', 'other')}\n")

    def api(self, path, query):
        snap = self.snapshot
        if path == "/api/v1/clouds":
            account = dashboard.query_values(query, {"account"}).get("account")
            return clouds.view(account, accounts_path=ACCOUNTS, live=self.live_dir, evidence=Path(os.devnull),
                               proofs=snap["proofs"], deployment=self.deployment)
        if path == "/api/v1/catalog/services":
            return dashboard.services_view(None, query, tuple(snap["catalog_state"]))
        if path == "/api/v1/inventory":
            values = dashboard.query_values(query, {"stage", "provider"})
            stage = values.get("stage", "visible")
            if stage not in dashboard.STAGES:
                raise ValueError("invalid stage")
            return snap["inventory"][stage][dashboard.select_provider(values) or "all"]
        dashboard.query_values(query, set())
        answer = snap["routes"][path]
        if answer == UNAVAILABLE:
            raise OSError("evidence unavailable in the snapshot")
        return answer


def serve(snapshot, port, live_dir, hosts, region, public_url):
    data = json.loads(Path(snapshot).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SystemExit("unexpected snapshot schema")
    started = datetime.now(timezone.utc)
    live_dir = Path(live_dir)
    live_dir.mkdir(parents=True, exist_ok=True)
    version = (data.get("git_sha") or "local")[:12]
    (live_dir / "oci-oci.json").write_text(json.dumps(oracle_live(started, region, public_url, version)),
                                           encoding="utf-8")
    ShowcaseHandler.snapshot, ShowcaseHandler.live_dir = data, live_dir
    ShowcaseHandler.deployment = {"mode": "showcase", "label": "Vitrine pública na VPS Oracle (somente leitura)",
                                  "snapshot_utc": data["generated_utc"], "git_sha": version,
                                  "note": "Os dados das outras nuvens são o retrato das provas, congelado em "
                                          f"{data['generated_utc'][:10]}. Visitantes não sobem nem derrubam nada."}
    with ThreadingHTTPServer(("0.0.0.0", port), ShowcaseHandler) as server:
        server.allowed_hosts = {host.lower() for host in hosts}
        print(f"showcase on :{port} hosts={sorted(server.allowed_hosts)} snapshot={data['generated_utc']}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("export")
    sub.add_parser("bundle")
    run = sub.add_parser("serve")
    run.add_argument("--snapshot", default="/app/snapshot/snapshot.json")
    run.add_argument("--port", type=int, default=8765)
    run.add_argument("--live-dir", default="/run/cloud360")
    args = parser.parse_args(argv)
    if args.command == "export":
        print(json.dumps(export(), indent=1))
    elif args.command == "bundle":
        print(json.dumps(bundle(), indent=1))
    else:
        hosts = [h.strip() for h in os.environ.get("CLOUD360_ALLOWED_HOSTS", "").split(",") if h.strip()]
        if not hosts:
            parser.error("CLOUD360_ALLOWED_HOSTS must list the exact Host headers to answer")
        serve(args.snapshot, args.port, args.live_dir, hosts, os.environ.get("CLOUD360_REGION", "oracle"),
              os.environ.get("CLOUD360_PUBLIC_URL", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
