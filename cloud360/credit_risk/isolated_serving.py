"""Isolated serving validation of the RiskCredit champion (OFFLINE_EVALUATION_ONLY, stays PendingManualApproval).

The host exports, from the pins only, the served model JSON, Credit Score's feature code, the golden samples, the
feature schema and the UCI test rows; a container with ``--network none``, a read-only input mount, no Docker socket,
``no-new-privileges`` and capped CPU/memory then:
  1. refuses to load unless sha256(model JSON) equals the expected served hash (bound to the card via the tar member);
  2. loads the booster from JSON (never pickle) and applies the pinned feature code;
  3. checks golden parity, scores the test rows, measures p50/p95/p99 latency in-container;
  4. proves the network is absent (a socket connect must fail).
The host compares the container's PDs with its own offline PDs (cross-process, cross-environment parity).
This is a local isolated check, not a production SLO and not an approval.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

from cloud360.credit_risk import riskcredit as rc

IMAGE = "cloud360-riskcredit-offline:3.2.0"

CONTAINER = r'''
import hashlib, json, socket, sys, time, types
from pathlib import Path
import numpy as np, pandas as pd, xgboost as xgb
inp, out = Path("/in"), Path("/out")
expected = json.loads((inp / "expected.json").read_text())
model_bytes = (inp / "xgboost-model.json").read_bytes()
got = hashlib.sha256(model_bytes).hexdigest()
result = {"model_sha256": got, "hash_verified": got == expected["served_sha256"]}
if not result["hash_verified"]:
    (out / "result.json").write_text(json.dumps({**result, "refused": "hash_mismatch"})); sys.exit(3)
mod = types.ModuleType("features"); exec((inp / "features.py").read_text(), mod.__dict__)
schema = json.loads((inp / "feature_schema.json").read_text())
features = list(schema["model_features_ordered"])
booster = xgb.Booster(); booster.load_model(bytearray(model_bytes))
def pd_of(raw):
    m = booster.predict(xgb.DMatrix(mod.engineer(raw)[features], feature_names=features), output_margin=True)
    return 1 / (1 + np.exp(-m))
golden = json.loads((inp / "golden_samples.json").read_text())
g = pd_of(pd.DataFrame([r["input"] for r in golden]))
result["golden_max_abs_delta"] = float(np.max(np.abs(g - np.array([r["expected_pd"] for r in golden]))))
test = pd.read_csv(inp / "test.csv")
t0 = time.perf_counter(); p = pd_of(test); result["batch_9000_s"] = time.perf_counter() - t0
np.save(out / "pd.npy", p)
lat = []
for i in range(300):
    row = test.iloc[[i % len(test)]]
    t = time.perf_counter_ns(); pd_of(row); lat.append((time.perf_counter_ns() - t) / 1e6)
result["single_ms"] = {q: float(np.percentile(lat, v)) for q, v in (("p50", 50), ("p95", 95), ("p99", 99))}
try:
    socket.create_connection(("1.1.1.1", 53), timeout=2); result["network"] = "REACHABLE"
except OSError as exc:
    result["network"] = "ABSENT (" + type(exc).__name__ + ")"
result["versions"] = {"xgboost": xgb.__version__, "pandas": pd.__version__, "numpy": np.__version__, "python": sys.version.split()[0]}
(out / "result.json").write_text(json.dumps(result))
'''


def build_image(context: Path) -> None:
    exists = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode == 0
    if not exists:
        subprocess.run(["docker", "build", "-t", IMAGE, "-f", str(context / "Dockerfile.offline"), str(context)],
                       check=True, capture_output=True, timeout=1800)


def run(staging: Path, tamper: bool = False) -> dict:
    champion = rc.Champion()
    raw, _ = rc.dataset(champion.producer, champion.card)
    _, test, _ = rc.v3_split(raw, champion.producer)
    inp, out = staging / "in", staging / "out"
    inp.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    model = champion.consumer.read("model_artifacts/riskcredit-v3/xgboost-model.json")
    if tamper:
        model = model.replace(b'"base_score"', b'"base_score" ', 1)  # one byte: must be refused before loading
    (inp / "xgboost-model.json").write_bytes(model)
    (inp / "features.py").write_bytes(champion.consumer.read(rc.FEATURES_CODE))
    (inp / "feature_schema.json").write_bytes(champion.producer.read(f"{rc.CHAMPION_DIR}/feature_schema.json"))
    (inp / "golden_samples.json").write_bytes(champion.producer.read(f"{rc.CHAMPION_DIR}/golden_samples.json"))
    test.to_csv(inp / "test.csv", index=False)
    (inp / "expected.json").write_text(json.dumps({"served_sha256": champion.hashes["served_model_json"]}))
    (inp / "check.py").write_text(CONTAINER, encoding="utf-8")
    for f in out.glob("*"):
        f.unlink()
    build_image(Path(__file__).parent)
    proc = subprocess.run(["docker", "run", "--rm", "--network", "none", "--security-opt", "no-new-privileges",
                           "--cpus", "1", "--memory", "1g", "--read-only", "--tmpfs", "/tmp",
                           "-v", f"{inp}:/in:ro", "-v", f"{out}:/out", "--entrypoint", "python3", IMAGE, "/in/check.py"],
                          capture_output=True, text=True, timeout=900)
    res = json.loads((out / "result.json").read_text()) if (out / "result.json").exists() else {}
    res["exit_code"] = proc.returncode
    res["stderr_tail"] = proc.stderr[-500:]
    if tamper:
        res["tamper_refused"] = proc.returncode == 3 and res.get("refused") == "hash_mismatch"
        return res
    host = champion.predict_pd(test)
    cont = np.load(out / "pd.npy")
    res["host_vs_container_max_abs"] = float(np.max(np.abs(host - cont)))
    res["served_sha256_expected"] = champion.hashes["served_model_json"]
    res["approval_status"] = champion.approval_status
    res["isolation"] = {"network": "none", "read_only_root": True, "inputs": "read-only mount", "docker_socket": False,
                        "privileged": False, "cpus": 1, "memory": "1g"}
    res["checks"] = {"hash_verified_before_load": res.get("hash_verified") is True,
                     "golden_parity": res.get("golden_max_abs_delta", 1) <= 1e-6,
                     "host_container_parity": res["host_vs_container_max_abs"] <= 1e-6,
                     "network_absent": str(res.get("network", "")).startswith("ABSENT"),
                     "still_pending": champion.approval_status == "PendingManualApproval"}
    res["ok"] = proc.returncode == 0 and all(res["checks"].values())
    return res
