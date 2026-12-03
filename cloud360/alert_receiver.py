"""Loopback webhook receiver for Alertmanager notifications (incident intake for AIOps)."""

from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Lock

HOST = "127.0.0.1"
MAX_ALERT_BODY = 256 * 1024
KEEP = ("alertname", "service", "severity", "slo")


def normalise(payload):
    """Keep only bounded alert fields; drop free text other than summary/runbook."""
    if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
        raise ValueError("not an Alertmanager webhook payload")
    rows = []
    for alert in payload["alerts"][:50]:
        labels = alert.get("labels", {})
        annotations = alert.get("annotations", {})
        rows.append({"status": alert.get("status"), "starts_at": alert.get("startsAt"),
                     "ends_at": alert.get("endsAt"),
                     "labels": {key: str(labels[key])[:80] for key in KEEP if key in labels},
                     "summary": str(annotations.get("summary", ""))[:200],
                     "runbook": str(annotations.get("runbook", ""))[:200]})
    return {"received_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "group_status": payload.get("status"), "alerts": rows}


class Inbox:
    def __init__(self):
        self.events, self.lock, self.changed = [], Lock(), Event()

    def add(self, event):
        with self.lock:
            self.events.append(event)
        self.changed.set()

    def wait_for(self, alertname, status, timeout):
        """Block until an event with the alert in ``status`` (firing/resolved) arrives."""
        from time import monotonic
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            with self.lock:
                for event in self.events:
                    for alert in event["alerts"]:
                        if alert["labels"].get("alertname") == alertname and alert["status"] == status:
                            return event
            self.changed.clear()
            self.changed.wait(min(2.0, max(0.0, deadline - monotonic())))
        return None


def serve(port=8790, allowed_hosts=()):
    inbox = Inbox()
    allowed = {f"{HOST}:{port}", *allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def reply(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if (self.headers.get_all("Host") or [None])[0] not in allowed or len(self.headers.get_all("Host")) != 1:
                self.reply(HTTPStatus.FORBIDDEN, {"error": "host_not_allowed"})
                return
            if self.path != "/alerts":
                self.reply(HTTPStatus.NOT_FOUND, {"error": "not_found"})
                return
            length = self.headers.get("Content-Length", "")
            if not length.isdecimal() or int(length) > MAX_ALERT_BODY:
                self.reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "too_large"})
                return
            try:
                event = normalise(json.loads(self.rfile.read(int(length))))
            except ValueError:
                self.reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_payload"})
                return
            inbox.add(event)
            self.reply(HTTPStatus.OK, {"accepted": len(event["alerts"])})

        def do_GET(self):
            self.reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "write_only_webhook"})

    server = ThreadingHTTPServer((HOST, port), Handler)
    server.daemon_threads = True
    server.inbox = inbox
    return server
