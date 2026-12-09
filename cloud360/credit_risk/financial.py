"""Financial view of a credit model with ONE horizon at a time. All monetary inputs are illustrative.

EL = PD x LGD x EAD holds only when the three share the same horizon and population. The lab family's
PD is 12-month; RiskCredit's PD is next-month; the IFRS17_Risk ECL is lifetime on its own synthetic
panel. They are reported side by side and never added together.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd


def expected_loss(pd_values, lgd, ead) -> np.ndarray:
    return np.asarray(pd_values, float) * np.asarray(lgd, float) * np.asarray(ead, float)


def ead_revolving(limit, drawn, ccf: float) -> np.ndarray:
    """EAD of a revolving line = drawn balance + CCF x undrawn limit."""
    drawn = np.clip(np.asarray(drawn, float), 0, None)
    return drawn + ccf * np.clip(np.asarray(limit, float) - drawn, 0, None)


def cutoff_curve(y, pd_values, ead, lgd: float, margin_rate: float, cutoffs) -> list[dict]:
    """Approve when PD < cutoff. Expected figures use PD; realised loss uses the matured label.

    margin is revenue net of funding on EAD over the same horizon, before opex, capital and taxes.
    """
    y, p, ead = np.asarray(y, float), np.asarray(pd_values, float), np.asarray(ead, float)
    rows = []
    for c in cutoffs:
        ok = p < c
        n = int(ok.sum())
        el = float(np.sum(p[ok] * lgd * ead[ok]))
        realised = float(np.sum(y[ok] * lgd * ead[ok]))
        margin = float(np.sum((1 - y[ok]) * margin_rate * ead[ok]))
        rows.append({"cutoff": float(c), "approval_rate": n / len(p), "bad_rate_approved": float(y[ok].mean()) if n else None,
                     "expected_loss": el, "realised_loss": realised, "margin_on_goods": margin,
                     "result_before_costs": margin - realised})
    return rows


def decompose_el_change(pd0, ead0, pd1, ead1, lgd: float) -> dict:
    """Split EL1 - EL0 into a PD effect and an EAD effect (two-factor Shapley: average of both orders)."""
    pd0, ead0, pd1, ead1 = (np.asarray(v, float) for v in (pd0, ead0, pd1, ead1))
    el0, el1 = np.sum(pd0 * lgd * ead0), np.sum(pd1 * lgd * ead1)
    pd_effect = 0.5 * (np.sum((pd1 - pd0) * lgd * ead0) + np.sum((pd1 - pd0) * lgd * ead1))
    ead_effect = 0.5 * (np.sum(pd0 * lgd * (ead1 - ead0)) + np.sum(pd1 * lgd * (ead1 - ead0)))
    return {"el0": float(el0), "el1": float(el1), "delta": float(el1 - el0), "pd_effect": float(pd_effect),
            "ead_effect": float(ead_effect), "check": float(el1 - el0 - pd_effect - ead_effect)}


def portfolio_loss_distribution(pd_values, lgd, ead, rho: float, sims: int = 20000, seed: int = 0) -> dict:
    """One-factor Gaussian copula (Vasicek): default if sqrt(rho) Z + sqrt(1-rho) e < Phi^-1(PD).

    The expected loss does not depend on rho; the tail does. VaR = quantile of the loss; ES/CVaR = mean
    loss beyond VaR (computed on the simulated sample, so the discrete mass at VaR is included once).
    """
    from scipy.stats import norm

    p, ead = np.asarray(pd_values, float), np.asarray(ead, float)
    threshold = norm.ppf(np.clip(p, 1e-9, 1 - 1e-9))
    rng = np.random.default_rng(seed)
    losses = np.empty(sims)
    exposure = lgd * ead
    for start in range(0, sims, 500):
        k = min(500, sims - start)
        z = rng.standard_normal((k, 1))
        eps = rng.standard_normal((k, len(p)))
        defaults = np.sqrt(rho) * z + np.sqrt(1 - rho) * eps < threshold
        losses[start:start + k] = defaults @ exposure
    out = {"rho": rho, "sims": sims, "expected_loss_analytic": float(np.sum(p * exposure)),
           "mean_simulated": float(losses.mean())}
    for q in (0.99, 0.999):
        var = float(np.quantile(losses, q))
        out[f"var_{q}"] = var
        out[f"es_{q}"] = float(losses[losses >= var].mean())
    return out


def kupiec_pof(exceptions: int, observations: int, coverage: float) -> dict:
    """Kupiec proportion-of-failures LR test for a VaR model (not a test of PD calibration)."""
    from scipy.stats import chi2

    x, n, p = exceptions, observations, 1 - coverage
    phat = x / n
    def ll(q):
        return (n - x) * np.log(max(1 - q, 1e-300)) + x * np.log(max(q, 1e-300))
    lr = -2 * (ll(p) - (ll(phat) if 0 < x < n else 0.0))
    return {"lr": float(lr), "p_value": float(1 - chi2.cdf(lr, 1)), "expected": n * p, "observed": x}


def ifrs17_panel(pinned) -> dict:
    """Read the lifetime ECL engine's own outputs at its pin. Synthetic panel, its own currency units."""
    import json

    base = "credit-risk-ecl-engine/reports/lifetime"
    summary = json.loads(pinned.read(f"{base}/summary.json").decode("utf-8"))
    bench = pd.read_csv(io.BytesIO(pinned.read(f"{base}/lifetime_pd_benchmark.csv")))
    return {"source": f"IFRS17_Risk@{pinned.pin[:12]}:{base}", "population": "synthetic panel of the IFRS17_Risk repo",
            "horizon": "lifetime (12-48 months)", "not_comparable_with": ["RiskCredit next-month PD", "lab 12-month PD"],
            "summary": summary, "lifetime_pd_benchmark": bench.to_dict("records")}
