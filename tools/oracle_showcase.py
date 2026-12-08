"""Deploy, verify and back up the Cloud 360 showcase on the Oracle VPS, from the owner's machine.

  py -3.10 -B -m tools.oracle_showcase deploy    # export + bundle + upload + deploy.sh + Funnel + verify
  py -3.10 -B -m tools.oracle_showcase verify    # functional and security checks, writes evidence
  py -3.10 -B -m tools.oracle_showcase backup    # pulls config and backups from the VPS to an external folder

Connection settings live in _private/cloud360/oracle.json (kept out of git):
  {"host": "<tailscale ip>", "key": "C:/Users/<you>/.ssh/<key>", "public_host": "<machine>.<tailnet>.ts.net",
   "public_ip": "<public ip>", "backup_dir": "<folder synced to Google Drive>"}
The private key is only passed to ssh as a path; it is never read, printed or copied. Access goes through the
Tailscale address only. Evidence: _private/cloud360/evidence/oracle_showcase/<run_id>.json.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tarfile
import urllib.error
import urllib.request
from uuid import uuid4

from cloud360 import showcase

ROOT = showcase.ROOT
CONFIG = ROOT / "_private/cloud360/oracle.json"
EVIDENCE = ROOT / "_private/cloud360/evidence/oracle_showcase"
DEPLOY = ROOT / "deploy/oracle"
APP = "/home/ubuntu/cloud360"
CLOSED_PORTS = (8000, 6001, 6002, 111)
GIT_SSH = Path("C:/Program Files/Git/usr/bin")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config():
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    missing = [k for k in ("host", "key", "public_host") if not data.get(k)]
    if missing:
        raise SystemExit(f"{CONFIG.name} is missing {missing}")
    return data


def tool(name):
    found = shutil.which(name)
    if found:
        return found
    candidate = GIT_SSH / f"{name}.exe"
    if candidate.exists():
        return str(candidate)
    raise SystemExit(f"{name} not found")


class Remote:
    def __init__(self, cfg):
        known = Path.home() / ".ssh/known_hosts"
        self.base = ["-i", cfg["key"], "-o", "BatchMode=yes", "-o", f"UserKnownHostsFile={known.as_posix()}",
                     "-o", "ConnectTimeout=15"]
        self.target = f"ubuntu@{cfg['host']}"

    def run(self, script, data=None, timeout=600):
        result = subprocess.run([tool("ssh"), *self.base, self.target, "bash -s"], input=script.encode() if data is None
                                else data, capture_output=True, timeout=timeout)
        return result.returncode, result.stdout.decode("utf-8", "replace"), result.stderr.decode("utf-8", "replace")

    def put_tar(self, payload, dest):
        result = subprocess.run([tool("ssh"), *self.base, self.target,
                                 f"mkdir -p {dest} && rm -rf {dest}/bundle && tar -xzf - -C {dest}"],
                                input=payload, capture_output=True, timeout=600)
        if result.returncode:
            raise SystemExit("upload failed: " + result.stderr.decode("utf-8", "replace")[-400:])


class Checks:
    def __init__(self, kind):
        self.run_id = f"cloud360-oracle-{kind}-{uuid4().hex[:12]}"
        self.record = {"run_id": self.run_id, "kind": kind, "started_utc": utc(), "checks": [], "facts": {},
                       "real_cloud_spend_brl": 0}

    def add(self, name, ok, detail=""):
        self.record["checks"].append({"name": name, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:300]})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {str(detail)[:120]}", flush=True)
        return ok

    def finish(self):
        checks = self.record["checks"]
        self.record.update(finished_utc=utc(), status="PASS" if checks and all(c["status"] == "PASS" for c in checks)
                           else "FAIL", passed=sum(c["status"] == "PASS" for c in checks), total=len(checks))
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.record, indent=2, ensure_ascii=False, sort_keys=True)
        found = showcase.leaks(text)
        if found:  # never persist evidence carrying addresses of the owner's machine or secrets
            raise SystemExit(f"evidence refused, sensitive content: {found}")
        path = EVIDENCE / f"{self.run_id}.json"
        path.write_text(text, encoding="utf-8")
        print(json.dumps({"run_id": self.run_id, "status": self.record["status"], "passed": self.record["passed"],
                          "total": self.record["total"], "file": path.relative_to(ROOT).as_posix()}, indent=1))
        return self.record


def build_payload(version):
    """tar.gz with bundle/, compose.yaml, the scripts and observability files (no .env, no keys)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        def add(path, arcname, mode=None):
            info = tar.gettarinfo(str(path), arcname)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if mode is not None and info.isfile():
                info.mode = mode
            if info.isfile():
                with open(path, "rb") as handle:
                    tar.addfile(info, handle)
            else:
                tar.addfile(info)
        bundle = showcase.OUT / "bundle"
        for path in sorted(bundle.rglob("*")):
            add(path, "bundle/" + path.relative_to(bundle).as_posix())
        for name in ("compose.yaml", ".env.example"):
            add(DEPLOY / name, name, 0o644)
        for name in ("deploy.sh", "rollback.sh"):
            add(DEPLOY / name, name, 0o755)
        for path in sorted((DEPLOY / "observability").iterdir()):
            add(path, "observability/" + path.name, 0o644)
    return buffer.getvalue()


