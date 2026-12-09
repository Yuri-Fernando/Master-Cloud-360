"""Browser proof for the Command Center sections (desktop and mobile) on loopback.

  py -3.10 -B -m cloud360.dashboard_ui_proof

Starts the read-only dashboard on an ephemeral loopback port, opens it in headless
Chromium (Playwright), waits for every section to render from the local API and checks
console errors, failed requests and horizontal overflow on a phone-sized viewport.
Screenshots and the report go to the private evidence folder.
"""

from datetime import datetime, timezone
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
from threading import Thread
from uuid import uuid4

from cloud360 import dashboard

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "_private/cloud360/evidence/pr16"
VIEWPORTS = {"desktop": {"width": 1280, "height": 900}, "mobile": {"width": 390, "height": 844}}
SECTIONS = {
    "cloud_slots": "#clouds-providers .cloud-slot",
    "catalog_rows": "#services tr",
    "coverage_provider_rows": "#coverage-providers tr",
    "coverage_unproven_rows": "#coverage-unproven tr",
    "platform_rows": "#platform-rows tr",
    "observability_checks": "#obs-checks li",
    "aiops_rows": "#aiops-rows tr",
    "aiops_study_rows": "#aiops-study-rows tr",
    "loadbalancer_rows": "#lb-rows tr",
    "tenant_rows": "#tenants-rows tr",
    "mlops_rows": "#mlops-rows tr",
    "rag_rows": "#rag-rows tr",
    "chaos_rows": "#chaos-rows tr",
    "finops_rows": "#finops-rows tr",
    "bi_rows": "#bi-rows tr",
    "market_rows": "#mercado-rows tr",
    "credit_risk_rows": "#credito-rows tr",
    "credit_risk_windows": "#credito-windows tr",
    "k8s_rows": "#kubernetes-rows tr",
    "topology_nodes": "#topology-graph .node",
    "image_rows": "#images-rows tr",
    "storage_meters": "#storage-disks .meter",
}


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def inspect(page, url):
    errors, failed = [], []
    page.on("console", lambda message: errors.append(message.text[:200]) if message.type == "error" else None)
    page.on("pageerror", lambda error: errors.append(str(error)[:200]))
    page.on("requestfailed", lambda request: failed.append(request.url[-80:]))
    page.goto(url, wait_until="networkidle")
    counts = {}
    for name, selector in SECTIONS.items():
        try:
            page.wait_for_selector(selector, timeout=10000)
        except Exception:  # Playwright timeout: the section stayed empty
            pass
        counts[name] = page.locator(selector).count()
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    return counts, errors, failed, overflow


def run():
    from playwright.sync_api import sync_playwright

    run_id = f"cloud360-pr16-ui-{uuid4().hex[:12]}"
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
    server.allowed_hosts = set()
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    checks, facts = [], {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for name, viewport in VIEWPORTS.items():
                page = browser.new_page(viewport=viewport)
                counts, errors, failed, overflow = inspect(page, url)
                shot = EVIDENCE / f"{run_id}-{name}.png"
                page.screenshot(path=str(shot), full_page=True)
                facts[name] = {"counts": counts, "console_errors": errors, "failed_requests": failed,
                               "horizontal_overflow_px": overflow, "screenshot": shot.relative_to(ROOT).as_posix(),
                               "screenshot_sha256": sha256(shot.read_bytes()).hexdigest()}
                checks.append({"name": f"{name}_sections_rendered",
                               "status": "PASS" if all(counts.values()) else "FAIL", "counts": counts})
                checks.append({"name": f"{name}_no_console_or_request_errors",
                               "status": "PASS" if not errors and not failed else "FAIL"})
                checks.append({"name": f"{name}_no_horizontal_overflow", "status": "PASS" if overflow <= 1 else "FAIL",
                               "overflow_px": overflow})
                page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain", "--", "cloud360"], cwd=ROOT, capture_output=True,
                                text=True).stdout.strip())
    status = "PASS" if all(row["status"] == "PASS" for row in checks) else "FAIL"
    record = {"run_id": run_id, "status": status, "utc": utc(), "source_commit": commit, "worktree_dirty": dirty,
              "scope": "loopback dashboard, headless Chromium, local evidence only", "real_cloud_spend_brl": 0,
              "checks": checks, "facts": facts}
    data = json.dumps(record, indent=2, sort_keys=True).encode()
    path = EVIDENCE / f"{run_id}.json"
    path.write_bytes(data)
    print(json.dumps({"status": status, "artifact": path.relative_to(ROOT).as_posix(), "sha256": sha256(data).hexdigest(),
                      "checks": [(row["name"], row["status"]) for row in checks]}, indent=2))
    return record


if __name__ == "__main__":
    raise SystemExit(0 if run()["status"] == "PASS" else 1)
