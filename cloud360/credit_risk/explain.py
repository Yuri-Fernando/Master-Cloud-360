"""SHAP for the frozen RiskCredit champion, offline: additivity, global/local views and explanation drift.

Choices, stated once:
- ``TreeExplainer`` with ``feature_perturbation="interventional"`` and a FIXED background sampled from
  TRAIN with a seed. Interventional SHAP breaks feature dependence (it asks "what if this feature took
  background values"), so correlated features share credit in a way that is not causal.
- Explained output = the booster margin (log-odds). Additivity holds on that scale:
  base_value + sum(phi) = margin. PD = sigmoid(margin). Individual SHAP values are NOT probability
  contributions and must not be summed as such; sigmoid(base_value) is not the mean PD.
- Explanations run in batch on a deterministic sample, never per online request.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from cloud360.credit_risk import metrics as m


def sigmoid(z):
    return 1 / (1 + np.exp(-np.asarray(z, dtype=float)))


class _ScalarBaseScore:
    """Scoped patch: XGBoost 3.x serialises base_score as a vector ("[2.21E-1]") and shap 0.49 calls float()
    on it. While building the explainer, shap's UBJSON decoder returns the single value as a scalar string.
    The model bytes and the booster are untouched; the additivity check against the booster's own margin
    is what proves the explainer describes the same model."""

    def __enter__(self):
        from shap.explainers import _tree

        self.module, self.original = _tree, _tree.decode_ubjson_buffer
        self.seen = None

        def decode(fd):
            model = self.original(fd)
            params = model["learner"]["learner_model_param"]
            value = params.get("base_score", "")
            if isinstance(value, str) and value.startswith("["):
                parts = value.strip("[]").split(",")
                if len(parts) != 1:
                    raise ValueError("multi-output base_score is not supported here")
                self.seen = value
                params["base_score"] = parts[0]
            return model

        _tree.decode_ubjson_buffer = decode
        return self

    def __exit__(self, *exc):
        self.module.decode_ubjson_buffer = self.original
        return False


class Explainer:
    def __init__(self, champion, background_raw: pd.DataFrame, size: int = 100, seed: int = 0):
        import shap

        self.champion = champion
        sample = background_raw.sample(n=min(size, len(background_raw)), random_state=seed)
        self.background = champion.frame(sample)
        self.background_ids = sample.index.tolist()
        with _ScalarBaseScore() as patch:
            self.explainer = shap.TreeExplainer(champion.booster, data=self.background,
                                                feature_perturbation="interventional", model_output="raw")
        self.compat = {"base_score_serialised": patch.seen, "patched_only_while_loading": True}
        self.base_value = float(np.ravel(self.explainer.expected_value)[0])
        self.config = {"explainer": "TreeExplainer", "shap_version": shap.__version__,
                       "feature_perturbation": "interventional", "model_output": "raw (log-odds margin)",
                       "background_rows": len(self.background), "background_seed": seed, "background_source": "train",
                       **self.compat}

    def explain(self, raw: pd.DataFrame) -> dict:
        frame = self.champion.frame(raw)
        if list(frame.columns) != self.champion.features:
            raise ValueError("feature order differs from the model schema")
        phi = np.asarray(self.explainer.shap_values(frame, check_additivity=True))
        margin = self.champion.margin(raw)
        recon = self.base_value + phi.sum(axis=1)
        return {"phi": phi, "frame": frame, "margin": margin, "pd": sigmoid(margin),
                "additivity_max_abs_error": float(np.max(np.abs(recon - margin)))}


def global_importance(phi: np.ndarray, features: list[str]) -> list[dict]:
    mean_abs, signed = np.abs(phi).mean(axis=0), phi.mean(axis=0)
    order = np.argsort(-mean_abs)
    return [{"rank": r + 1, "feature": features[i], "mean_abs_shap": float(mean_abs[i]),
             "mean_signed_shap": float(signed[i])} for r, i in enumerate(order)]


def local_reasons(phi_row: np.ndarray, features: list[str], values, base: float, top: int = 4) -> dict:
    """Reason codes: features that raised the log-odds most for this applicant (positive phi)."""
    order = np.argsort(-phi_row)
    raising = [{"feature": features[i], "value": float(values[i]), "shap_logodds": float(phi_row[i])}
               for i in order[:top] if phi_row[i] > 0]
    lowering = [{"feature": features[i], "value": float(values[i]), "shap_logodds": float(phi_row[i])}
                for i in np.argsort(phi_row)[:top] if phi_row[i] < 0]
    margin = base + float(phi_row.sum())
    return {"base_logodds": base, "margin": margin, "pd": float(sigmoid(margin)),
            "raising_risk": raising, "lowering_risk": lowering}


def fictitious_profiles(champion, raw: pd.DataFrame, pd_values: np.ndarray) -> pd.DataFrame:
    """Three fictitious applicants: per-column medians of rows in low/medium/high PD bands.

    A median profile is not any real person; it is a readable representative of each band.
    """
    bands = {"low": pd_values < np.quantile(pd_values, 0.33),
             "medium": (pd_values >= np.quantile(pd_values, 0.45)) & (pd_values <= np.quantile(pd_values, 0.55)),
             "high": pd_values > np.quantile(pd_values, 0.90)}
    cols = [spec["name"] for spec in champion.schema["raw_input_features"]]
    rows = {name: raw.loc[mask, cols].median().round(0) for name, mask in bands.items()}
    return pd.DataFrame(rows).T


def explanation_drift(phi_ref: np.ndarray, phi_cur: np.ndarray, features: list[str], top: int = 8) -> dict:
    """Same model, preprocessing, scale and background; compares attribution distributions.

    Reports mean |phi| change, signed mean change, Spearman rank correlation of global importance and
    PSI of each top feature's phi distribution. A change here describes how the model USES features on
    a new population; it can come from composition (mix) alone and is not a model change or a cause.
    """
    from scipy.stats import spearmanr

    ref_imp, cur_imp = np.abs(phi_ref).mean(axis=0), np.abs(phi_cur).mean(axis=0)
    rho = float(spearmanr(ref_imp, cur_imp).statistic)
    order = np.argsort(-ref_imp)[:top]
    rows = []
    for i in order:
        rows.append({"feature": features[i], "mean_abs_ref": float(ref_imp[i]), "mean_abs_cur": float(cur_imp[i]),
                     "signed_ref": float(phi_ref[:, i].mean()), "signed_cur": float(phi_cur[:, i].mean()),
                     "phi_psi": m.psi(phi_ref[:, i], phi_cur[:, i])["psi"]})
    top_ref = [features[i] for i in np.argsort(-ref_imp)[:5]]
    top_cur = [features[i] for i in np.argsort(-cur_imp)[:5]]
    return {"rank_spearman": rho, "top5_ref": top_ref, "top5_cur": top_cur, "features": rows}


def permutation_importance_auc(champion, raw: pd.DataFrame, y: np.ndarray, features: list[str], seed: int = 0,
                               repeats: int = 3) -> list[dict]:
    """Drop in holdout AUC when one engineered feature is shuffled (model-level, not per prediction)."""
    import xgboost as xgb

    frame = champion.frame(raw)
    base = m.auc(y, champion.booster.predict(xgb.DMatrix(frame, feature_names=features)))
    rng = np.random.default_rng(seed)
    out = []
    for f in features:
        drops = []
        for _ in range(repeats):
            shuffled = frame.copy()
            shuffled[f] = rng.permutation(shuffled[f].to_numpy())
            drops.append(base - m.auc(y, champion.booster.predict(xgb.DMatrix(shuffled, feature_names=features))))
        out.append({"feature": f, "auc_drop": float(np.mean(drops))})
    return sorted(out, key=lambda r: -r["auc_drop"])


def plots(result: dict, features: list[str], base: float, profiles: dict, out_dir, drift_phi=None) -> list[str]:
    """Bar, beeswarm, waterfalls (fictitious profiles), dependence; returns file names. Public data only."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import shap

    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    exp = shap.Explanation(values=result["phi"], base_values=np.full(len(result["phi"]), base),
                           data=result["frame"].to_numpy(), feature_names=features)

    def save(name):
        plt.tight_layout()
        plt.savefig(out_dir / name, dpi=110)
        plt.close("all")
        names.append(name)

    shap.plots.bar(exp, max_display=12, show=False)
    save("shap_bar_mean_abs.png")
    shap.plots.beeswarm(exp, max_display=12, show=False)
    save("shap_beeswarm.png")
    for label, prof in profiles.items():
        e = shap.Explanation(values=prof["phi"], base_values=base, data=prof["values"], feature_names=features)
        shap.plots.waterfall(e, max_display=10, show=False)
        save(f"shap_waterfall_{label}.png")
    top = int(np.argmax(np.abs(result["phi"]).mean(axis=0)))
    shap.plots.scatter(exp[:, top], show=False)
    save("shap_dependence_top.png")
    if drift_phi is not None:
        ref, cur = np.abs(result["phi"]).mean(axis=0), np.abs(drift_phi).mean(axis=0)
        order = np.argsort(-ref)[:10][::-1]
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.barh(np.arange(len(order)) - 0.2, ref[order], height=0.4, label="referência")
        ax.barh(np.arange(len(order)) + 0.2, cur[order], height=0.4, label="população deslocada")
        ax.set_yticks(np.arange(len(order)), [features[i] for i in order])
        ax.set_xlabel("mean |SHAP| (log-odds)")
        ax.legend()
        save("shap_drift_compare.png")
    return names