def fetch(url, method="GET", timeout=20):
    request = urllib.request.Request(url, method=method, headers={"User-Agent": "cloud360-verify"})
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def port_closed(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=4):
            return False
    except OSError:
        return True


def verify(cfg, checks=None):
    checks = checks or Checks("verify")
    remote = Remote(cfg)
    base = f"https://{cfg['public_host']}:8443"
    status, headers, body = fetch(base + "/")
    checks.add("public_https_page_200", status == 200 and b"Cloud 360" in body, f"HTTP {status}, {len(body)} bytes")
    lower = {k.lower(): v for k, v in headers.items()}
    checks.add("security_headers", all(h in lower for h in ("content-security-policy", "strict-transport-security",
                                                            "x-content-type-options", "x-frame-options")),
               sorted(h for h in lower if h.startswith(("content-security", "strict", "x-"))))
    status, _, body = fetch(base + "/api/v1/clouds")
    data = json.loads(body) if status == 200 else {}
    accounts = {a["id"]: a for v in data.get("providers", {}).values() for a in v["accounts"]}
    classes = {key: a["classification"] for key, a in accounts.items()}
    checks.record["facts"]["classifications"] = classes
    checks.add("oracle_is_the_only_active_real", classes.get("oci-vps") == "ACTIVE_REAL"
               and [k for k, v in classes.items() if v == "ACTIVE_REAL"] == ["oci-vps"], classes)
    checks.add("other_clouds_off_after_validation",
               all(classes.get(k) == "OFF_AFTER_VALIDATION" for k in ("aws-lab", "gcp-lab", "azure-lab")),
               {k: classes.get(k) for k in ("aws-lab", "gcp-lab", "azure-lab")})
    checks.add("emulators_not_shown_as_real", all(classes.get(k) != "ACTIVE_REAL" for k in
                                                   ("aws-floci", "gcp-local", "azure-local")))
    checks.add("deployment_is_showcase", data.get("deployment", {}).get("mode") == "showcase", data.get("deployment"))
    checks.add("legend_has_six_classes", len(data.get("legend", [])) == 6)
    for method in ("POST", "DELETE"):
        status, _, _ = fetch(base + "/api/v1/clouds", method)
        checks.add(f"visitor_{method.lower()}_refused", status == 405, f"HTTP {status}")
    status, _, _ = fetch(base + "/api/v1/clouds?account=nope")
    checks.add("unknown_account_400", status == 400, f"HTTP {status}")
    for route in ("/api/v1/overview", "/api/v1/catalog/services?q=lambda", "/api/v1/platform/topology",
                  "/api/v1/inventory?provider=aws"):
        status, _, _ = fetch(base + route)
        checks.add(f"route_200 {route}", status == 200, f"HTTP {status}")
    if cfg.get("public_ip"):
        closed = {port: port_closed(cfg["public_ip"], port) for port in CLOSED_PORTS}
        checks.add("admin_ports_closed_on_public_ip", all(closed.values()), closed)
        checks.add("public_ip_has_no_showcase_8780", port_closed(cfg["public_ip"], 8780))
    script = r"""
set -u
echo "health=$(sudo -n docker inspect -f '{{.State.Health.Status}}' cloud360-showcase)"
echo "user=$(sudo -n docker inspect -f '{{.Config.User}} ro={{.HostConfig.ReadonlyRootfs}} mem={{.HostConfig.Memory}}' cloud360-showcase)"
echo "bind=$(sudo -n docker port cloud360-showcase | tr '\n' ' ')"
echo "kits=$(sudo -n docker exec cloud360-showcase sh -c 'ls /app/cloud360 | grep -cE "deploy|proof|capture" || true')"
echo "target=$(curl -s 'http://127.0.0.1:9090/api/v1/targets?scrapePool=cloud360' | python3 -c 'import json,sys;t=json.load(sys.stdin)["data"]["activeTargets"];print(t[0]["health"] if t else "none")')"
echo "rules=$(curl -s http://127.0.0.1:9090/api/v1/rules | python3 -c 'import json,sys;g=json.load(sys.stdin)["data"]["groups"];print(sum(len(x["rules"]) for x in g if x["name"]=="cloud360"))')"
echo "loki=$(curl -s -G http://127.0.0.1:3100/loki/api/v1/query_range --data-urlencode 'query=count_over_time({container=~".*cloud360-showcase"}[1h])' --data-urlencode 'limit=5' | python3 -c 'import json,sys;r=json.load(sys.stdin)["data"]["result"];print(sum(int(v[1]) for s in r for v in s["values"]))')"
echo "grafana=$(test -f /home/ubuntu/infra-observability/grafana/dashboards/cloud360-showcase.json && echo provisioned)"
echo "others=$(sudo -n docker ps --format '{{.Names}}' | grep -vc cloud360-showcase)"
echo "funnel=$(tailscale funnel status 2>/dev/null | grep -c 8443)"
"""
    code, out, err = remote.run(script)
    facts = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    checks.record["facts"]["vps"] = facts
    checks.add("container_healthy", facts.get("health") == "healthy", facts.get("health"))
    checks.add("container_hardened", facts.get("user", "").startswith("65534:65534 ro=true mem=268435456"),
               facts.get("user"))
    checks.add("published_only_on_loopback", facts.get("bind", "").strip() == "8765/tcp -> 127.0.0.1:8780",
               facts.get("bind"))
    checks.add("no_provisioning_code_in_image", facts.get("kits") == "0", facts.get("kits"))
    checks.add("prometheus_target_up", facts.get("target") == "up", facts.get("target"))
    checks.add("alert_rules_loaded", facts.get("rules") == "2", facts.get("rules"))
    checks.add("logs_in_existing_loki", int(facts.get("loki") or 0) > 0, facts.get("loki"))
    checks.add("grafana_dashboard_provisioned", facts.get("grafana") == "provisioned")
    checks.add("existing_containers_still_running", int(facts.get("others") or 0) >= 16, facts.get("others"))
    checks.add("funnel_on_8443", int(facts.get("funnel") or 0) > 0, facts.get("funnel"))
    return checks.finish()


