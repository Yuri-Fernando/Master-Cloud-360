"""Local stand-in for the Azure Functions host, used only by the local target of azure_deploy_proof.

It is NOT the real Functions runtime. It installs a minimal `azure.functions` stub (FunctionApp, route,
HttpRequest, HttpResponse, AuthLevel), imports the unmodified function_app.py of the deploy package and
serves its routes under /api/ like the host does, refusing calls without the x-functions-key header when the
auth level is FUNCTION. The key comes from the environment of the container and is never logged.

  python -u azure_local_host.py      # inside the container, package mounted at /app
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import os
import signal
import sys
import threading
import types


def install_stub():
    """Register a minimal azure.functions module so function_app.py imports unchanged."""
    module = types.ModuleType("azure.functions")

    class AuthLevel:
        ANONYMOUS, FUNCTION, ADMIN = "anonymous", "function", "admin"

    class HttpRequest:
        def __init__(self, method, url="", body=b"", headers=None):
            self.method, self.url, self._body, self.headers = method, url, body, dict(headers or {})

        def get_body(self):
            return self._body

    class HttpResponse:
        def __init__(self, body=b"", status_code=200, headers=None, mimetype=None):
            self._body = body.encode() if isinstance(body, str) else body
            self.status_code, self.headers, self.mimetype = status_code, dict(headers or {}), mimetype

        def get_body(self):
            return self._body

    class FunctionApp:
        def __init__(self, http_auth_level=AuthLevel.FUNCTION):
            self.auth_level, self.routes = http_auth_level, {}

        def route(self, route, methods=None, auth_level=None):
            def register(handler):
                self.routes[route.strip("/")] = (handler, {m.upper() for m in (methods or ["GET", "POST"])},
                                                 auth_level or self.auth_level)
                return handler
            return register

    module.AuthLevel, module.HttpRequest, module.HttpResponse, module.FunctionApp = (AuthLevel, HttpRequest,
                                                                                   HttpResponse, FunctionApp)
    package = sys.modules.setdefault("azure", types.ModuleType("azure"))
    package.functions = module
    sys.modules["azure.functions"] = module
    return module


def dispatch(app, func, method, path, body, key_header, key):
    """Return (status, headers, body) like the Functions host would for this request."""
    route = path.split("?", 1)[0]
    if not route.startswith("/api/"):
        return 404, {}, b""
    entry = app.routes.get(route[len("/api/"):].strip("/"))
    if entry is None:
        return 404, {}, b""
    handler, methods, level = entry
    if level == func.AuthLevel.FUNCTION and not (key and key_header and hmac.compare_digest(key_header, key)):
        return 401, {}, b""
    if method not in methods:
        return 404, {}, b""
    response = handler(func.HttpRequest(method, route, body))
    return response.status_code, response.headers, response.get_body()


def serve(port=8080):
    func = install_stub()
    sys.path.insert(0, os.getcwd())
    import function_app

    key = os.environ.get("FUNCTION_KEY", "")

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "cloud360-azure-local", ""

        def handle_any(self):
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else b""
            status, headers, data = dispatch(function_app.app, func, self.command, self.path, body,
                                             self.headers.get("x-functions-key"), key)
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = handle_any

        def log_message(self, *args):  # no request logs: they could carry headers
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    server.serve_forever()
    server.server_close()
    print("graceful shutdown", flush=True)


if __name__ == "__main__":
    serve()
