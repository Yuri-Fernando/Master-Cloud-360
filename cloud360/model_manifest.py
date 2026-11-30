"""Audit the RiskCredit to Credit Score manifest and serving handoff offline."""

from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from uuid import uuid4

from contracts.validate import validate
from tools.context_ingest import safe_tree_path

ROOT = Path(__file__).resolve().parents[1]
PUBLISHER = ROOT / "platform/images/riskcredit-train/publish.py"
PREFIX = "riskcredit/champion/"
SERVING_FILES = ("model_card.json", "feature_schema.json", "xgboost-model.json")
SERVING_CODE = ("src/mlops/scoring.py", "src/mlops/features.py")
PRODUCER_BUNDLE = "artifacts/champion"
CONSUMER_BUNDLE = "model_artifacts/riskcredit-v3"
MAX_FILE_BYTES = 8 * 1024 * 1024

PARITY_SCRIPT = """import json
import sys
from pathlib import Path
from unittest.mock import patch

with patch("socket.socket.connect", side_effect=RuntimeError("offline run")), \\
     patch("socket.socket.connect_ex", side_effect=RuntimeError("offline run")):
    sys.path.insert(0, str(Path.cwd()))
    from src.mlops.scoring import LocalScorer
    import numpy as np

    producer = LocalScorer("producer")
    consumer = LocalScorer("consumer")
    records = json.loads(sys.stdin.read())
    pds = producer.predict_pd(records)
    reference = consumer.predict_pd(records)
    if (pds.shape != (len(records),) or reference.shape != pds.shape
            or not np.all(np.isfinite(pds)) or not np.all(np.isfinite(reference))
            or not np.all((0 <= pds) & (pds <= 1)) or not np.all((0 <= reference) & (reference <= 1))
            or producer.model_version != consumer.model_version
            or not np.allclose(pds, reference, rtol=0, atol=1e-7)):
        raise ValueError("synthetic inference parity failed")
    print(json.dumps({"records": len(records), "max_abs_delta": float(np.max(np.abs(pds - reference)))}))
"""


def digest(data):
    return sha256(data).hexdigest()


def verify_manifest(manifest, prefix, objects):
    """Verify the exact bytes from the versioned namespace and return relative names."""
    errors = validate("model_manifest.v1", manifest)
    if errors:
        raise ValueError("model_manifest.v1 schema mismatch")
    if (manifest["prefix"] != prefix or not re.fullmatch(r"riskcredit/champion/[0-9]{8}T[0-9]{6}Z", prefix)
            or manifest["model"] != "riskcredit-champion"):
        raise ValueError("unexpected model or prefix")
    datetime.strptime(prefix.removeprefix(PREFIX), "%Y%m%dT%H%M%SZ")
    files = manifest["files"]
    if files.keys() != objects.keys():
        raise ValueError("manifest file set differs from published objects")
    verified = {}
    for key, expected in files.items():
        name = key.removeprefix(prefix + "/")
        if (key == name or name == "manifest.json"
                or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", part) for part in name.split("/"))):
            raise ValueError("invalid manifest object key")
        data = objects[key]
        if len(data) > MAX_FILE_BYTES or digest(data) != expected:
            raise ValueError("artifact SHA-256 or size mismatch")
        verified[name] = data
    if not set(SERVING_FILES).issubset(verified):
        raise ValueError("bundle missing Credit Score serving files")
    return verified


class LocalObjects:
    """In-memory transport for the publisher's two S3 calls."""

    def __init__(self):
        self.objects = {}

    def upload_file(self, filename, bucket, key):
        self.put_object(Bucket=bucket, Key=key, Body=Path(filename).read_bytes())

    def put_object(self, *, Bucket, Key, Body):
        if Bucket != "offline-riskcredit" or Key in self.objects:
            raise ValueError("unexpected bucket or duplicate object")
        self.objects[Key] = Body


def publish_for_audit(root, prefix):
    spec = importlib.util.spec_from_file_location("riskcredit_publisher", PUBLISHER)
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    store = LocalObjects()
    manifest = publisher.publish(store, "offline-riskcredit", prefix, root)
    pointer, body = list(store.objects)[-1], list(store.objects)[-2]
    if (pointer != PREFIX + "LATEST" or body != f"{prefix}/manifest.json"
            or store.objects.pop(pointer).decode("ascii") != prefix
            or json.loads(store.objects.pop(body)) != manifest):
        raise ValueError("publication order, manifest or pointer mismatch")
    return manifest, store.objects


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=180)


def tracked_files(repo, pin, *paths):
    if not re.fullmatch(r"[0-9a-f]{40}", pin) or git(repo, "rev-parse", pin).decode().strip() != pin:
        raise ValueError("source commit must be pinned")
    archive = git(repo, "archive", "--format=tar", pin, "--", *paths)
    with tarfile.open(fileobj=BytesIO(archive), mode="r:") as contents:
        return {item.name: contents.extractfile(item).read() for item in contents
                if item.isfile() and item.size <= MAX_FILE_BYTES}


