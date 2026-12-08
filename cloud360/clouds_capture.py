"""Capture the live clouds while they are up: dashboard screenshots plus a read-only inventory per real cloud.

  py -3.10 -B -m cloud360.clouds_capture [--aws-profile argus-lab] [--gcp-project cloud360-lab]

Run it after `--action up` of the deploy proofs and before `--action down`. It starts its own loopback dashboard,
screenshots the Nuvens section (desktop and mobile) and the whole page, and records what each real cloud reports
about the stack with describe/list calls only (nothing is created, changed or deleted). Account numbers, GUIDs and
e-mails are masked before anything is written. Evidence: _private/cloud360/evidence/clouds_live/<run_id>/.
"""

import argparse
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import re
import subprocess
from threading import Thread
from uuid import uuid4

from cloud360 import clouds, dashboard
from cloud360.deploy_common import ROOT, clean_env, utc

EVIDENCE = ROOT / "_private/cloud360/evidence/clouds_live"
VIEWPORTS = {"desktop": {"width": 1280, "height": 900}, "mobile": {"width": 390, "height": 844}}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def scrub(value):
    value = clouds.mask(value)
    if isinstance(value, str):
        return EMAIL.sub("<email>", value)
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    return value


def run_json(*args):
    result = subprocess.run(list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=180,
                            env=clean_env({"AZURE_CORE_COLLECT_TELEMETRY": "false"}))
    if result.returncode:
        return {"error": EMAIL.sub("<email>", (result.stderr or "")[-300:])}
    try:
        return json.loads(result.stdout or "null")
    except ValueError:
        return {"text": result.stdout.strip()[:300]}


def aws_inventory(profile):
    import boto3

    session = boto3.session.Session(profile_name=profile, region_name="us-east-1")
    name = "argus-platform-cloud360"
    fn = session.client("lambda").get_function_configuration(FunctionName=f"{name}-score")
    apis = [a for a in session.client("apigatewayv2").get_apis()["Items"] if a["Name"] == f"{name}-api"]
    stage = session.client("apigatewayv2").get_stage(ApiId=apis[0]["ApiId"], StageName="$default") if apis else {}
    logs = session.client("logs").describe_log_groups(logGroupNamePrefix=f"/aws/lambda/{name}-score")["logGroups"]
    return {"lambda": {k: fn.get(k) for k in ("FunctionName", "Runtime", "Architectures", "MemorySize", "Timeout",
                                              "State", "LastUpdateStatus", "PackageType")},
            "http_api": [{"name": a["Name"], "protocol": a["ProtocolType"], "tags": a.get("Tags")} for a in apis],
            "stage_throttling": (stage.get("DefaultRouteSettings") or {}),
            "log_groups": [{"name": g["logGroupName"], "retention_days": g.get("retentionInDays")} for g in logs]}


def gcp_inventory(project):
    from cloud360.gcp_deploy_proof import REGION, REPOSITORY, SERVICE, gcloud_path

    g = gcloud_path()
    service = run_json(g, "run", "services", "describe", SERVICE, "--region", REGION, "--project", project,
                       "--format", "json")
    policy = run_json(g, "run", "services", "get-iam-policy", SERVICE, "--region", REGION, "--project", project,
                      "--format", "json")
    repo = run_json(g, "artifacts", "repositories", "describe", REPOSITORY, "--location", REGION, "--project", project,
                    "--format", "json")
    template = ((service.get("spec") or {}).get("template") or {}) if isinstance(service, dict) else {}
    annotations = (template.get("metadata") or {}).get("annotations") or {}
    members = sorted({m for b in (policy.get("bindings") or []) for m in b.get("members", [])}) if isinstance(policy, dict) else []
    return {"service": {"name": SERVICE, "region": REGION,
                        "ready": [c.get("status") for c in (service.get("status") or {}).get("conditions", [])
                                  if c.get("type") == "Ready"] if isinstance(service, dict) else None,
                        "min_instances": annotations.get("autoscaling.knative.dev/minScale", "0"),
                        "max_instances": annotations.get("autoscaling.knative.dev/maxScale"),
                        "timeout_s": (template.get("spec") or {}).get("timeoutSeconds"),
                        "concurrency": (template.get("spec") or {}).get("containerConcurrency"),
                        "labels": (service.get("metadata") or {}).get("labels") if isinstance(service, dict) else None},
            "public_access": any(m in ("allUsers", "allAuthenticatedUsers") for m in members),
            "invoker_member_kinds": sorted({m.split(":")[0] for m in members}),
            "registry": {"format": repo.get("format"), "size_mb": round(int(repo.get("sizeBytes", 0)) / 1048576, 1)}
            if isinstance(repo, dict) and "error" not in repo else repo}


