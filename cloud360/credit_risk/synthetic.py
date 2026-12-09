"""Synthetic longitudinal credit family for controlled experiments (the lab's own data, no real people).

It extends the existing ``lab-scorecard`` family (``cloud360.mlops_registry``): same five features,
validated ranges and data-generating truth, now with monthly application cohorts, a stated target and
label maturity, so drift, delayed labels and leakage can be switched on one at a time.

Target: ``default_12m`` = 1 if the contract defaults (90+ days past due) within 12 months after the
application month. Unit: contract. Use: application scoring. A label is MATURED only when the 12-month
performance window has closed; before that it is UNKNOWN, never 0.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256

import numpy as np
import pandas as pd

from cloud360 import mlops_registry as registry
from cloud360.serverless import scoring_core

FAMILY = registry.MODEL
FEATURES = list(registry.FEATURES)
HORIZON_MONTHS = 12
TARGET = "default_12m"
TARGET_DEFINITION = "default (90+ DPD) within 12 months after the application month; unit = contract"


@dataclass
class Regime:
    """What generates one cohort. Each scenario changes exactly one part of it."""
    truth: dict = field(default_factory=lambda: dict(registry.TRUTH))
    shift: dict = field(default_factory=dict)         # covariate shift: feature -> (scale, add)
    intercept_add: float = 0.0                         # base-rate change, ranking preserved
    group_b_share: float = 0.35                        # synthetic protected group (not a feature)
    group_b_income: float = 0.8                        # income multiplier of group B: strength of the proxy


def month_label(index: int, start_year: int = 2025) -> str:
    return f"{start_year + index // 12:04d}-{index % 12 + 1:02d}"


def logit_truth(truth: dict, frame: pd.DataFrame) -> np.ndarray:
    return truth["intercept"] + sum(truth[name] * frame[name].to_numpy(float) for name in FEATURES)


def cohort(month: int, rows: int, seed: int, regime: Regime | None = None, customers: np.ndarray | None = None) -> pd.DataFrame:
    """One monthly application cohort with labels drawn from the regime's truth."""
    regime = regime or Regime()
    rng = np.random.default_rng(seed)
    group_b = rng.random(rows) < regime.group_b_share
    income = rng.lognormal(4.2, 0.5, rows) * np.where(group_b, regime.group_b_income, 1.0)  # income is a proxy
    data = {"debt_ratio": rng.gamma(2.0, 0.25, rows), "delinquencies": np.floor(rng.exponential(1 / 1.2, rows)),
            "utilization": rng.beta(2.0, 3.0, rows) * 1.2, "income_k": income,
            "tenure_years": rng.exponential(6.0, rows)}
    for name, (scale, add) in regime.shift.items():
        data[name] = data[name] * scale + add
    frame = pd.DataFrame({name: np.clip(data[name], *scoring_core.FEATURES[name]) for name in FEATURES})
    truth = dict(regime.truth)
    truth["intercept"] += regime.intercept_add
    p_true = 1 / (1 + np.exp(-logit_truth(truth, frame)))
    default = rng.random(rows) < p_true
    event_offset = np.where(default, rng.integers(1, HORIZON_MONTHS + 1, rows), -1)
    ids = customers if customers is not None else rng.integers(0, 10**9, rows)
    frame.insert(0, "customer", [sha256(f"c{int(i)}".encode()).hexdigest()[:16] for i in ids])
    frame.insert(0, "request_id", [sha256(f"{seed}:{month}:{k}".encode()).hexdigest()[:20] for k in range(rows)])
    frame["application_month"] = month
    frame["group"] = np.where(group_b, "B", "A")
    frame[TARGET] = default.astype(int)
    frame["event_month"] = np.where(default, month + event_offset, -1)
    frame["maturity_month"] = month + HORIZON_MONTHS
    frame["p_true"] = p_true
    return frame


def history(months: range, rows: int, seed: int, regime_for=lambda month: Regime()) -> pd.DataFrame:
    """Concatenated monthly cohorts; ``regime_for`` lets a scenario switch the regime from a given month."""
    return pd.concat([cohort(month, rows, seed * 1000 + month, regime_for(month)) for month in months],
                     ignore_index=True)


def labels_as_of(frame: pd.DataFrame, as_of: int) -> pd.Series:
    """Label status known at ``as_of``: MATURED (window closed), or UNKNOWN. A default that already
    happened inside an open window is observed early (status DEFAULTED_EARLY); a non-default is never
    assumed to be 0 before the window closes."""
    matured = frame["maturity_month"] <= as_of
    early = (~matured) & (frame["event_month"] >= 0) & (frame["event_month"] <= as_of)
    return pd.Series(np.select([matured, early], ["MATURED", "DEFAULTED_EARLY"], "UNKNOWN"), index=frame.index)


def champion_pd(frame: pd.DataFrame, coefficients: dict | None = None) -> np.ndarray:
    """The model in operation: lab-scorecard v1.0.0 coefficients (scoring_core), vectorised, same formula."""
    coef = coefficients or scoring_core.COEFFICIENTS
    z = coef["intercept"] + sum(coef[name] * frame[name].to_numpy(float) for name in FEATURES)
    return 1 / (1 + np.exp(-z))


def records(frame: pd.DataFrame) -> list[dict]:
    return frame[FEATURES].to_dict("records")


def fingerprint(frame: pd.DataFrame) -> str:
    """Content hash of a generated dataset (order-sensitive), recorded with every scenario."""
    return sha256(pd.util.hash_pandas_object(frame, index=False).values.tobytes()).hexdigest()