def bundle(files, folder):
    return {name.removeprefix(folder + "/"): data for name, data in files.items()
            if name.startswith(folder + "/")}


def stage(root, files):
    for name, data in files.items():
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()) or "\\" in name:
            raise ValueError("invalid staging path")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def synthetic_records(schema):
    schema = json.loads(schema)
    names = {field["name"] for field in schema["raw_input_features"]}
    return [
        {name: 200_000 if name == "LIMIT_BAL" else bill if name.startswith("BILL_AMT")
         else payment if name.startswith("PAY_AMT") else delay for name in sorted(names)}
        for bill, payment, delay in ((10_000, 1_500, 0), (40_000, 500, 2))
    ]


def audit():
    config = json.loads((ROOT / "ecosystem/repos.json").read_text(encoding="utf-8"))["repos"]
    producer, consumer = (config[key] for key in ("riskcredit", "creditscore"))
    repos = [ROOT.parent / ref["local"] for ref in (producer, consumer)]
    producer_repo, consumer_repo = repos
    candidate = bundle(tracked_files(producer_repo, producer["ref"], PRODUCER_BUNDLE), PRODUCER_BUNDLE)
    consumer_files = tracked_files(consumer_repo, consumer["ref"], CONSUMER_BUNDLE, *SERVING_CODE)
    serving_bundle = bundle(consumer_files, CONSUMER_BUNDLE)
    source_commit = serving_bundle["SOURCE_COMMIT"].decode("ascii").strip()
    git(producer_repo, "merge-base", "--is-ancestor", source_commit, producer["ref"])
    original = bundle(tracked_files(producer_repo, source_commit, PRODUCER_BUNDLE), PRODUCER_BUNDLE)
    shared = sorted(set(serving_bundle) - {"SOURCE_COMMIT"})
    if any(candidate.get(name) != serving_bundle[name] or original.get(name) != serving_bundle[name] for name in shared):
        raise ValueError("pinned artifacts differ from the source referenced by Credit Score")
    if not set(SERVING_FILES).issubset(shared):
        raise ValueError("incomplete common serving bundle")

    now = datetime.now(timezone.utc)
    prefix = f"{PREFIX}{now:%Y%m%dT%H%M%SZ}"
    with TemporaryDirectory(prefix="cloud360-pr09-") as work:
        staging = Path(work)
        champion = staging / "champion"
        stage(champion, candidate)
        manifest, objects = publish_for_audit(champion, prefix)
        verified = verify_manifest(manifest, prefix, objects)
        card = json.loads(verified["model_card.json"])
        if card["artifact_sha256"] != digest(verified["model.tar.gz"]):
            raise ValueError("model card archive hash mismatch")
        stage(staging / "producer", {name: verified[name] for name in SERVING_FILES})
        stage(staging / "consumer", {name: serving_bundle[name] for name in SERVING_FILES})
        stage(staging, {name: consumer_files[name] for name in SERVING_CODE})
        records = synthetic_records(verified["feature_schema.json"])
        process = subprocess.run([sys.executable, "-I", "-c", PARITY_SCRIPT], cwd=staging,
                                 input=json.dumps(records), text=True, capture_output=True, check=True, timeout=180)
        parity = json.loads(process.stdout)

    checks = {
        "publisher_and_latest_order": "PASS", "model_manifest_schema_and_sha256": "PASS",
        "original_source_and_serving_files": "PASS", "synthetic_inference_parity": "PASS",
        "publication_to_s3": "SKIP", "model_promotion": "SKIP",
    }
    return {
        "schema_version": 1, "status": "PASS", "scope": "offline manifest, pinned bundles and synthetic inference",
        "utc": now.isoformat(timespec="seconds"), "source_commit": git(ROOT, "rev-parse", "HEAD").decode().strip(),
        "producer": {"pin": producer["ref"], "observed_head": git(producer_repo, "rev-parse", "HEAD").decode().strip()},
        "consumer": {"pin": consumer["ref"], "observed_head": git(consumer_repo, "rev-parse", "HEAD").decode().strip(),
                     "recorded_producer_commit": source_commit},
        "manifest": manifest, "shared_files": shared,
        "serving_code_sha256": {name: digest(consumer_files[name]) for name in SERVING_CODE},
        "model_version": card["version"], "approval_status": card["approval_status"],
        "release_readiness": ("BLOCKED_PENDING_MANUAL_APPROVAL" if card["approval_status"] == "PendingManualApproval"
                              else "NOT_EVALUATED"),
        "parity": parity, "checks": checks, "real_cloud_spend_brl": 0,
    }


def main():
    report = audit()
    output = ROOT / "_private/cloud360/evidence/pr09" / f"cloud360-pr09-{uuid4().hex[:12]}.json"
    if not safe_tree_path(output, ROOT):
        raise ValueError("linked evidence path")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(output.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