def deploy(cfg):
    checks = Checks("deploy")
    exported = showcase.export()
    checks.add("snapshot_exported_without_leaks", not exported["unavailable"],
               f"{exported['routes']} routes, sha256 {exported['sha256'][:16]}")
    built = showcase.bundle()
    checks.record["facts"].update(snapshot_sha256=exported["sha256"], bundle_files=built["files"],
                                  git_sha=showcase.git_sha())
    checks.add("bundle_built", built["files"] > 5, f"{built['files']} files")
    version = (showcase.git_sha() or "local")[:12]
    payload = build_payload(version)
    checks.record["facts"]["payload_sha256"] = sha256(payload).hexdigest()
    remote = Remote(cfg)
    remote.put_tar(payload, APP)
    checks.add("uploaded", True, f"{len(payload)} bytes")
    env = f"CLOUD360_PUBLIC_HOST={cfg['public_host']}\nCLOUD360_VERSION={version}\n"
    code, out, err = remote.run(f"cat > {APP}/.env <<'EOF'\n{env}EOF\nchmod 600 {APP}/.env\ncd {APP} && ./deploy.sh",
                                timeout=1200)
    checks.record["facts"]["deploy_tail"] = (out + err)[-600:]
    if not checks.add("deploy_sh", code == 0, ((out + err).strip().splitlines() or [""])[-1]):
        return checks.finish()
    code, out, err = remote.run("sudo -n tailscale funnel --bg --https=8443 http://127.0.0.1:8780 >/dev/null && "
                                "tailscale funnel status")
    checks.add("funnel_enabled", code == 0 and "8443" in out, (out + err).strip()[-200:])
    checks.finish()
    return verify(cfg)


def backup(cfg):
    checks = Checks("backup")
    dest = Path(cfg.get("backup_dir") or ROOT.parents[1] / "Backups/cloud360-oracle")
    dest.mkdir(parents=True, exist_ok=True)
    remote = Remote(cfg)
    script = ("cd /home/ubuntu && tar -czf - cloud360 infra-observability/prometheus/prometheus.yml "
              "infra-observability/prometheus/rules/cloud360.yml "
              "infra-observability/grafana/dashboards/cloud360-showcase.json 2>/dev/null")
    result = subprocess.run([tool("ssh"), *remote.base, remote.target, script], capture_output=True, timeout=600)
    data = result.stdout
    checks.add("archive_received", result.returncode == 0 and len(data) > 1024, f"{len(data)} bytes")
    names = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz").getnames() if data else []
    checks.add("archive_has_compose_and_config", any(n.endswith("cloud360/compose.yaml") for n in names)
               and any(n.endswith("prometheus.yml") for n in names), f"{len(names)} entries")
    checks.add("archive_has_no_private_key", not any(n.endswith((".key", ".pem", "id_rsa", "id_ed25519"))
                                                     for n in names))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = dest / f"cloud360-oracle-{stamp}.tar.gz"
    target.write_bytes(data)
    digest = sha256(data).hexdigest()
    (dest / f"cloud360-oracle-{stamp}.tar.gz.sha256").write_text(f"{digest}  {target.name}\n", encoding="utf-8")
    checks.add("written_and_hash_matches", sha256(target.read_bytes()).hexdigest() == digest, digest[:16])
    checks.record["facts"].update(archive=target.name, sha256=digest, entries=len(names),
                                  destination="external folder synced to Google Drive (outside the repo and the VPS)")
    return checks.finish()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("deploy", "verify", "backup"))
    args = parser.parse_args(argv)
    cfg = config()
    result = {"deploy": deploy, "verify": verify, "backup": backup}[args.command](cfg)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
