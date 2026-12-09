"""REST ingestion to the landing zone: local mock API (loopback only) + resilient paginated client.

Plays the role of an ADF Copy activity with a REST source (or a Databricks ingestion notebook). The mock API
injects the failures an interviewer asks about, deterministically:

- HTTP 429 with ``Retry-After`` on the first call of one page;
- HTTP 500 on the first call of another page;
- a stuck cursor: one page answers with ``next_cursor`` pointing to itself once (repeated page -> duplicates).

The client: cursor pagination, retries with exponential backoff + full jitter (seeded) that honour
``Retry-After``, a bounded retry budget, idempotent page files (content hash; re-run writes nothing new),
atomic writes (tmp + rename) and a checkpoint advanced only AFTER the page is committed. Dedup by
``request_id`` is NOT done here: landing is raw on purpose; Bronze/Silver handle it and reconcile.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
from pathlib import Path
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


class MockApi:
    def __init__(self, pages: list[list[dict]], fault_429: int = 2, fault_500: int = 4, stuck_page: int = 6,
                 retry_after_s: float = 0.2):
        self.pages, self.calls, self.log = pages, {}, []
        self.faults = {"429": fault_429, "500": fault_500, "stuck": stuck_page}
        self.retry_after_s = retry_after_s
        self.stuck_served = False
        api = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence
                pass

            def do_GET(self):
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                cursor = int(query.get("cursor", ["0"])[0])
                n = api.calls[cursor] = api.calls.get(cursor, 0) + 1
                if cursor == api.faults["429"] and n == 1:
                    return api._send(self, 429, {"error": "throttled"}, cursor, {"Retry-After": str(api.retry_after_s)})
                if cursor == api.faults["500"] and n == 1:
                    return api._send(self, 500, {"error": "transient"}, cursor)
                if cursor >= len(api.pages):
                    return api._send(self, 404, {"error": "no such page"}, cursor)
                nxt = cursor + 1 if cursor + 1 < len(api.pages) else None
                if cursor == api.faults["stuck"] and not api.stuck_served:
                    api.stuck_served, nxt = True, cursor
                return api._send(self, 200, {"data": api.pages[cursor], "page": cursor, "next_cursor": nxt}, cursor)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/applications"

    def _send(self, handler, status: int, body: dict, cursor: int, headers: dict | None = None):
        raw = json.dumps(body).encode()
        # record before responding: the client may assert on the log as soon as it reads the reply
        self.log.append({"cursor": cursor, "status": status})
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            handler.send_header(key, value)
        handler.end_headers()
        handler.wfile.write(raw)

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def backoff_delay(attempt: int, rng: random.Random, base: float = 0.05, cap: float = 2.0, retry_after: float | None = None) -> float:
    """Full jitter (AWS architecture blog formula); Retry-After, when sent, is a floor."""
    delay = rng.uniform(0, min(cap, base * 2 ** attempt))
    return max(delay, retry_after or 0.0)


def _atomic_write(path: Path, data: bytes):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def ingest(url: str, landing: Path, max_retries: int = 4, seed: int = 7, max_pages: int = 10_000, max_cursor_repeats: int = 2) -> dict:
    landing.mkdir(parents=True, exist_ok=True)
    checkpoint_path = landing / "_checkpoint.json"
    state = json.loads(checkpoint_path.read_text()) if checkpoint_path.exists() else {"next_cursor": 0, "committed": []}
    rng = random.Random(seed)
    stats = {"requests": 0, "retries": 0, "status_counts": {}, "sleep_s": 0.0, "pages_written": 0,
             "pages_skipped_idempotent": 0, "repeated_cursor": 0, "records_landed": 0, "resumed_from": state["next_cursor"]}
    cursor, last_cursor, repeats = state["next_cursor"], None, 0
    for _ in range(max_pages):
        if cursor is None:
            break
        for attempt in range(max_retries + 1):
            stats["requests"] += 1
            try:
                with urllib.request.urlopen(f"{url}?cursor={cursor}", timeout=10) as response:
                    body, status = json.loads(response.read()), response.status
                break
            except urllib.error.HTTPError as error:
                status = error.code
                stats["status_counts"][str(status)] = stats["status_counts"].get(str(status), 0) + 1
                if status not in (429, 500, 502, 503, 504) or attempt == max_retries:
                    raise RuntimeError(f"cursor {cursor}: HTTP {status} after {attempt + 1} attempts") from error
                retry_after = float(error.headers.get("Retry-After", 0) or 0) if status == 429 else None
                delay = backoff_delay(attempt, rng, retry_after=retry_after)
                stats["retries"] += 1
                stats["sleep_s"] += delay
                time.sleep(delay)
        stats["status_counts"][str(status)] = stats["status_counts"].get(str(status), 0) + 1
        raw = json.dumps(body["data"], sort_keys=True).encode()
        digest = hashlib.sha256(raw).hexdigest()
        name = f"page_{body['page']:05d}_{digest[:12]}.json"
        target = landing / name
        if target.exists():
            stats["pages_skipped_idempotent"] += 1
        else:
            envelope = {"source": "rest:/v1/applications", "page": body["page"], "sha256": digest,
                        "ingested_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "records": body["data"]}
            _atomic_write(target, json.dumps(envelope).encode())
            stats["pages_written"] += 1
            stats["records_landed"] += len(body["data"])
        if body["next_cursor"] == cursor:
            stats["repeated_cursor"] += 1
            repeats += 1
            if repeats > max_cursor_repeats:
                raise RuntimeError(f"cursor {cursor} stuck more than {max_cursor_repeats} times")
        else:
            repeats = 0
        # watermark/checkpoint only after the page is durably committed
        state = {"next_cursor": body["next_cursor"], "committed": state["committed"] + [name]}
        _atomic_write(checkpoint_path, json.dumps(state).encode())
        last_cursor, cursor = cursor, body["next_cursor"]
    stats["sleep_s"] = round(stats["sleep_s"], 3)
    stats["complete"] = cursor is None
    return stats
