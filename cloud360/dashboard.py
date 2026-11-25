"""Serve the Cloud 360 read dashboard and its local, versioned API."""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from cloud360 import activity_gold, catalog

ROOT = catalog.ROOT
INDEX = ROOT / "docs/evidence/cloud360/index.json"
WEB = Path(__file__).with_name("web")
HOST = "127.0.0.1"
PROVIDERS = catalog.PROVIDERS
STAGES = ("before", "visible", "after")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


def catalog_view(index):
    """Return catalog provenance and the usable normalized artifact, if present."""
    state = "AWAITING_IMPORT"
    payload = None
    try:
        catalog.source("v2")
    except FileNotFoundError:
        state = "MISSING_SOURCE"
    except (OSError, ValueError, TypeError, KeyError):
        state = "INVALID_SOURCE"
    else:
        try:
            imported = catalog.read_json(catalog.REGISTRY / "catalog-v2.json")
            if imported != catalog.build("v2"):
                raise ValueError("canonical artifact differs from source")
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError):
            state = "INVALID_IMPORT"
        else:
            payload, state = imported, "READY"

    available = "CANONICAL" if payload else "UNAVAILABLE"
    if payload is None:
        try:
            digest = index["pr04"]["catalog"]["preview_sha256"]
            payload = catalog.read_json(catalog.REGISTRY / "preview-v1.json", digest)
            available = "HISTORICAL_PREVIEW"
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return {
        "state": available, "v2_state": state, "source_version": payload["source_version"] if payload else None,
        "source_sha256": payload["source_sha256"] if payload else None,
        "services": len(payload["services"]) if payload else None,
        "capabilities": len(payload["capabilities"]) if payload else None,
    }, payload


def inventory_view(index, provider=None, stage="visible"):
    rows = index.get("pr04", {}).get("inventory_runs", ())
    latest = {row["provider"]: row for row in sorted(rows, key=lambda row: row["started_utc"])}
    result = []
    for label in (provider,) if provider else PROVIDERS:
        ref = latest.get(label)
        view = {"provider": label, "state": "NO_EVIDENCE", "connection_state": "UNKNOWN",
                "observations": [], "run_id": None}
        result.append(view)
        if ref is None:
            continue
        run_id = ref["run_id"]
        if not re.fullmatch(rf"cloud360-pr04-{label}-[0-9a-f]{{12}}", run_id):
            raise ValueError("invalid inventory run ID")
        relative = Path("_private/cloud360/evidence/pr04") / f"{run_id}.json"
        view.update(run_id=run_id, finished_utc=ref["finished_utc"])
        if Path(ref["artifact"]) != relative:
            raise ValueError("inventory reference outside its stage")
        try:
            run = catalog.read_json(ROOT / relative, ref["sha256"])
        except FileNotFoundError:
            view["state"] = "EVIDENCE_MISSING"
            continue
        except (OSError, ValueError):
            view["state"] = "EVIDENCE_INVALID"
            continue
        if (run["run_id"], run["provider"], run["status"]) != (run_id, label, ref["status"]):
            view["state"] = "EVIDENCE_INVALID"
            continue
        closed = any(step["name"] == "verify_docker_teardown" and step["status"] == "PASS"
                     for step in run["checks"]) and ref["teardown_verified"]
        view.update(state="HISTORICAL", connection_state="CLOSED" if closed else "UNCONFIRMED",
                    evidence_sha256=ref["sha256"], image=run.get("image"))
        for kind, snapshots in sorted(run.get("inventory", {}).items()):
            for snapshot in snapshots:
                if snapshot["stage"] != stage:
                    continue
                observation = {"kind": kind, "status": snapshot["status"],
                               "observed_utc": snapshot["observed_utc"]}
                if snapshot["status"] == "OBSERVED":
                    observation.update(
                        resources=[{"id": item["id"], "name": item["name"]}
                                   for item in snapshot["resources"]],
                        added=len(snapshot["added"]), removed=len(snapshot["removed"]),
                    )
                else:
                    observation["last_good_stage"] = snapshot.get("last_good_stage")
                view["observations"].append(observation)
    return {"stage": stage, "runs": result}


