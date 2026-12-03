"""Lab E · local model registry: signed manifests, promotion gate, shadow, rollback and drift.

Scope is the synthetic ``lab-scorecard`` family served by ``cloud360.serverless.scoring_core``.
The RiskCredit champion is out of scope here and keeps ``PendingManualApproval``
(see ``cloud360.model_manifest``): the registry refuses any other model name.

Everything runs in process on synthetic data. Signing keys are generated per run and only
public-key fingerprints leave memory.
"""

from bisect import bisect_right
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import re
from time import perf_counter_ns

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from cloud360.serverless import scoring_core

MODEL = "lab-scorecard"
SCHEMA = "cloud360.lab_model_manifest.v1"
FEATURES = tuple(scoring_core.FEATURES)
TERMS = ("intercept", *FEATURES)
SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
GATE = {"min_auc": 0.70, "max_auc_drop": 0.0, "max_brier_rise": 0.002, "parity_atol": 1e-12, "max_p95_us": 1000}
PSI_WARN, PSI_ALERT = 0.10, 0.25
BINS = 10
# Ground truth used only to draw synthetic labels. No model sees it directly.
TRUTH = {"intercept": -3.0, "debt_ratio": 2.2, "delinquencies": 0.75, "utilization": 2.3,
         "income_k": -0.008, "tenure_years": -0.06}


class Rejected(ValueError):
    """A package or promotion refused by the registry, with a stable reason code."""

    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return sha256(data).hexdigest()


def predict(coefficients, record):
    """Same expression and term order as ``scoring_core.score``, so results are bit-identical."""
    z = coefficients["intercept"] + sum(coefficients[name] * record[name] for name in FEATURES)
    return 1.0 / (1.0 + math.exp(-z))


# ---------------------------------------------------------------- synthetic data and training

def _clamp(name, value):
    low, high = scoring_core.FEATURES[name]
    return min(max(value, low), high)


def synthetic(rows, seed, shift=None, truth=TRUTH):
    """Deterministic labelled records inside the scorecard's validated ranges."""
    rng = random.Random(seed)
    data = []
    for _ in range(rows):
        record = {"debt_ratio": rng.gammavariate(2.0, 0.25), "delinquencies": float(int(rng.expovariate(1.2))),
                  "utilization": rng.betavariate(2.0, 3.0) * 1.2, "income_k": rng.lognormvariate(4.2, 0.5),
                  "tenure_years": rng.expovariate(1 / 6)}
        for name, change in (shift or {}).items():
            record[name] = change(record[name])
        record = {name: _clamp(name, value) for name, value in record.items()}
        data.append((record, int(rng.random() < predict(truth, record))))
    return data