def azure_inventory():
    from cloud360.azure_deploy_proof import GROUP, az_path

    az = az_path()
    resources = run_json(az, "resource", "list", "--resource-group", GROUP, "-o", "json", "--only-show-errors")
    apps = run_json(az, "functionapp", "list", "--resource-group", GROUP, "-o", "json", "--only-show-errors")
    group = run_json(az, "group", "show", "--name", GROUP, "-o", "json", "--only-show-errors")
    return {"resource_group": {"name": GROUP, "location": group.get("location"), "tags": group.get("tags")}
            if isinstance(group, dict) else group,
            "resources": [{"type": r["type"], "name_prefix": re.sub(r"[a-z0-9]{6}$", "*", r["name"])}
                          for r in resources] if isinstance(resources, list) else resources,
            "function_apps": [{"state": a.get("state"), "kind": a.get("kind"), "https_only": a.get("httpsOnly"),
                               "sku": (a.get("sku") or a.get("siteConfig", {}).get("linuxFxVersion"))}
                              for a in apps] if isinstance(apps, list) else apps}


def screenshots(folder, run_id):
    from playwright.sync_api import sync_playwright

    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
    server.allowed_hosts = set()
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    shots = {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for name, viewport in VIEWPORTS.items():
                page = browser.new_page(viewport=viewport)
                page.goto(url, wait_until="networkidle")
                page.wait_for_selector("#clouds-providers .cloud-slot", timeout=15000)
                section = folder / f"{run_id}-nuvens-{name}.png"
                page.locator("#nuvens").screenshot(path=str(section))
                shots[f"nuvens_{name}"] = section
                if name == "desktop":
                    full = folder / f"{run_id}-full-{name}.png"
                    page.screenshot(path=str(full), full_page=True)
                    shots["full_desktop"] = full
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return {key: {"file": path.relative_to(ROOT).as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()}
            for key, path in shots.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--aws-profile", default="argus-lab")
    parser.add_argument("--gcp-project", default="cloud360-lab")
    args = parser.parse_args(argv)
    run_id = f"cloud360-clouds-live-{uuid4().hex[:12]}"
    folder = EVIDENCE / run_id
    folder.mkdir(parents=True, exist_ok=True)
    view = clouds.view()
    record = {"run_id": run_id, "utc": utc(), "scope": "read-only capture of the live stacks before teardown",
              "summary": view["summary"],
              "stacks": {f"{p}:{a['id']}": {"state": a["state"], "service": (a["live"] or {}).get("service"),
                                           "region": (a["live"] or {}).get("region"),
                                           "latency_ms": (a["live"] or {}).get("latency_ms"),
                                           "run_id": (a["live"] or {}).get("run_id")}
                         for p, v in view["providers"].items() for a in v["accounts"]},
              "inventory": {}, "screenshots": {}}
    for key, collect in (("aws", lambda: aws_inventory(args.aws_profile)), ("gcp", lambda: gcp_inventory(args.gcp_project)),
                         ("azure", azure_inventory)):
        try:
            record["inventory"][key] = scrub(collect())
        except Exception as error:  # a cloud that is down or unreachable is recorded, not fatal
            record["inventory"][key] = {"error": f"{type(error).__name__}: {EMAIL.sub('<email>', str(error))[:200]}"}
    record["screenshots"] = screenshots(folder, run_id)
    data = json.dumps(scrub(record), indent=2, ensure_ascii=False, sort_keys=True).encode()
    (folder / f"{run_id}.json").write_bytes(data)
    print(json.dumps({"run_id": run_id, "summary": view["summary"], "files": sorted(record["screenshots"]),
                      "inventory_errors": [k for k, v in record["inventory"].items() if "error" in v]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
