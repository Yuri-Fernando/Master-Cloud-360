"""Read-only Cloud 360 MCP server using local evidence and stdio."""

import json
import re
import sys
from urllib.parse import urlencode

from cloud360 import catalog, dashboard

PROTOCOL = "2025-06-18"
MAX_MESSAGE = 64 * 1024

PROVIDER = {"type": "string", "enum": list(catalog.PROVIDERS)}
STAGE = {"type": "string", "enum": list(dashboard.STAGES)}


def read_view(endpoint, **params):
    return dashboard.api_view(f"/api/v1/{endpoint}", urlencode(params))


def overview():
    view = read_view("overview")
    return {key: view[key] for key in ("catalog", "verified_services") if key in view}


def services(provider=None, page=1):
    filters = {"provider": provider} if provider is not None else {}
    view = read_view("catalog/services", limit=25, page=page, **filters)
    fields = ("id", "service_name", "category", "provider", "runtime_status")
    return {**{key: view[key] for key in ("catalog", "total", "page", "limit") if key in view},
            "items": [{key: item[key] for key in fields if key in item} for item in view["items"]]}


def inventory(provider, stage="visible"):
    view = read_view("inventory", provider=provider, stage=stage)
    run_fields = ("run_id", "provider", "state", "connection_state", "finished_utc", "evidence_sha256")
    observation_fields = ("kind", "status", "observed_utc", "added", "removed", "last_good_stage")
    return {"provider": provider, "stage": stage,
            "runs": [{**{key: run[key] for key in run_fields if key in run},
                      "observations": [{**{key: row[key] for key in observation_fields if key in row},
                                        "count": len(row["resources"]) if "resources" in row else None}
                                       for row in run.get("observations", [])]}
                     for run in view["runs"]]}


def evidence(stage):
    index = dashboard.catalog.read_json(dashboard.INDEX)
    proof = index.get(stage)
    if not isinstance(proof, dict):
        return {"stage": stage, "state": "NO_EVIDENCE"}
    result = {"stage": stage, "state": "INDEXED"}
    statuses = {"PASS", "FAIL", "SKIP", "DATA_PLANE_VERIFIED_LOCAL"}
    if proof.get("status") in statuses:
        result["status"] = proof["status"]
    commit = proof.get("source_commit")
    if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit):
        result["source_commit"] = commit
    checks = proof.get("checks")
    if isinstance(checks, dict):
        result["checks"] = {name: state for name, state in checks.items()
                            if re.fullmatch(r"[a-z0-9_]{1,80}", name)
                            and isinstance(state, str) and state in statuses}
    return result


def platform_state(section="modules"):
    view = read_view({"modules": "platform/modules", "topology": "platform/topology",
                      "storage": "platform/storage", "mlops": "mlops/registry",
                      "loadbalancer": "loadbalancer", "tenants": "tenants", "rag": "rag", "chaos": "chaos", "finops": "finops", "bi": "bi",
                      "market": "market", "credit_risk": "credit-risk", "de_lab": "de-lab", "k8s": "k8s", "ci": "ci", "aws_data": "aws/data", "images": "security/images",
                      "clouds": "clouds", "coverage": "platform/coverage"}[section])
    if section == "modules":
        return {"status_counts": view["status_counts"], "environment": view["environment"],
                "modules": [{key: row[key] for key in ("id", "layer", "status", "api", "mcp_tools")}
                            for row in view["modules"]]}
    return view


def aiops(section="evaluation"):
    return read_view({"evaluation": "aiops/evaluation", "incident": "observability", "drift": "aiops/drift",
                      "study": "aiops/study"}[section])


