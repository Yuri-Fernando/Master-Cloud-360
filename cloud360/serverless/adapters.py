"""One scoring core, three serverless entry points (stdlib only; copied flat into packages).

- ``lambda_handler``: AWS Lambda behind an API Gateway HTTP API (payload format 2.0).
- ``azure_main``: Azure Functions HTTP trigger shape (``req.method``, ``req.get_body()``);
  returns an object with ``status_code``, ``headers`` and ``get_body()``. The Functions host
  is not run in this lab, so only the shape is exercised.
- ``serve``: Cloud Run container contract: listen on ``$PORT``, stateless, finish in-flight
  work and exit 0 on SIGTERM.
"""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import signal
import sys
import threading

try:
    from cloud360.serverless import scoring_core
except ImportError:  # flat layout inside a function package
    import scoring_core

HEADERS = {"content-type": "application/json", "x-model-version": scoring_core.MODEL_VERSION}


def lambda_handler(event, context):
    http = (event.get("requestContext") or {}).get("http") or {}
    body = event.get("body") or ""
    try:
        raw = base64.b64decode(body, validate=True) if event.get("isBase64Encoded") else body.encode("utf-8")
    except ValueError:
        status, payload = 400, {"error": "invalid_base64"}
    else:
        status, payload = scoring_core.predict(http.get("method", ""), raw)
    return {"statusCode": status, "headers": dict(HEADERS), "isBase64Encoded": False,
            "body": scoring_core.encode(payload).decode("utf-8")}


class AzureResponse:
    def __init__(self, status_code, body):
        self.status_code, self.headers, self._body = status_code, dict(HEADERS), body

    def get_body(self):
        return self._body


def azure_main(req):
    status, payload = scoring_core.predict(req.method.upper(), req.get_body() or b"")
    return AzureResponse(status, scoring_core.encode(payload))


class CloudRunHandler(BaseHTTPRequestHandler):
    server_version = "cloud360-run"
    sys_version = ""

    def reply(self, status, payload):
        data = scoring_core.encode(payload)
        self.send_response(status)
        for key, value in HEADERS.items():
            self.send_header(key, value)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def handle_any(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz" and self.command in ("GET", "HEAD"):
            self.reply(200, {"status": "ok", "model_version": scoring_core.MODEL_VERSION})
            return
        if path != "/v1/predict":
            self.reply(404, {"error": "not_found"})
            return
        length = int(self.headers.get("content-length") or 0)
        if length > scoring_core.MAX_BODY:
            self.reply(413, {"error": "payload_too_large"})
            return
        self.reply(*scoring_core.predict(self.command, self.rfile.read(length) if length else b""))

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_any

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (self.command, self.path.split("?", 1)[0]))


def serve(port=None, host="0.0.0.0"):
    """Run until SIGTERM/SIGINT, then stop accepting, finish in-flight requests and return."""
    server = ThreadingHTTPServer((host, int(port or os.environ.get("PORT", "8080"))), CloudRunHandler)
    server.daemon_threads = False
    stop = threading.Event()

    def shutdown(signum, frame):
        if not stop.is_set():
            stop.set()
            threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    print(f"listening on {server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        print("graceful shutdown", flush=True)


if __name__ == "__main__":
    serve()
