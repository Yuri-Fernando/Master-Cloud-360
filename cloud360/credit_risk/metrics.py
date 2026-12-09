"""Credit model metrics written from the definitions, with the conventions stated in each docstring.

Convention everywhere: ``y = 1`` is the bad event (default) and a higher score means higher risk.
These are independent implementations; the tests compare them with scikit-learn where it applies.
"""
from __future__ import annotations

import math

import numpy as np

EPS = 1e-12


def _arrays(y, p):
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    if y.shape != p.shape or y.ndim != 1 or not len(y):
        raise ValueError("y and p must be 1-d arrays of the same non-zero length")
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("y must be 0/1 with 1 = bad")
    return y, p


def auc(y, score) -> float:
    """ROC-AUC = P(score_bad > score_good) + 0.5 P(tie), by average ranks (Mann-Whitney U)."""
    y, s = _arrays(y, score)
    n1, n0 = y.sum(), len(y) - y.sum()
    if not n1 or not n0:
        raise ValueError("AUC needs both classes")
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    sorted_s = s[order]
    _, first, counts = np.unique(sorted_s, return_index=True, return_counts=True)
    avg = first + (counts + 1) / 2.0  # 1-based average rank of each tie block
    ranks[order] = np.repeat(avg, counts)
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def gini(y, score) -> float:
    """Accuracy ratio / Somers' D: 2 AUC - 1. Not the Gini impurity used to split trees."""
    return 2 * auc(y, score) - 1


def ks(y, score) -> float:
    """max |F_bad(t) - F_good(t)| evaluated only at distinct score values.

    Computing the CDFs row by row in an arbitrary order inside a block of tied scores can report a
    larger, order-dependent value; grouping by unique value makes KS invariant to row order.
    """
    y, s = _arrays(y, score)
    n1, n0 = y.sum(), len(y) - y.sum()
    if not n1 or not n0:
        raise ValueError("KS needs both classes")
    values, inverse = np.unique(s, return_inverse=True)
    bad = np.bincount(inverse, weights=y, minlength=len(values))
    good = np.bincount(inverse, weights=1 - y, minlength=len(values))
    return float(np.max(np.abs(np.cumsum(bad) / n1 - np.cumsum(good) / n0)))


def average_precision(y, score) -> float:
    """PR-AUC as average precision (step interpolation). Its no-skill baseline is the prevalence."""
    y, s = _arrays(y, score)
    if not y.sum():
        raise ValueError("AP needs at least one bad")
    values, inverse = np.unique(-s, return_inverse=True)  # descending score, ties grouped
    tp = np.cumsum(np.bincount(inverse, weights=y, minlength=len(values)))
    n = np.cumsum(np.bincount(inverse, minlength=len(values)))
    precision, recall = tp / n, tp / y.sum()
    return float(np.sum(np.diff(np.concatenate(([0.0], recall))) * precision))


def brier(y, p) -> float:
    """Mean squared error of the probability: mean((p - y)^2). Mixes calibration and refinement."""
    y, p = _arrays(y, p)
    return float(np.mean((p - y) ** 2))


def log_loss(y, p) -> float:
    y, p = _arrays(y, p)
    p = np.clip(p, EPS, 1 - EPS)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def ece(y, p, bins: int = 10, strategy: str = "quantile") -> dict:
    """Expected calibration error = sum_b (n_b / n) |mean(y_b) - mean(p_b)|, with the bin table.

    Quantile bins keep every bin populated when PDs are concentrated; the value depends on the
    number of bins and on n, so both are reported.
    """
    y, p = _arrays(y, p)
    if strategy == "quantile":
        edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    else:
        edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, len(edges) - 2)
    table, total = [], 0.0
    for b in range(len(edges) - 1):
        mask = idx == b
        if not mask.any():
            continue
        row = {"bin": b, "n": int(mask.sum()), "mean_pd": float(p[mask].mean()), "observed": float(y[mask].mean())}
        total += mask.sum() / len(y) * abs(row["observed"] - row["mean_pd"])
        table.append(row)
    return {"ece": float(total), "bins": len(table), "n": int(len(y)), "table": table}


def calibration_line(y, p) -> dict:
    """Fit logit(P(y=1)) = a + b logit(p) by Newton. Perfect calibration: a = 0, b = 1.

    b < 1 means predictions are too extreme (overfit); a != 0 with b ~ 1 is a level (base-rate) error.
    """
    y, p = _arrays(y, p)
    x = np.log(np.clip(p, EPS, 1 - EPS) / np.clip(1 - p, EPS, 1))
    X = np.column_stack([np.ones_like(x), x])
    beta = np.array([0.0, 1.0])
    for _ in range(50):
        mu = 1 / (1 + np.exp(-(X @ beta)))
        w = mu * (1 - mu)
        step = np.linalg.solve(X.T @ (X * w[:, None]) + 1e-9 * np.eye(2), X.T @ (y - mu))
        beta += step
        if np.max(np.abs(step)) < 1e-10:
            break
    return {"intercept": float(beta[0]), "slope": float(beta[1])}


