"""Offline adapter for the public RiskCredit champion, served through Credit Score's own feature code.

Read-only. Every byte comes from the pinned commit (``git show <pin>:<path>``), never the worktree:
the UCI CSV and the native XGBoost JSON from RiskCredit, the feature engineering from Credit Score.
No pickle/joblib is loaded (they execute code on load); the booster is read from its JSON format.

Scope: OFFLINE_EVALUATION_ONLY. The model card says PendingManualApproval and stays so; nothing here
registers, promotes or serves this model for decisions.
"""
from __future__ import annotations

from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import types

import numpy as np
import pandas as pd

from tools import repo_pins

ROOT = Path(__file__).resolve().parents[2]
TARGET = "default.payment.next.month"
ID_COLUMN = "ID"
CHAMPION_DIR = "artifacts/champion"
FEATURES_CODE = "src/mlops/features.py"
SCOPE = "OFFLINE_EVALUATION_ONLY"
REPORTED_KEYS = ("auc", "gini", "ks", "pr_auc", "brier", "ece")


class SourceError(RuntimeError):
    """A pinned source is missing or does not match its recorded hash: fail closed."""


def _manifest():
    return json.loads((ROOT / "ecosystem" / "repos.json").read_text(encoding="utf-8"))["repos"]


class Pinned:
    """Byte-level reader of one repository at its reviewed pin."""

    def __init__(self, repo_id: str, folder: Path | None = None, pin: str | None = None):
        entry = _manifest()[repo_id]
        self.repo_id, self.pin = repo_id, pin or entry["ref"]
        self.folder = folder or repo_pins.resolve(entry)
        if self.folder is None or not (self.folder / ".git").exists():
            raise SourceError(f"{repo_id}: local worktree not found")
        if subprocess.run(["git", "-C", str(self.folder), "cat-file", "-e", f"{self.pin}^{{commit}}"],
                          capture_output=True).returncode:
            raise SourceError(f"{repo_id}: pinned commit {self.pin[:12]} not present locally")

    def read(self, path: str) -> bytes:
        result = subprocess.run(["git", "-C", str(self.folder), "show", f"{self.pin}:{path}"], capture_output=True)
        if result.returncode:
            raise SourceError(f"{self.repo_id}: {path} absent at {self.pin[:12]}")
        return result.stdout

    def json(self, path: str):
        return json.loads(self.read(path).decode("utf-8"))


def load_module_from_bytes(name: str, code: bytes) -> types.ModuleType:
    """Import trusted, hash-checked source bytes as a module without touching the other repo's tree."""
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # before exec: dataclasses resolve their module through sys.modules
    try:
        exec(compile(code, f"<pinned {name}>", "exec"), module.__dict__)  # owner's pinned code, hash recorded
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


class Champion:
    """RiskCredit v3 champion + Credit Score feature contract, both from their pins."""

    def __init__(self, producer: Pinned | None = None, consumer: Pinned | None = None):
        import xgboost as xgb

        self.producer = producer or Pinned("riskcredit")
        self.consumer = consumer or Pinned("creditscore")
        self.card = self.producer.json(f"{CHAMPION_DIR}/model_card.json")
        self.schema = self.producer.json(f"{CHAMPION_DIR}/feature_schema.json")
        self.reported = self.producer.json(f"{CHAMPION_DIR}/metrics.json")
        self.golden = self.producer.json(f"{CHAMPION_DIR}/golden_samples.json")
        model_bytes = self.producer.read(f"{CHAMPION_DIR}/xgboost-model.json")
        served_bytes = self.consumer.read("model_artifacts/riskcredit-v3/xgboost-model.json")
        code = self.consumer.read(FEATURES_CODE)
        self.hashes = {"model_json": sha256(model_bytes).hexdigest(), "served_model_json": sha256(served_bytes).hexdigest(),
                       "features_code": sha256(code).hexdigest(),
                       "feature_schema": sha256(self.producer.read(f"{CHAMPION_DIR}/feature_schema.json")).hexdigest()}
        if self.hashes["model_json"] != self.hashes["served_model_json"]:
            raise SourceError("producer and consumer model bytes differ")
        self.features = list(self.schema["model_features_ordered"])
        self.booster = xgb.Booster()
        self.booster.load_model(bytearray(model_bytes))
        self.engineer = load_module_from_bytes("creditscore_features_pinned", code).engineer
        self.model_version = self.card["version"]
        self.approval_status = self.card["approval_status"]

    def frame(self, raw: pd.DataFrame) -> pd.DataFrame:
        missing = [spec["name"] for spec in self.schema["raw_input_features"] if spec["name"] not in raw.columns]
        if missing:
            raise SourceError(f"raw input lacks {missing}")
        return self.engineer(raw)[self.features]

    def margin(self, raw: pd.DataFrame) -> np.ndarray:
        import xgboost as xgb
        return self.booster.predict(xgb.DMatrix(self.frame(raw), feature_names=self.features), output_margin=True)

    def predict_pd(self, raw: pd.DataFrame) -> np.ndarray:
        return 1 / (1 + np.exp(-self.margin(raw)))

    def golden_parity(self, tolerance: float = 1e-6) -> dict:
        raw = pd.DataFrame([row["input"] for row in self.golden])
        expected = np.array([row["expected_pd"] for row in self.golden])
        got = self.predict_pd(raw)
        delta = float(np.max(np.abs(got - expected)))
        return {"samples": len(expected), "max_abs_delta": delta, "tolerance": tolerance, "passed": delta <= tolerance}