def query_values(query, allowed):
    values = parse_qs(query, keep_blank_values=True, max_num_fields=8)
    if any(key not in allowed or len(items) != 1 for key, items in values.items()):
        raise ValueError("unexpected or repeated parameter")
    return {key: items[0] for key, items in values.items()}


def select_provider(values):
    provider = values.get("provider")
    if provider is not None and provider not in PROVIDERS:
        raise ValueError("invalid provider")
    return provider


def positive_number(values, key, default, maximum):
    value = values.get(key, str(default))
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= maximum:
        raise ValueError(f"invalid {key}")
    return int(value)


def services_view(index, query):
    values = query_values(query, {"q", "provider", "verified", "page", "limit"})
    provider = select_provider(values)
    search, verified = values.get("q", "").strip().casefold(), values.get("verified", "0")
    if len(search) > 120 or verified not in ("0", "1"):
        raise ValueError("invalid search or verified filter")
    page = positive_number(values, "page", 1, 1000)
    limit = positive_number(values, "limit", 12, 100)
    meta, payload = catalog_view(index)
    rows = [row for row in (payload["services"] if payload else ())
            if (provider is None or row["provider"] == provider)
            and (verified == "0" or row["runtime_status"] == "DATA_PLANE_VERIFIED_LOCAL")
            and any(search in row[field].casefold() for field in ("service_name", "id", "category"))]
    start = (page - 1) * limit
    return {"catalog": meta, "total": len(rows), "page": page, "limit": limit,
            "items": rows[start:start + limit]}


def api_view(path, query):
    index = catalog.read_json(INDEX)
    if path == "/api/v1/catalog/services":
        return services_view(index, query)
    if path == "/api/v1/inventory":
        values = query_values(query, {"stage", "provider"})
        stage = values.get("stage", "visible")
        if stage not in STAGES:
            raise ValueError("invalid stage")
        return inventory_view(index, select_provider(values), stage)
    query_values(query, set())
    if path == "/api/v1/data/activity/gold":
        return activity_gold.aggregates(index)
    meta, payload = catalog_view(index)
    if path == "/api/v1/catalog/capabilities":
        return {"catalog": meta, "items": payload["capabilities"] if payload else [],
                "relationships": payload["relations"] if payload else []}
    providers = inventory_view(index)["runs"]
    return {"catalog": meta, "providers": providers,
            "verified_services": (sum(row["runtime_status"] == "DATA_PLANE_VERIFIED_LOCAL"
                                      for row in payload["services"]) if payload else None)}


class DashboardHandler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        self.log_message("%s %s", self.command, code)

    def send_content(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if status == HTTPStatus.METHOD_NOT_ALLOWED:
            self.send_header("Allow", "GET, HEAD")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def send_json(self, status, payload):
        self.send_content(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json")

    def host_allowed(self):
        return self.headers.get_all("Host") == [f"{HOST}:{self.server.server_port}"]

    def do_GET(self):
        if not self.host_allowed():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "host_not_allowed"})
            return
        try:
            target = urlsplit(self.path)
        except ValueError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_target"})
            return
        if target.scheme or target.netloc or target.fragment:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_target"})
            return
        if target.path in ASSETS:
            name, content_type = ASSETS[target.path]
            self.send_content(HTTPStatus.OK, (WEB / name).read_bytes(), content_type)
            return
        if target.path not in ("/api/v1/overview", "/api/v1/catalog/services",
                               "/api/v1/catalog/capabilities", "/api/v1/inventory",
                               "/api/v1/data/activity/gold"):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            payload = api_view(target.path, target.query)
        except (OSError, KeyError, TypeError):
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "evidence_unavailable"})
        except ValueError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_query_or_evidence"})
        else:
            self.send_json(HTTPStatus.OK, payload)

    do_HEAD = do_GET

    def deny_write(self):
        status = HTTPStatus.METHOD_NOT_ALLOWED if self.host_allowed() else HTTPStatus.FORBIDDEN
        self.send_json(status, {"error": "read_only" if self.host_allowed() else "host_not_allowed"})

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = deny_write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("invalid port")
    with ThreadingHTTPServer((HOST, args.port), DashboardHandler) as server:
        print(f"http://{HOST}:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