def observed_expected(y, p) -> float:
    """Observed bad rate divided by mean PD. 1.0 means the level is right (says nothing about ranking)."""
    y, p = _arrays(y, p)
    return float(y.mean() / max(p.mean(), EPS))


def discrimination(y, score) -> dict:
    return {"auc": auc(y, score), "gini": gini(y, score), "ks": ks(y, score), "pr_auc": average_precision(y, score),
            "prevalence": float(np.mean(y))}


def calibration(y, p, bins: int = 10) -> dict:
    line = calibration_line(y, p)
    return {"brier": brier(y, p), "log_loss": log_loss(y, p), "ece": ece(y, p, bins)["ece"], "ece_bins": bins,
            "cal_intercept": line["intercept"], "cal_slope": line["slope"], "o_e": observed_expected(y, p),
            "mean_pd": float(np.mean(p)), "bad_rate": float(np.mean(y))}


def confusion(y, p, cutoff: float, fp_cost: float = 1.0, fn_cost: float = 1.0) -> dict:
    """Decision at a PD cutoff: refuse when p >= cutoff. Positive class = bad (1)."""
    y, p = _arrays(y, p)
    refuse = p >= cutoff
    tp, fp = int((refuse & (y == 1)).sum()), int((refuse & (y == 0)).sum())
    fn, tn = int((~refuse & (y == 1)).sum()), int((~refuse & (y == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    return {"cutoff": cutoff, "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": precision, "recall": recall,
            "specificity": tn / (tn + fp) if tn + fp else float("nan"),
            "f1": 2 * precision * recall / (precision + recall) if tp else 0.0,
            "approval_rate": float((~refuse).mean()), "cost": fp * fp_cost + fn * fn_cost}


def paired_bootstrap(y, p_a, p_b, metric=auc, n: int = 1000, seed: int = 0) -> dict:
    """CI of metric(b) - metric(a) resampling the SAME rows for both models (paired)."""
    y, p_a = _arrays(y, p_a)
    p_b = np.asarray(p_b, dtype=float)
    rng = np.random.default_rng(seed)
    deltas = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if 0 < y[i].sum() < len(i):
            deltas.append(metric(y[i], p_b[i]) - metric(y[i], p_a[i]))
    deltas = np.asarray(deltas)
    return {"delta": float(metric(y, p_b) - metric(y, p_a)), "ci95": [float(np.quantile(deltas, 0.025)),
            float(np.quantile(deltas, 0.975))], "resamples": int(len(deltas)), "seed": seed}


def bootstrap_ci(y, p, metric=auc, n: int = 500, seed: int = 0) -> list:
    y, p = _arrays(y, p)
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if 0 < y[i].sum() < len(i):
            values.append(metric(y[i], p[i]))
    return [float(np.quantile(values, 0.025)), float(np.quantile(values, 0.975))]


# ------------------------------------------------------------------ stability (PSI / CSI)

def reference_edges(reference, bins: int = 10) -> np.ndarray:
    """Quantile cut points of the reference only, closed by -inf and +inf so no value falls outside."""
    ref = np.asarray(reference, dtype=float)
    ref = ref[~np.isnan(ref)]
    inner = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)[1:-1]))
    return np.concatenate(([-np.inf], inner, [np.inf]))


def bucket(values, edges) -> np.ndarray:
    """Bucket index with right-closed bins (a, b]; NaN goes to the extra last bucket ('missing')."""
    v = np.asarray(values, dtype=float)
    idx = np.clip(np.searchsorted(edges, v, side="left") - 1, 0, len(edges) - 2)
    return np.where(np.isnan(v), len(edges) - 1, idx)


def _counts(values, edges):
    return np.bincount(bucket(values, edges), minlength=len(edges)).astype(float)


