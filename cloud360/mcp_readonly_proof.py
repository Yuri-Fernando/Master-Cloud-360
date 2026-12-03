"""Exercise the Cloud 360 MCP profile through its stdio entry point."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from cloud360.mcp_readonly import PROTOCOL
from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "mcp/cloud360-local.mcp.json"
NAMES = {"cloud360_overview", "cloud360_catalog", "cloud360_inventory", "cloud360_evidence", "cloud360_platform",
         "cloud360_aiops"}


def request(number, method, **params):
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": params}


def main():
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))["mcpServers"]
    spec = profile["cloud360-local"]
    if set(profile) != {"cloud360-local"} or spec != {
        "command": "py", "args": ["-3.10", "-B", "-S", "-m", "cloud360.mcp_readonly"]
    }:
        raise ValueError("unexpected Cloud 360 profile")
    wire = [
        request(1, "tools/list"),
        request(2, "initialize", protocolVersion=PROTOCOL, capabilities={},
                clientInfo={"name": "cloud360-smoke", "version": "1"}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request(3, "tools/list"),
        request(4, "tools/call", name="cloud360_overview"),
        request(5, "tools/call", name="cloud360_catalog", arguments={"provider": "gcp"}),
        request(6, "tools/call", name="cloud360_inventory", arguments={"provider": "gcp", "stage": "after"}),
        request(7, "tools/call", name="cloud360_evidence", arguments={"stage": "pr10"}),
        request(8, "tools/call", name="create_resource"),
        request(9, "tools/call", name="cloud360_evidence", arguments={"stage": "pr10", "path": "unexpected"}),
        request(10, "resources/list"),
        request(11, "tools/call", name="cloud360_inventory", arguments={"provider": "azure"}),
        request(12, "tools/call", name="cloud360_inventory", arguments={"provider": "aws"}),
        request(13, "tools/call", name="cloud360_inventory", arguments={"provider": "oci"}),
        request(14, "tools/call", name="cloud360_platform", arguments={"section": "modules"}),
        request(15, "tools/call", name="cloud360_aiops", arguments={"section": "evaluation"}),
    ]
    proc = subprocess.run([spec["command"], *spec["args"]], cwd=ROOT,
                          input="\n".join(map(json.dumps, wire)).encode() + b"\n",
                          capture_output=True, check=True, timeout=240)
    frames = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines()]
    assert not proc.stderr and [frame["id"] for frame in frames] == list(range(1, 16))
    replies = {frame["id"]: frame for frame in frames}
    assert replies[1]["error"]["code"] == -32002
    assert replies[2]["result"]["protocolVersion"] == PROTOCOL
    tools = replies[3]["result"]["tools"]
    assert {tool["name"] for tool in tools} == NAMES
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    overview, catalog, inventory, evidence = (replies[n]["result"]["structuredContent"] for n in range(4, 8))
    assert overview["catalog"]["state"] in ("HISTORICAL_PREVIEW", "CANONICAL")
    assert catalog["total"] > 0 and all(item["provider"] == "gcp" for item in catalog["items"])
    run, = inventory["runs"]
    assert run["state"] == "HISTORICAL" and run["connection_state"] == "CLOSED"
    assert run["observations"] and all("resources" not in row for row in run["observations"])
    assert evidence["status"] == "PASS" and evidence["checks"]["contract_and_routing"] == "PASS"
    assert replies[8]["result"]["isError"] and replies[9]["result"]["isError"]
    assert replies[10]["error"]["code"] == -32601
    for number, provider in ((11, "azure"), (12, "aws"), (13, "oci")):
        partner, = replies[number]["result"]["structuredContent"]["runs"]
        assert partner["provider"] == provider and partner["connection_state"] == "CLOSED"
        assert partner["observations"]
    platform = replies[14]["result"]["structuredContent"]
    assert not replies[14]["result"].get("isError") and platform["modules"]
    assert all(row["status"] for row in platform["modules"])
    assert not replies[15]["result"].get("isError") and replies[15]["result"]["structuredContent"]
    report = {
        "status": "PASS", "scope": "local MCP stdio profile", "protocol_version": PROTOCOL,
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "tools": sorted(NAMES), "catalog_state": overview["catalog"]["state"],
        "catalog_v2_state": overview["catalog"]["v2_state"],
        "checks": {name: "PASS" for name in ("stdio_lifecycle", "exact_read_only_toolset", "catalog",
                    "historical_inventory", "inventory_aws_azure_oci", "platform_modules", "aiops_evaluation",
                    "evidence_summary", "unknown_tool_rejected",
                    "extra_arguments_rejected", "unknown_method_rejected")},
        "real_cloud_spend_brl": 0,
    }
    output = ROOT / "_private/cloud360/evidence/pr11" / f"cloud360-pr11-{uuid4().hex[:12]}.json"
    if not safe_tree_path(output, ROOT):
        raise ValueError("linked evidence path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(output.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
