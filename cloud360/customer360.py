"""Replay the verified Bronze lab and serve Customer360 insights on loopback."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote, urlencode, urlsplit
from uuid import uuid4

from cloud360.activity_medallion import ROOT, load_bronze, to_gold, to_silver
from cloud360.dashboard import DashboardHandler, HOST, WEB, query_values
from tools.context_ingest import safe_tree_path

IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
CUSTOMER_ROUTE = re.compile(rf"/customer/({IDENTIFIER})/insights")
CREATE = """
CREATE TABLE purchases (
    tenant_id TEXT NOT NULL, event_id TEXT NOT NULL, customer_id TEXT NOT NULL,
    activity_date TEXT NOT NULL, event_time TEXT NOT NULL, amount_minor INTEGER NOT NULL,
    PRIMARY KEY (tenant_id, event_id)
);
CREATE INDEX purchases_customer ON purchases (tenant_id, customer_id, activity_date);
"""
GOLD = """
SELECT tenant_id, activity_date, COUNT(*), COUNT(DISTINCT customer_id), SUM(amount_minor)
FROM purchases GROUP BY tenant_id, activity_date ORDER BY tenant_id, activity_date
"""
INSIGHTS = """
SELECT COUNT(*), SUM(amount_minor), COUNT(DISTINCT activity_date), MIN(event_time), MAX(event_time)
FROM purchases WHERE tenant_id = ? AND customer_id = ?
"""


def build_snapshot(path, silver, gold):
    if any(not re.fullmatch(IDENTIFIER, row[key]) for row in silver for key in ("tenant_id", "customer_id")):
        raise ValueError("unsupported tenant or customer identifier")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(CREATE)
        db.executemany("INSERT INTO purchases VALUES (?, ?, ?, ?, ?, ?)", (
            (row["tenant_id"], row["event_id"], row["customer_id"], row["activity_date"].isoformat(),
             row["event_time"].isoformat(timespec="microseconds"), row["amount_minor"]) for row in silver
        ))
        expected = [(row["tenant_id"], row["activity_date"].isoformat(), row["purchases"],
                     row["unique_customers"], row["amount_minor"]) for row in gold]
        if db.execute(GOLD).fetchall() != expected:
            raise ValueError("SQLite rollup differs from Gold")


def insights(database, tenant_id, customer_id):
    with closing(sqlite3.connect(database, uri=True)) as db:
        purchases, amount, days, first, last = db.execute(INSIGHTS, (tenant_id, customer_id)).fetchone()
    if purchases == 0:
        return None
    return {"tenant_id": tenant_id, "customer_id": customer_id, "purchases": purchases,
            "amount_minor": str(amount), "active_days": days, "first_purchase_utc": first,
            "last_purchase_utc": last, "source": "verified_bronze_replay"}


def api_path(tenant, customer):
    return f"/customer/{quote(customer, safe='')}/insights?{urlencode({'tenant_id': tenant})}"


def demo_html(data):
    tenant, customer = data["tenant_id"], data["customer_id"]
    whole, minor = divmod(int(data["amount_minor"]), 100)
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Customer360</title><link rel="stylesheet" href="/app.css"></head>
<body><main class="shell">
<section class="intro"><h1>Customer360</h1>
<p>Laborat&oacute;rio local com dados sint&eacute;ticos &middot; {escape(tenant)} / {escape(customer)}</p>
</section>
<section aria-labelledby="insights-title">
<div class="section-title"><h2 id="insights-title">Insights do cliente</h2></div>
<dl class="stats">
<div><dt>Compras</dt><dd>{data["purchases"]}</dd></div>
<div><dt>Valor total do evento</dt><dd>{whole},{minor:02}</dd></div>
<div><dt>Dias ativos</dt><dd>{data["active_days"]}</dd></div>
</dl>
<p>&Uacute;ltima compra UTC <time datetime="{escape(data['last_purchase_utc'])}">{escape(data['last_purchase_utc'])}</time></p>
<p><a href="{escape(api_path(tenant, customer))}">Consultar JSON do cliente</a></p>
</section></main></body></html>""".encode("utf-8")