def _solve(matrix, vector):
    size = len(vector)
    rows = [list(matrix[i]) + [vector[i]] for i in range(size)]
    for col in range(size):
        pivot = max(range(col, size), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(size):
            if r != col:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    return [rows[i][size] / rows[i][i] for i in range(size)]


def fit(data, iterations=12, ridge=1e-6):
    """Logistic regression by IRLS on standardised features, returned on the raw scale."""
    means = {n: sum(r[n] for r, _ in data) / len(data) for n in FEATURES}
    sds = {n: math.sqrt(sum((r[n] - means[n]) ** 2 for r, _ in data) / len(data)) or 1.0 for n in FEATURES}
    xs = [[1.0, *((r[n] - means[n]) / sds[n] for n in FEATURES)] for r, _ in data]
    ys = [y for _, y in data]
    beta = [0.0] * len(TERMS)
    for _ in range(iterations):
        hessian = [[ridge if i == j else 0.0 for j in range(len(TERMS))] for i in range(len(TERMS))]
        gradient = [0.0] * len(TERMS)
        for x, y in zip(xs, ys):
            p = 1.0 / (1.0 + math.exp(-sum(b * v for b, v in zip(beta, x))))
            w = p * (1 - p)
            for i, xi in enumerate(x):
                gradient[i] += (y - p) * xi
                for j in range(i, len(TERMS)):
                    hessian[i][j] += w * xi * x[j]
        for i in range(len(TERMS)):
            for j in range(i):
                hessian[i][j] = hessian[j][i]
        step = _solve(hessian, gradient)
        beta = [b + s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-10:
            break
    raw = {n: beta[k + 1] / sds[n] for k, n in enumerate(FEATURES)}
    raw["intercept"] = beta[0] - sum(raw[n] * means[n] for n in FEATURES)
    return {term: round(raw[term], 10) for term in TERMS}


def auc(scores, labels):
    """Mann-Whitney AUC with average ranks for ties."""
    order = sorted(range(len(scores)), key=scores.__getitem__)
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        raise ValueError("AUC needs both classes")
    return (sum(r for r, y in zip(ranks, labels) if y) - positives * (positives + 1) / 2) / (positives * negatives)


def brier(scores, labels):
    return sum((s - y) ** 2 for s, y in zip(scores, labels)) / len(labels)


# ---------------------------------------------------------------- packaging and signing

class Signer:
    """Per-run Ed25519 key. The private key never leaves this object."""

    def __init__(self):
        self._key = Ed25519PrivateKey.generate()
        self.public_key = self._key.public_key()
        self.key_id = digest(self.public_key.public_bytes(Encoding.Raw, PublicFormat.Raw))[:16]

    def sign(self, data):
        return self._key.sign(data).hex()


GOLDEN = [{"debt_ratio": 0.2, "delinquencies": 0.0, "utilization": 0.1, "income_k": 120.0, "tenure_years": 10.0},
          {"debt_ratio": 0.9, "delinquencies": 2.0, "utilization": 0.7, "income_k": 45.0, "tenure_years": 1.5},
          {"debt_ratio": 2.5, "delinquencies": 6.0, "utilization": 1.2, "income_k": 18.0, "tenure_years": 0.2}]


def package(signer, version, coefficients, *, model=MODEL, features=FEATURES, training=None, golden_from=None):
    """Build a signed package. ``golden_from`` lets a test ship reference outputs from other weights."""
    artifact = canonical({"model": model, "version": version, "features": list(features),
                          "coefficients": coefficients})
    reference = golden_from or coefficients
    manifest = {"schema": SCHEMA, "model": model, "version": version, "features": list(features),
                "artifact_sha256": digest(artifact), "training": training or {},
                "golden": {"inputs": GOLDEN, "pd": [predict(reference, row) for row in GOLDEN]}}
    return {"artifact": artifact, "manifest": manifest, "key_id": signer.key_id,
            "signature": signer.sign(canonical(manifest))}


def _semver(version):
    match = SEMVER.fullmatch(version or "")
    if not match:
        raise Rejected("invalid_version", str(version))
    return tuple(int(part) for part in match.groups())


# ---------------------------------------------------------------- registry

class Registry:
    """Directory-backed registry with a hash-chained, append-only audit log."""

    def __init__(self, root, trusted):
        self.root = Path(root)
        self.trusted = {signer.key_id: signer.public_key for signer in trusted}
        (self.root / "versions").mkdir(parents=True, exist_ok=True)
        self.audit_path = self.root / "audit.jsonl"
        self.audit_path.touch()

    # audit chain
    def _entries(self):
        return [json.loads(line) for line in self.audit_path.read_text(encoding="utf-8").splitlines() if line]

    def _append(self, event, version=None, **detail):
        entries = self._entries()
        prev = entries[-1]["hash"] if entries else "0" * 64
        entry = {"seq": len(entries) + 1, "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "event": event, "version": version, "detail": detail, "prev": prev}
        entry["hash"] = digest(prev.encode() + canonical(entry))
        with self.audit_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry

    def verify_chain(self):
        prev = "0" * 64
        entries = self._entries()
        for seq, entry in enumerate(entries, 1):
            body = {key: value for key, value in entry.items() if key != "hash"}
            if entry["seq"] != seq or entry["prev"] != prev or digest(prev.encode() + canonical(body)) != entry["hash"]:
                raise Rejected("audit_chain_broken", f"entry {seq}")
            prev = entry["hash"]
        return len(entries)

    # versions
    def versions(self):
        return sorted((path.name for path in (self.root / "versions").iterdir()), key=_semver)

    def load(self, version):
        folder = self.root / "versions" / version
        return json.loads((folder / "model.json").read_bytes()), json.loads((folder / "manifest.json").read_bytes())

    def verify(self, pkg):
        manifest, artifact = pkg["manifest"], pkg["artifact"]
        public = self.trusted.get(pkg.get("key_id"))
        if public is None:
            raise Rejected("untrusted_signer", str(pkg.get("key_id")))
        try:
            public.verify(bytes.fromhex(pkg["signature"]), canonical(manifest))
        except (InvalidSignature, ValueError):
            raise Rejected("invalid_signature") from None
        if manifest.get("schema") != SCHEMA:
            raise Rejected("unknown_schema", str(manifest.get("schema")))
        if manifest.get("model") != MODEL:
            raise Rejected("out_of_scope_model", str(manifest.get("model")))
        if tuple(manifest.get("features", ())) != FEATURES:
            raise Rejected("incompatible_features", ",".join(manifest.get("features", ())))
        if digest(artifact) != manifest["artifact_sha256"]:
            raise Rejected("artifact_hash_mismatch")
        model = json.loads(artifact)
        if (model.get("model"), model.get("version"), tuple(model.get("features", ()))) != (
                MODEL, manifest["version"], FEATURES) or set(model["coefficients"]) != set(TERMS):
            raise Rejected("manifest_artifact_mismatch")
        version = _semver(manifest["version"])
        known = self.versions()
        if known and version <= _semver(known[-1]):
            raise Rejected("version_not_newer", f"{manifest['version']} <= {known[-1]}")
        golden = manifest["golden"]
        if golden["inputs"] != GOLDEN or any(
                abs(predict(model["coefficients"], row) - expected) > GATE["parity_atol"]
                for row, expected in zip(golden["inputs"], golden["pd"])):
            raise Rejected("parity_regression")
        return model

    def register(self, pkg):
        try:
            model = self.verify(pkg)
        except Rejected as exc:
            self._append("rejected", pkg.get("manifest", {}).get("version"), reason=exc.reason)
            raise
        folder = self.root / "versions" / model["version"]
        folder.mkdir()
        (folder / "model.json").write_bytes(pkg["artifact"])
        (folder / "manifest.json").write_bytes(canonical(pkg["manifest"]))
        (folder / "signature").write_text(f"{pkg['key_id']} {pkg['signature']}\n", encoding="ascii")
        self._append("registered", model["version"], artifact_sha256=pkg["manifest"]["artifact_sha256"],
                     key_id=pkg["key_id"])
        return model["version"]

    # serving
    def champion(self):
        pointer = self.root / "CHAMPION"
        return pointer.read_text(encoding="ascii").strip() if pointer.exists() else None

    def serve(self, records):
        version = self.champion()
        if version is None:
            raise Rejected("no_champion")
        coefficients = self.load(version)[0]["coefficients"]
        return version, [predict(coefficients, record) for record in records]

    # gate, promotion, rollback
    def evaluate(self, version, holdout):
        coefficients = self.load(version)[0]["coefficients"]
        records, labels = [r for r, _ in holdout], [y for _, y in holdout]
        scores = [predict(coefficients, record) for record in records]
        timings = []
        for record in records[:500]:
            start = perf_counter_ns()
            predict(coefficients, record)
            timings.append((perf_counter_ns() - start) / 1000)
        timings.sort()
        return {"version": version, "auc": round(auc(scores, labels), 6), "brier": round(brier(scores, labels), 6),
                "p95_us": round(timings[int(0.95 * (len(timings) - 1))], 2), "rows": len(holdout)}

    def gate(self, version, holdout):
        candidate = self.evaluate(version, holdout)
        current = self.champion()
        baseline = self.evaluate(current, holdout) if current else None
        reasons = []
        if candidate["auc"] < GATE["min_auc"]:
            reasons.append("auc_below_floor")
        if candidate["p95_us"] > GATE["max_p95_us"]:
            reasons.append("latency_budget")
        if baseline:
            if candidate["auc"] < baseline["auc"] - GATE["max_auc_drop"]:
                reasons.append("auc_regression")
            if candidate["brier"] > baseline["brier"] + GATE["max_brier_rise"]:
                reasons.append("calibration_regression")
        decision = {"version": version, "passed": not reasons, "reasons": reasons, "candidate": candidate,
                    "champion": baseline, "thresholds": GATE}
        self._append("gate", version, passed=not reasons, reasons=reasons, auc=candidate["auc"],
                     champion_auc=baseline and baseline["auc"])
        return decision

    def promote(self, decision):
        version = decision["version"]
        if not decision["passed"] or version not in self.versions():
            self._append("promotion_refused", version, reasons=decision["reasons"] or ["unregistered"])
            raise Rejected("gate_failed", ",".join(decision["reasons"]))
        previous = self.champion()
        (self.root / "CHAMPION").write_text(version, encoding="ascii")
        self._append("promoted", version, previous=previous)
        return previous

    def rollback(self, reason):
        history = [e for e in self._entries() if e["event"] in ("promoted", "rolled_back")]
        if not history or not history[-1]["detail"].get("previous"):
            raise Rejected("nothing_to_roll_back")
        current, target = self.champion(), history[-1]["detail"]["previous"]
        (self.root / "CHAMPION").write_text(target, encoding="ascii")
        self._append("rolled_back", target, previous=current, reason=reason)
        return target

    def record(self, event, version=None, **detail):
        return self._append(event, version, **detail)


# ---------------------------------------------------------------- shadow, canary, drift

def shadow(champion, candidate, records):
    """Score with both; only the champion answer is served. Returns the comparison."""
    served = [predict(champion, r) for r in records]
    shadowed = [predict(candidate, r) for r in records]
    agree = sum(scoring_core.band(a) == scoring_core.band(b) for a, b in zip(served, shadowed))
    return {"requests": len(records), "band_agreement": round(agree / len(records), 4),
            "mean_abs_delta": round(sum(abs(a - b) for a, b in zip(served, shadowed)) / len(records), 6),
            "served": served}


def canary_bucket(request_id, percent):
    return int(digest(request_id.encode())[:8], 16) % 100 < percent


def psi(reference, current, bins=BINS):
    ordered = sorted(reference)
    edges = sorted({ordered[int(len(ordered) * k / bins)] for k in range(1, bins)})

    def shares(values):
        counts = [0] * (len(edges) + 1)
        for value in values:
            counts[bisect_right(edges, value)] += 1
        return [max(count / len(values), 1e-4) for count in counts]

    return sum((c - r) * math.log(c / r) for r, c in zip(shares(reference), shares(current)))


def drift_report(reference, current):
    features = {}
    for name in FEATURES:
        value = round(psi([r[name] for r, _ in reference], [r[name] for r, _ in current]), 4)
        features[name] = {"psi": value,
                          "status": "ALERT" if value >= PSI_ALERT else "WARN" if value >= PSI_WARN else "OK"}
    worst = max(features.values(), key=lambda row: row["psi"])
    return {"features": features, "status": worst["status"], "max_psi": worst["psi"],
            "thresholds": {"warn": PSI_WARN, "alert": PSI_ALERT}}