def psi(reference, current, bins: int = 10, edges=None, alpha: float = 0.5, min_n: int = 100) -> dict:
    """Population stability index with fixed reference bins, a missing bucket and normalised smoothing.

    PSI = sum_i (c_i - r_i) ln(c_i / r_i), where r_i and c_i are shares after adding ``alpha`` to every
    bucket count and renormalising (so empty buckets do not explode and shares still sum to 1).
    Bins come from the reference only and are reused for every window. ``reliable`` is False when
    either sample is smaller than ``min_n``. Thresholds 0.10 / 0.25 are screening heuristics.
    """
    edges = reference_edges(reference, bins) if edges is None else np.asarray(edges, dtype=float)
    r_counts, c_counts = _counts(reference, edges), _counts(current, edges)
    r = (r_counts + alpha) / (r_counts.sum() + alpha * len(r_counts))
    c = (c_counts + alpha) / (c_counts.sum() + alpha * len(c_counts))
    value = float(np.sum((c - r) * np.log(c / r)))
    labels = [f"({edges[i]:.4g}, {edges[i + 1]:.4g}]" for i in range(len(edges) - 1)] + ["missing"]
    return {"psi": value, "reliable": bool(r_counts.sum() >= min_n and c_counts.sum() >= min_n),
            "n_reference": int(r_counts.sum()), "n_current": int(c_counts.sum()),
            "table": [{"bucket": lab, "ref_share": float(a), "cur_share": float(b)} for lab, a, b in zip(labels, r, c)]}


def psi_categorical(reference, current, alpha: float = 0.5) -> dict:
    """PSI for categories: the reference vocabulary plus 'unknown' for unseen categories and 'missing'."""
    ref = ["missing" if v is None else str(v) for v in reference]
    cur = ["missing" if v is None else str(v) for v in current]
    vocab = sorted(set(ref)) + ["unknown"]
    known = set(ref)
    cur = [v if v in known else "unknown" for v in cur]
    r_counts = np.array([ref.count(v) for v in vocab], dtype=float)
    c_counts = np.array([cur.count(v) for v in vocab], dtype=float)
    r = (r_counts + alpha) / (r_counts.sum() + alpha * len(vocab))
    c = (c_counts + alpha) / (c_counts.sum() + alpha * len(vocab))
    return {"psi": float(np.sum((c - r) * np.log(c / r))), "unknown_share": float(c_counts[-1] / max(c_counts.sum(), 1))}


def psi_level(value: float, warn: float = 0.10, alert: float = 0.25) -> str:
    return "ALERT" if value >= alert else "WARN" if value >= warn else "OK"


# ------------------------------------------------------------------ WoE / IV

def woe_iv(x, y, edges=None, bins: int = 6, alpha: float = 0.5) -> dict:
    """Weight of evidence and information value by bin, fitted on the data passed (the TRAIN set).

    Convention: WoE_i = ln(good_share_i / bad_share_i), so positive WoE = safer than average;
    IV = sum_i (good_share_i - bad_share_i) WoE_i >= 0. ``alpha`` is added to good and bad counts of
    every bin (including 'missing') before taking shares. A sample with a single class has no
    defined WoE and raises. Monotonic WoE is a modelling preference, not evidence of causation.
    """
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if not np.isin(y, (0.0, 1.0)).all():
        raise ValueError("y must be 0/1 with 1 = bad")
    if y.sum() == 0 or y.sum() == len(y):
        raise ValueError("WoE needs both goods and bads")
    edges = reference_edges(x, bins) if edges is None else np.asarray(edges, dtype=float)
    idx = bucket(x, edges)
    nb = len(edges)
    bad = np.bincount(idx, weights=y, minlength=nb) + alpha
    good = np.bincount(idx, weights=1 - y, minlength=nb) + alpha
    g, b = good / good.sum(), bad / bad.sum()
    woe = np.log(g / b)
    iv = float(np.sum((g - b) * woe))
    labels = [f"({edges[i]:.4g}, {edges[i + 1]:.4g}]" for i in range(nb - 1)] + ["missing"]
    return {"iv": iv, "edges": edges.tolist(),
            "table": [{"bin": lab, "n": int(np.sum(idx == i)), "bad_rate": float((bad[i] - alpha) / max(np.sum(idx == i), 1)),
                       "woe": float(w)} for i, (lab, w) in enumerate(zip(labels, woe))]}


def woe_transform(x, fitted: dict) -> np.ndarray:
    """Apply WoE fitted on TRAIN to any window. Bins and values are frozen; nothing is refitted."""
    x = np.asarray(x, dtype=float)
    edges = np.asarray(fitted["edges"])
    woe = np.array([row["woe"] for row in fitted["table"]])
    return woe[bucket(x, edges)]


def hazard_to_horizon(p_period: float, periods: int) -> float:
    """Cumulative PD over ``periods`` ONLY under a constant, independent per-period hazard: 1 - (1 - p)^t.

    Didactic bridge, not a calibration: a monthly PD fitted on one population is not an annual PD
    of another. Multiplying by 12 is wrong (it can exceed 1 and ignores survival).
    """
    if not 0 <= p_period <= 1 or periods < 0:
        raise ValueError("p in [0, 1] and periods >= 0")
    return 1 - (1 - p_period) ** periods


def finite(value):
    return None if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))) else value