def dataset(producer: Pinned, card: dict) -> tuple[pd.DataFrame, dict]:
    """UCI 'Default of Credit Card Clients' CSV at the pin; refuses bytes that differ from the model card."""
    raw = producer.read("UCI_Credit_Card.csv")
    digest = sha256(raw).hexdigest()
    frame = pd.read_csv(io.BytesIO(raw))
    # The card's hash is NOT a file hash: RiskCredit's data_hash() is sha256 of pandas.hash_pandas_object of the
    # cleaned frame (load_raw: target renamed, EDUCATION {0,5,6}->4, MARRIAGE 0->3). Reproduce that exactly.
    cleaned = frame.rename(columns={TARGET: "default"})
    cleaned["EDUCATION"] = cleaned["EDUCATION"].replace({0: 4, 5: 4, 6: 4})
    cleaned["MARRIAGE"] = cleaned["MARRIAGE"].replace({0: 3})
    frame_hash = sha256(pd.util.hash_pandas_object(cleaned, index=False).values.tobytes()).hexdigest()
    expected = card.get("training_data", {}).get("sha256")
    if expected and frame_hash != expected:
        raise SourceError("cleaned-frame hash differs from the model card")
    return frame, {"source": card["training_data"]["source"], "file_sha256": digest,
                   "cleaned_frame_hash": frame_hash, "card_hash_semantics": "sha256(pandas.hash_pandas_object(cleaned frame))",
                   "card_hash_matches": frame_hash == expected, "rows": int(len(frame)),
                   "official_page": "https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients",
                   "license": "CC BY 4.0 (UCI)", "note": "cross-sectional snapshot: no origination dates, no true OOT"}


def v3_split(frame: pd.DataFrame, producer: Pinned) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Same call as run_pipeline_v3.py: stratified train_test_split on the raw frame, values from configs/v3.yaml."""
    import yaml
    from sklearn.model_selection import train_test_split

    cfg = yaml.safe_load(producer.read("configs/v3.yaml"))["data"]
    train, test = train_test_split(frame, test_size=cfg["test_size"], stratify=frame[TARGET],
                                   random_state=cfg["random_state"])
    return train, test, {"test_size": cfg["test_size"], "random_state": cfg["random_state"], "stratify": TARGET,
                         "train_rows": int(len(train)), "test_rows": int(len(test))}


def evaluate(champion: Champion, test: pd.DataFrame, seed: int = 0) -> dict:
    """Reproduce the reported test metrics with this package's metrics, plus bootstrap CIs."""
    from cloud360.credit_risk import metrics as m

    y = test[TARGET].to_numpy(float)
    p = champion.predict_pd(test)
    got = {**m.discrimination(y, p), **m.calibration(y, p)}
    reported = champion.reported["test"]
    comparison = {k: {"reported": reported[k], "reproduced": got[k], "abs_delta": abs(reported[k] - got[k])}
                  for k in REPORTED_KEYS if k in reported}
    return {"metrics": got, "comparison": comparison,
            "ci95": {"auc": m.bootstrap_ci(y, p, m.auc, 300, seed), "ks": m.bootstrap_ci(y, p, m.ks, 300, seed)},
            "pd": p}


def selection_audit(champion: Champion) -> dict:
    """What the champion/challenger code did with the test set (read from the pinned source)."""
    source = champion.producer.read("src/models/champion_challenger.py").decode("utf-8")
    selects_on_test = "discrimination(yte" in source and "select_champion" in source
    return {"champion_selected_on_test_metrics": selects_on_test,
            "consequence": ("test metrics are optimistic for the selected model (winner's curse): treat them as "
                            "exploratory, confirm on data not used for selection") if selects_on_test else "none found",
            "psi_train_test_is_random_split": True,
            "psi_note": "PSI between a random train/test split measures sampling noise, not temporal stability"}
