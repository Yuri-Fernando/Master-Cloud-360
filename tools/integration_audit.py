"""Global integration audit: is every Cloud 360 capability wired into the platform core?

  py -3.10 -B tools/integration_audit.py [--markdown docs/audit/INTEGRATION_AUDIT.md]

Per module it checks code, tests, dashboard routes, MCP-ready tools, indexed evidence,
catalog links and observability. Globally it lists orphan code, duplicated constants and
dependency pins, and API routes that no test exercises. Exit code 1 means broken wiring
(a declared route, tool, file or evidence key that does not exist).
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cloud360 import platform  # noqa: E402

# A GAP may be accepted by design only with a written reason in the module's ``gap_justifications``: it becomes
# JUSTIFIED (never PASS), is listed with the reason, never covers BROKEN wiring, and a reason left on a check that is
# no longer a gap is reported as stale (verdict back to INTEGRATED_WITH_GAPS) so it cannot linger unnoticed.
MIN_JUSTIFICATION = 40
RUNTIME_LAYERS = {"workload_management", "observability", "dashboard", "aiops", "data_integration"}
IGNORED = {"__init__.py"}


def text(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def served_routes():
    from cloud360 import dashboard
    return set(dashboard.API_ROUTES) | {"/metrics"}


def mcp_tools():
    from cloud360 import mcp_readonly
    return set(mcp_readonly.TOOLS)


def test_corpus():
    return "\n".join(text(path) for folder in ("cloud360/tests", "tools/tests")
                     for path in (ROOT / folder).glob("test_*.py"))


def verdict(broken, gaps, orphans, stale, justified):
    if broken:
        return "BROKEN_WIRING"
    if gaps or orphans or stale:
        return "INTEGRATED_WITH_GAPS"
    return "INTEGRATED_WITH_JUSTIFIED_GAPS" if justified else "INTEGRATED"


def audit():
    registry = platform.load_registry()
    index = platform.read_json(platform.INDEX)
    routes, tools, tests_text = served_routes(), mcp_tools(), test_corpus()
    broken, gaps, modules, justified, stale = [], [], [], [], []
    registered_code = set()
    for module in registry["modules"]:
        key = module["id"]
        row = {"id": key, "layer": module["layer"], "status": module["status"], "checks": {}}
        missing_code = [path for path in module["code"] if not (ROOT / path).is_file()]
        registered_code.update(module["code"])
        row["checks"]["code"] = "PASS" if not missing_code else "BROKEN"
        missing_tests = [path for path in module["tests"] if not (ROOT / path).is_file()]
        row["checks"]["tests"] = "BROKEN" if missing_tests else "PASS" if module["tests"] else "GAP"
        unserved = [route for route in module["api"] if route not in routes]
        row["checks"]["api"] = "BROKEN" if unserved else "PASS" if module["api"] else "GAP"
        unknown_tools = [tool for tool in module["mcp_tools"] if tool not in tools]
        row["checks"]["mcp_ready"] = "BROKEN" if unknown_tools else "PASS" if module["mcp_tools"] else "GAP"
        missing_evidence = [stage for stage in module["evidence"] if stage not in index]
        row["checks"]["evidence"] = "BROKEN" if missing_evidence else "PASS" if module["evidence"] else "GAP"
        row["checks"]["catalog"] = "PASS" if module["capabilities"] else "GAP"
        needs_metrics = module["layer"] in RUNTIME_LAYERS
        row["checks"]["observability"] = "PASS" if module["metrics"] else "GAP" if needs_metrics else "N/A"
        for name, values in (("code", missing_code), ("tests", missing_tests), ("api", unserved),
                             ("mcp_ready", unknown_tools), ("evidence", missing_evidence)):
            if values:
                broken.append({"module": key, "check": name, "missing": values})
        reasons = module.get("gap_justifications", {})
        for name, state in row["checks"].items():
            reason = str(reasons.get(name, "")).strip()
            if state == "GAP" and len(reason) >= MIN_JUSTIFICATION:
                row["checks"][name] = "JUSTIFIED"
                justified.append({"module": key, "check": name, "reason": reason})
            elif state == "GAP":
                gaps.append({"module": key, "check": name})
        stale.extend({"module": key, "check": name, "state": row["checks"].get(name)}
                     for name in reasons if row["checks"].get(name) != "JUSTIFIED")
        modules.append(row)

    code_files = [path.relative_to(ROOT).as_posix() for folder in ("cloud360", "tools")
                  for path in (ROOT / folder).rglob("*.py")
                  if "tests" not in path.parts and path.name not in IGNORED and "course_kb" not in path.parts]
    orphans = sorted(path for path in code_files if path not in registered_code)

    constants = defaultdict(list)
    for path in code_files:
        for match in re.finditer(r"^([A-Z_]{6,}) = ", text(ROOT / path), re.M):
            constants[match.group(1)].append(path)
    shared = {name: paths for name, paths in constants.items()
              if len(paths) > 1 and name in {"LOCAL_SOCKETS", "PROVIDERS", "LOOPBACK", "HOST", "MAX_BODY"}}

    pins = defaultdict(set)
    for path in ROOT.glob("cloud360/requirements-*.txt"):
        for line in text(path).splitlines():
            match = re.match(r"\s*([A-Za-z0-9_.-]+)\s*([=<>!~]=?.*)?$", line)
            if match and not line.strip().startswith("#"):
                pins[match.group(1).lower()].add((match.group(2) or "").strip())
    conflicting = {name: sorted(values) for name, values in pins.items() if len(values) > 1}

    untested_routes = sorted(route for route in routes if route not in tests_text)
    all_tools = sorted(tools)
    untested_tools = sorted(tool for tool in all_tools if tool not in tests_text)
    unregistered_tools = sorted(tool for tool in tools
                                if not any(tool in module["mcp_tools"] for module in registry["modules"]))
    summary = {
        "modules": len(modules), "broken": len(broken), "gaps": len(gaps), "justified_gaps": len(justified),
        "stale_justifications": len(stale), "orphans": len(orphans),
        "untested_routes": len(untested_routes), "untested_tools": len(untested_tools),
        "verdict": verdict(broken, gaps, orphans, stale, justified),
    }
    return {"summary": summary, "modules": modules, "broken": broken, "gaps": gaps, "justified_gaps": justified,
            "stale_justifications": stale, "orphans": orphans,
            "duplicated_constants": shared, "conflicting_pins": conflicting, "untested_routes": untested_routes,
            "untested_mcp_tools": untested_tools, "unregistered_mcp_tools": unregistered_tools}


def markdown(result):
    lines = ["# Auditoria global de integração · Cloud 360", "",
             "Gerado por `tools/integration_audit.py` a partir de `cloud360/platform_modules.json`, das rotas do "
             "dashboard, das ferramentas MCP-ready, do índice de evidências e das suítes de teste.", "",
             f"**Veredito** `{result['summary']['verdict']}` · módulos {result['summary']['modules']} · "
             f"ligações quebradas {result['summary']['broken']} · lacunas abertas {result['summary']['gaps']} · "
             f"lacunas justificadas {result['summary']['justified_gaps']} · "
             f"código sem registro {result['summary']['orphans']}", "",
             "| Módulo | Camada | Estado | Código | Testes | API | MCP | Evidência | Catálogo | Observabilidade |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in result["modules"]:
        checks = row["checks"]
        lines.append(f"| `{row['id']}` | {row['layer']} | {row['status']} | " + " | ".join(
            checks[name] for name in ("code", "tests", "api", "mcp_ready", "evidence", "catalog", "observability"))
            + " |")
    sections = (("Código fora do registro (órfão ou utilitário de CLI)", result["orphans"]),
                ("Rotas da API sem teste que as cite", result["untested_routes"]),
                ("Ferramentas MCP-ready sem teste que as cite", result["untested_mcp_tools"]),
                ("Ferramentas MCP-ready sem módulo dono", result["unregistered_mcp_tools"]))
    for title, items in sections:
        lines += ["", f"## {title}", ""] + ([f"- `{item}`" for item in items] or ["- nenhum"])
    lines += ["", "## Constantes duplicadas entre módulos", ""]
    lines += [f"- `{name}` em {', '.join(f'`{path}`' for path in paths)}"
              for name, paths in result["duplicated_constants"].items()] or ["- nenhuma"]
    lines += ["", "## Pins conflitantes em requirements", ""]
    lines += [f"- `{name}`: {', '.join(values)}" for name, values in result["conflicting_pins"].items()] or ["- nenhum"]
    lines += ["", "## Lacunas abertas por módulo", ""]
    lines += [f"- `{gap['module']}`: {gap['check']}" for gap in result["gaps"]] or ["- nenhuma"]
    lines += ["", "## Lacunas justificadas por desenho (não contam como PASS)", ""]
    lines += [f"- `{gap['module']}` · {gap['check']}: {gap['reason']}" for gap in result["justified_gaps"]] \
        or ["- nenhuma"]
    lines += ["", "## Justificativas obsoletas (a checagem não é mais lacuna)", ""]
    lines += [f"- `{s['module']}` · {s['check']}: {s['state']}" for s in result["stale_justifications"]] \
        or ["- nenhuma"]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--markdown", type=Path, help="also write a Markdown report (repository-relative path)")
    args = parser.parse_args()
    result = audit()
    if args.markdown:
        target = (ROOT / args.markdown).resolve()
        if ROOT not in target.parents:
            parser.error("report must be written inside the repository")
        target.write_text(markdown(result), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(1 if result["broken"] else 0)


if __name__ == "__main__":
    main()
