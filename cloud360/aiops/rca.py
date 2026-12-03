"""Root-cause hypothesis ranking over a service dependency graph.

Scores combine temporal precedence of anomaly onsets, position in the dependency
graph (a cause sits upstream of affected services), proximity of recent changes and
resource saturation. The output is a ranked list of *hypotheses* with confidence,
evidence and missing information. Correlation is not treated as proof of causation.
"""

from collections import deque

WEIGHTS = {"precedence": 0.35, "explains": 0.30, "change": 0.20, "saturation": 0.15}


def downstream_of(graph, node):
    """Services that depend (directly or transitively) on ``node``.

    ``graph`` maps a service to the services it calls (its dependencies).
    """
    reverse = {}
    for service, dependencies in graph.items():
        for dependency in dependencies:
            reverse.setdefault(dependency, set()).add(service)
    seen, queue = set(), deque([node])
    while queue:
        current = queue.popleft()
        for parent in reverse.get(current, ()):
            if parent not in seen:
                seen.add(parent)
                queue.append(parent)
    return seen


def rank(graph, onsets, changes=None, saturation=None, change_window_s=600):
    """Rank candidate root causes.

    onsets: {service: first anomalous timestamp (s)} for anomalous services.
    changes: [{"service", "at", "kind"}] deployments/config/chaos changes.
    saturation: {service: utilisation 0..1}.
    """
    if not onsets:
        return {"hypotheses": [], "missing": ["no anomalous service observed"], "method": "graph+temporal"}
    changes, saturation = changes or [], saturation or {}
    services = set(graph) | {dep for deps in graph.values() for dep in deps} | set(onsets)
    first, last = min(onsets.values()), max(onsets.values())
    span = max(1.0, last - first)
    anomalous = set(onsets)
    hypotheses = []
    for service in sorted(services):
        affected = downstream_of(graph, service) & anomalous
        if service not in anomalous and not affected:
            continue
        evidence, signals = [], {}
        onset = onsets.get(service)
        signals["precedence"] = 1.0 - (onset - first) / span if onset is not None else 0.0
        if onset is not None:
            evidence.append(f"anomaly onset at t={onset:.0f}s ({onset - first:+.0f}s from first)")
        others = anomalous - {service}
        signals["explains"] = len(affected) / len(others) if others else (1.0 if onset is not None else 0.0)
        if affected:
            evidence.append(f"upstream of {len(affected)} anomalous service(s): {', '.join(sorted(affected))}")
        reference = onset if onset is not None else first
        recent = [change for change in changes if change["service"] == service
                  and 0 <= reference - change["at"] <= change_window_s]
        signals["change"] = 1.0 if recent else 0.0
        for change in recent:
            evidence.append(f"{change['kind']} {reference - change['at']:.0f}s before onset")
        signals["saturation"] = max(0.0, min(1.0, (saturation.get(service, 0.0) - 0.7) / 0.3))
        if service in saturation:
            evidence.append(f"utilisation {saturation[service]:.0%}")
        score = sum(WEIGHTS[name] * value for name, value in signals.items())
        hypotheses.append({"service": service, "score": round(score, 4), "signals": signals, "evidence": evidence})
    hypotheses.sort(key=lambda row: (-row["score"], row["service"]))
    total = sum(row["score"] for row in hypotheses) or 1.0
    for position, row in enumerate(hypotheses, 1):
        row["rank"] = position
        row["confidence"] = round(row["score"] / total, 3)
    missing = []
    if not changes:
        missing.append("no deployment/config change history supplied")
    if not saturation:
        missing.append("no saturation (USE) metrics supplied")
    if len(hypotheses) > 1 and hypotheses[0]["score"] - hypotheses[1]["score"] < 0.1:
        missing.append("top hypotheses are close; collect traces or logs to separate them")
    return {"hypotheses": hypotheses, "missing": missing, "method": "graph+temporal",
            "caveat": "ranked hypotheses from correlated signals, not proof of causation",
            "next_checks": [f"inspect logs and traces of {row['service']}" for row in hypotheses[:2]]}


def top_k_hit(result, truth, k):
    return truth in [row["service"] for row in result["hypotheses"][:k]]