TOOLS = {
    "cloud360_overview": (overview, "Show the state of the local catalog and verified service count.", {}, []),
    "cloud360_catalog": (services, "List up to 25 catalog entries and their evidence status.",
                         {"provider": PROVIDER, "page": {"type": "integer", "minimum": 1, "maximum": 1000}}, []),
    "cloud360_inventory": (inventory, "Show verified historical inventory counts by provider and phase.",
                           {"provider": PROVIDER, "stage": STAGE}, ["provider"]),
    "cloud360_evidence": (evidence, "Show indexed status and checks for a Cloud 360 stage.",
                          {"stage": {"type": "string", "enum": [f"pr{n:02}" for n in range(2, 41)]}}, ["stage"]),
    "cloud360_platform": (platform_state, "Show platform modules, the module topology, the storage report "
                          "or the MLOps, load-balancer, multi-tenant, governed RAG, chaos, FinOps, BI, k3s, CI, AWS data-plane and image-scan proofs, the market matrix, the credit risk lifecycle lab, the Azure & Databricks engineering lab, the live clouds per account and the catalog coverage with the reason for every unproven service.",
                          {"section": {"type": "string", "enum": ["modules", "topology", "storage", "mlops",
                                                                  "loadbalancer", "tenants", "rag", "chaos",
                                                                  "finops", "bi", "market", "credit_risk", "de_lab", "k8s", "ci", "aws_data", "images",
                                                                  "clouds", "coverage"]}}, []),
    "cloud360_aiops": (aiops, "Show the AIOps evaluation, the drift-detector proof, the last observed incident proof "
                              "or the consolidation study (EFFECT_FLOOR, incident catalogue, forecasting, drills) (read-only).",
                       {"section": {"type": "string", "enum": ["evaluation", "incident", "drift", "study"]}}, []),
}


def list_tools():
    return [{"name": name, "description": description,
             "inputSchema": {"type": "object", "properties": properties, "required": required,
                             "additionalProperties": False},
             "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}}
            for name, (_, description, properties, required) in TOOLS.items()]


def tool_result(value, *, error=False):
    result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}], "isError": error}
    if not error:
        result["structuredContent"] = value
    return result


def valid_argument(schema, value):
    if schema["type"] == "integer":
        return type(value) is int and schema["minimum"] <= value <= schema["maximum"]
    return isinstance(value, str) and value in schema["enum"]


def call_tool(params):
    name = params.get("name")
    args = params.get("arguments", {})
    if not isinstance(name, str) or name not in TOOLS:
        return tool_result({"error": "tool_not_allowed"}, error=True)
    handler, _, properties, required = TOOLS[name]
    if (not isinstance(args, dict) or set(args) - properties.keys() or set(required) - args.keys()
            or any(not valid_argument(properties[key], value) for key, value in args.items())):
        return tool_result({"error": "invalid_arguments"}, error=True)
    try:
        return tool_result(handler(**args))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return tool_result({"error": "local_evidence_unavailable"}, error=True)


def reply(request_id, **body):
    return {"jsonrpc": "2.0", "id": request_id, **body}


def error(request_id, code, message):
    return reply(request_id, error={"code": code, "message": message})


class Session:
    def __init__(self):
        self.state = "new"

    def handle(self, message):
        if not isinstance(message, dict):
            return error(None, -32600, "Invalid Request")
        request_id = message.get("id")
        method = message.get("method")
        params = message.get("params", {})
        if (message.get("jsonrpc") != "2.0" or not isinstance(method, str)
                or ("id" in message and type(request_id) not in (str, int))):
            return error(None, -32600, "Invalid Request")
        if "id" not in message:
            if method == "notifications/initialized" and self.state == "negotiated" and isinstance(params, dict):
                self.state = "ready"
            return None
        if not isinstance(params, dict):
            return error(request_id, -32602, "Invalid params")
        if method == "ping":
            return reply(request_id, result={})
        if method == "initialize" and self.state == "new":
            if (not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(params.get("clientInfo"), dict)):
                return error(request_id, -32602, "Invalid initialize params")
            self.state = "negotiated"
            return reply(request_id, result={"protocolVersion": PROTOCOL,
                         "capabilities": {"tools": {"listChanged": False}},
                         "serverInfo": {"name": "cloud360-readonly", "version": "0.1.0"}})
        if self.state != "ready":
            return error(request_id, -32002, "Server is not initialized")
        if method == "tools/list":
            return reply(request_id, result={"tools": list_tools()})
        if method == "tools/call":
            return reply(request_id, result=call_tool(params))
        return error(request_id, -32601, "Method not found")


def reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def main():
    session = Session()
    while line := sys.stdin.buffer.readline(MAX_MESSAGE + 1):
        if len(line) > MAX_MESSAGE:
            return 1
        try:
            message = json.loads(line.decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, RecursionError):
            response = error(None, -32700, "Parse error")
        else:
            response = session.handle(message)
        if response is not None:
            sys.stdout.buffer.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf-8"))
            sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