class Customer360Handler(DashboardHandler):
    def do_GET(self):
        if not self.host_allowed():
            self.send_json(403, {"error": "host_not_allowed"})
            return
        try:
            target = urlsplit(self.path)
            if target.scheme or target.netloc or target.fragment:
                raise ValueError("invalid HTTP target")
            if target.path == "/" and not target.query:
                self.home()
                return
            if target.path == "/app.css" and not target.query:
                self.send_content(200, (WEB / "app.css").read_bytes(), "text/css")
                return
            match = CUSTOMER_ROUTE.fullmatch(target.path)
            if not match:
                self.send_json(404, {"error": "not_found"})
                return
            tenant = query_values(target.query, {"tenant_id"}).get("tenant_id", "")
            if not re.fullmatch(IDENTIFIER, tenant):
                raise ValueError("invalid tenant")
            data = insights(self.server.database, tenant, match[1])
        except ValueError:
            self.send_json(400, {"error": "invalid_target_or_tenant"})
            return
        except (OSError, sqlite3.Error):
            self.send_json(503, {"error": "snapshot_unavailable"})
            return
        self.send_json(200 if data else 404, data or {"error": "customer_not_found"})

    do_HEAD = do_GET

    def home(self):
        data = insights(self.server.database, *self.server.example)
        self.send_content(200, demo_html(data), "text/html")


def http_check(server, expected):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    conn = HTTPConnection(HOST, server.server_port, timeout=15)
    try:
        path = api_path(*server.example)
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200 or json.loads(response.read()) != expected:
            raise ValueError("insights response differs from verified replay")
        for method, target, status, marker in (
            ("GET", "/", 200, b"Insights do cliente"),
            ("HEAD", path, 200, b""),
            ("GET", api_path("unknown-tenant", server.example[1]), 404, b"customer_not_found"),
            ("GET", path.split("?")[0], 400, b"invalid_target_or_tenant"),
            ("POST", path, 405, b"read_only"),
        ):
            conn.request(method, target)
            response = conn.getresponse()
            body = response.read()
            matches = body == b"" if method == "HEAD" else marker in body
            if response.status != status or not matches:
                raise ValueError(f"unexpected response for {method} {status}")
    finally:
        conn.close()
        server.shutdown()
        thread.join()


def record_proof(source, gold, expected):
    report = {
        "status": "PASS", "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                                 timeout=120).strip(),
        "scope": "verified PR-06 Bronze replay through Silver, Gold, SQLite and loopback HTTP",
        "bronze_source": source,
        "purchases": expected["purchases"], "amount_minor": expected["amount_minor"],
        "gold_groups": len(gold), "sqlite": sqlite3.sqlite_version,
        "checks": {name: "PASS" for name in ("bronze_integrity", "sql_gold_reconciliation",
                   "customer_insights", "html_and_head", "tenant_scope", "invalid_request", "read_only")},
        "real_cloud_spend_brl": 0,
    }
    target = ROOT / "_private/cloud360/evidence/pr12" / f"cloud360-pr12-{uuid4().hex[:12]}.json"
    if not safe_tree_path(target, ROOT):
        raise ValueError("linked evidence path")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(target.relative_to(ROOT).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--check", action="store_true", help="run local HTTP checks and exit")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("invalid port")
    try:
        events, source = load_bronze()
        silver = to_silver(events)
        gold = to_gold(silver)
        with TemporaryDirectory(prefix="cloud360-customer360-") as scratch:
            snapshot = Path(scratch) / "customer360.sqlite"
            build_snapshot(snapshot, silver, gold)
            with ThreadingHTTPServer((HOST, args.port), Customer360Handler) as server:
                server.database = snapshot.as_uri() + "?mode=ro&immutable=1"
                server.example = (silver[0]["tenant_id"], silver[0]["customer_id"])
                if args.check:
                    row = silver[0]
                    expected = {"tenant_id": row["tenant_id"], "customer_id": row["customer_id"],
                                "purchases": 1, "amount_minor": str(row["amount_minor"]), "active_days": 1,
                                "first_purchase_utc": row["event_time"].isoformat(timespec="microseconds"),
                                "last_purchase_utc": row["event_time"].isoformat(timespec="microseconds"),
                                "source": "verified_bronze_replay"}
                    http_check(server, expected)
                    record_proof(source, gold, expected)
                else:
                    print(f"http://{HOST}:{server.server_port}/", flush=True)
                    server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError, ImportError, sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"Customer360: {error}\n")


if __name__ == "__main__":
    main()
