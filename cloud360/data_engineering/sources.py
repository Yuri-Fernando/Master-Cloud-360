"""Synthetic integrated case: raw sources whose point-in-time features are KNOWN, so Gold can be checked.

The truth is the credit lab's own cohort generator (``credit_risk.synthetic.cohort``): every application already
has the five scorecard features and a 12-month default label. Here those features are *decomposed* into the raw
facts a real lake would receive, and the Spark pipeline must *recompose* them without leakage:

- applications  -> paginated nested JSON served by a local REST mock (income and debt in BRL/month, tenure)
                   debt_ratio = monthly_debt_brl / monthly_income_brl ; income_k = monthly_income_brl * 12 / 1000
- statements    -> Parquet: card statements; utilization = balance/limit of the LAST statement strictly before
                   the application; one statement AFTER the application is a leakage trap.
- payments      -> CDC change events (I/U/D, seq, op_ts) in batches: delinquencies = count of payments due in the
                   730 days before the application with final dpd >= 30. Traps: insert-then-update, insert-then-
                   delete, exact duplicates, late batches, post-application delinquencies.
- outcomes      -> CSV: default_12m, event_month, maturity_month (the label; never a feature).

Defects injected on purpose (counted, so reconciliation can prove each is handled): duplicate request ids,
schema drift (amounts become strings + a new ``channel`` field from a page on), invalid records for quarantine,
HTTP 429 with Retry-After, HTTP 500, a repeated page.

All synthetic; seeds fixed; timestamps persisted in UTC; business dates computed in America/Sao_Paulo.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from cloud360.credit_risk import synthetic

EPOCH = datetime(2025, 1, 1, tzinfo=timezone.utc)
LOOKBACK_DAYS = 730
DPD_DELINQUENT = 30


def _month_start(month: int) -> datetime:
    year, mon = divmod(month, 12)
    return EPOCH.replace(year=EPOCH.year + year, month=mon + 1)


def truth(months: int, rows_per_month: int, seed: int) -> pd.DataFrame:
    """Applications with known features and labels (the oracle Gold is compared against)."""
    frame = synthetic.history(range(months), rows_per_month, seed)
    # Contract of this lab: one application per customer. The cohort generator draws customer seeds with
    # replacement from 1e9, so at 100k rows ~5 customers collide (birthday bound) and the Gold, which correctly
    # joins statements/payments by customer point-in-time, then legitimately differs from this per-request oracle.
    # Re-draw only the colliding ones from a disjoint namespace; the count is reported in the manifest.
    dup = frame["customer"].duplicated(keep="first")
    frame.attrs["customer_collisions_reassigned"] = int(dup.sum())
    if dup.any():
        frame.loc[dup, "customer"] = [hashlib.sha256(f"dedup:{seed}:{rid}".encode()).hexdigest()[:16]
                                      for rid in frame.loc[dup, "request_id"]]
    assert frame["customer"].is_unique
    rng = np.random.default_rng(seed + 1)
    start = np.array([_month_start(int(m)).timestamp() for m in frame["application_month"]])
    frame["applied_at"] = pd.to_datetime(start + rng.uniform(0, 27 * 86400, len(frame)), unit="s", utc=True).floor("s")
    return frame


def _money(values) -> np.ndarray:
    return np.round(np.asarray(values, dtype=float), 2)


def applications(frame: pd.DataFrame, seed: int) -> tuple[list[dict], dict]:
    rng = np.random.default_rng(seed + 2)
    income = _money(frame["income_k"] * 1000 / 12)
    debt = _money(frame["debt_ratio"] * income)
    records = []
    for i, row in enumerate(frame.itertuples(index=False)):
        records.append({"request_id": row.request_id, "customer_id": row.customer,
                        "applied_at": row.applied_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "applicant": {"income": {"monthly_brl": float(income[i])}, "tenure_years": round(float(row.tenure_years), 6)},
                        "liabilities": {"monthly_debt_brl": float(debt[i])}, "group": row.group})
    n = len(records)
    invalid = rng.choice(n, max(1, n // 200), replace=False)
    for k, idx in enumerate(invalid):
        bad = dict(records[idx], applicant=dict(records[idx]["applicant"]))
        bad["applicant"] = {"income": {"monthly_brl": -1.0 if k % 2 else None}, "tenure_years": records[idx]["applicant"]["tenure_years"]}
        records[idx] = bad
    dup_idx = rng.choice(n, max(1, n // 50), replace=False)
    duplicates = [dict(records[i]) for i in dup_idx]
    stream = records + duplicates
    order = rng.permutation(len(stream))
    stream = [stream[i] for i in order]
    return stream, {"applications": n, "invalid_injected": int(len(invalid)),
                    "invalid_request_ids": sorted(frame["request_id"].iloc[invalid].tolist()),
                    "duplicates_injected": int(len(duplicates))}


def pages(stream: list[dict], page_size: int, drift_from_page: int) -> list[list[dict]]:
    out = []
    for p, start in enumerate(range(0, len(stream), page_size)):
        page = []
        for rec in stream[start:start + page_size]:
            rec = json.loads(json.dumps(rec))
            if p >= drift_from_page:  # schema drift: amounts as strings + new optional field
                inc = rec["applicant"]["income"]["monthly_brl"]
                rec["applicant"]["income"]["monthly_brl"] = None if inc is None else f"{inc:.2f}"
                rec["liabilities"]["monthly_debt_brl"] = f"{rec['liabilities']['monthly_debt_brl']:.2f}"
                rec["channel"] = "mobile" if int(rec["request_id"][:2], 16) % 2 else "branch"
            page.append(rec)
        out.append(page)
    return out


def statements(frame: pd.DataFrame, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed + 3)
    n = len(frame)
    applied = frame["applied_at"].astype("int64").to_numpy() // 10**9
    limit = rng.choice([1500.0, 3000.0, 5000.0, 8000.0, 12000.0, 20000.0], n)
    rows = []
    for k in range(1, 5):  # 4 statements before; k=1 is the latest before the application
        util = frame["utilization"].to_numpy() if k == 1 else rng.beta(2, 3, n) * 1.2
        ts = applied - k * 30 * 86400 + rng.integers(1, 20 * 3600, n) * (1 if k > 1 else -1) - (0 if k > 1 else 3600)
        rows.append(pd.DataFrame({"customer_id": frame["customer"], "request_ref": frame["request_id"],
                                  "statement_ts": ts, "limit_brl": limit, "balance_brl": util * limit}))
    trap_util = np.clip(frame["utilization"].to_numpy() + 0.4, 0, 1.5)  # after the application: must not be used
    rows.append(pd.DataFrame({"customer_id": frame["customer"], "request_ref": frame["request_id"],
                              "statement_ts": applied + 10 * 86400, "limit_brl": limit, "balance_brl": trap_util * limit}))
    out = pd.concat(rows, ignore_index=True)
    out["statement_ts"] = pd.to_datetime(out["statement_ts"], unit="s", utc=True)
    out["statement_id"] = [hashlib.sha256(f"{r}:{t}".encode()).hexdigest()[:20] for r, t in zip(out["request_ref"], out["statement_ts"].astype("int64"))]
    return out.drop(columns="request_ref")


def payment_events(frame: pd.DataFrame, seed: int, batches: int = 6) -> tuple[pd.DataFrame, dict]:
    """CDC events. Final state (latest seq per payment_id, deletes removed) reproduces ``delinquencies``."""
    rng = np.random.default_rng(seed + 4)
    applied = frame["applied_at"].astype("int64").to_numpy() // 10**9
    deliq = frame["delinquencies"].to_numpy().astype(int)
    events, seq = [], 0
    stats = {"insert_then_update": 0, "insert_then_delete": 0, "duplicates": 0, "late_events": 0, "post_application_traps": 0}
    for i in range(len(frame)):
        n_pay = max(24, deliq[i])
        bad = set(rng.choice(n_pay, deliq[i], replace=False).tolist()) if deliq[i] else set()
        due = applied[i] - np.sort(rng.integers(1 * 86400, (LOOKBACK_DAYS - 1) * 86400, n_pay))[::-1]
        cust = frame["customer"].iat[i]
        for j in range(n_pay):
            pid = f"{frame['request_id'].iat[i]}-{j:02d}"
            dpd = int(rng.integers(DPD_DELINQUENT, 120)) if j in bad else int(rng.integers(0, DPD_DELINQUENT))
            if j in bad and rng.random() < 0.05:  # first seen as on time, corrected later
                seq += 1; events.append((pid, cust, due[j], 0, "I", seq))
                seq += 1; events.append((pid, cust, due[j], dpd, "U", seq)); stats["insert_then_update"] += 1
            else:
                seq += 1; events.append((pid, cust, due[j], dpd, "I", seq))
        if rng.random() < 0.02:  # spurious delinquent record, later deleted
            pid = f"{frame['request_id'].iat[i]}-x"
            seq += 1; events.append((pid, cust, applied[i] - 40 * 86400, 60, "I", seq))
            seq += 1; events.append((pid, cust, applied[i] - 40 * 86400, 60, "D", seq)); stats["insert_then_delete"] += 1
        if rng.random() < 0.10:  # delinquency AFTER the application: leakage trap
            seq += 1; events.append((f"{frame['request_id'].iat[i]}-p", cust, applied[i] + 20 * 86400, 45, "I", seq))
            stats["post_application_traps"] += 1
    ev = pd.DataFrame(events, columns=["payment_id", "customer_id", "due_ts", "dpd", "op", "seq"])
    ev["due_ts"] = pd.to_datetime(ev["due_ts"], unit="s", utc=True)
    ev["op_ts"] = EPOCH + pd.to_timedelta(ev["seq"], unit="s")
    dups = ev.sample(frac=0.01, random_state=seed)
    stats["duplicates"] = len(dups)
    ev = pd.concat([ev, dups], ignore_index=True)
    ev["batch"] = np.minimum((ev["seq"].rank(method="first") * batches / (len(ev) + 1)).astype(int), batches - 1)
    late = ev.sample(frac=0.01, random_state=seed + 1).index
    before = ev.loc[late, "batch"].copy()
    ev.loc[late, "batch"] = np.minimum(before + 2, batches - 1)
    stats["late_events"] = int((ev.loc[late, "batch"] != before).sum())
    # out-of-order on purpose: for half of the multi-event payments (I->U, I->D) the OLD insert arrives in a later
    # batch than its correction, so "last arrival wins" would resurrect stale state; seq ordering must not.
    multi = ev.groupby("payment_id")["seq"].transform("nunique") > 1
    firsts = ev[multi & (ev["op"] == "I")]
    chosen = firsts[firsts["payment_id"].map(lambda p: int(hashlib.sha256(p.encode()).hexdigest()[:2], 16) % 2 == 0)]
    last_batch = ev[multi].groupby("payment_id")["batch"].max()
    target = np.minimum(chosen["payment_id"].map(last_batch).to_numpy() + 1, batches - 1)
    moved = target > ev.loc[chosen.index, "batch"].to_numpy()
    ev.loc[chosen.index[moved], "batch"] = target[moved]
    stats["out_of_order_inserts"] = int(moved.sum())
    stats["events"] = len(ev)
    return ev, stats


def outcomes(frame: pd.DataFrame) -> pd.DataFrame:
    return frame[["request_id", synthetic.TARGET, "event_month", "maturity_month", "application_month"]].copy()


def build(work: Path, months: int = 4, rows_per_month: int = 25_000, seed: int = 360, page_size: int = 1000) -> dict:
    """Write all sources under ``work/sources`` and return the manifest (counts, injected defects, fingerprints)."""
    src = work / "sources"
    src.mkdir(parents=True, exist_ok=True)
    frame = truth(months, rows_per_month, seed)
    stream, app_stats = applications(frame, seed)
    drift_from_page = max(1, len(stream) // page_size // 2)
    pages_ = pages(stream, page_size, drift_from_page=drift_from_page)
    (src / "rest_pages.json").write_text(json.dumps(pages_), encoding="utf-8")
    st = statements(frame, seed)
    # Spark 3.5 rejects pandas' default TIMESTAMP(NANOS) Parquet type: write microseconds (interop finding)
    st.to_parquet(src / "statements.parquet", index=False, coerce_timestamps="us", allow_truncated_timestamps=True)
    ev, cdc_stats = payment_events(frame, seed)
    (src / "payments_cdc").mkdir(exist_ok=True)
    for b, part in ev.groupby("batch"):
        part.drop(columns="batch").sort_values("seq").to_json(src / "payments_cdc" / f"batch_{b:02d}.jsonl", orient="records", lines=True, date_format="iso")
    outcomes(frame).to_csv(src / "outcomes.csv", index=False)
    oracle = frame[["request_id", *synthetic.FEATURES, synthetic.TARGET, "group", "application_month", "applied_at"]]
    oracle.to_parquet(work / "oracle.parquet", index=False)  # host-only, never mounted as a pipeline input
    manifest = {"seed": seed, "months": months, "rows_per_month": rows_per_month, "applications": len(frame),
                "customer_collisions_reassigned": frame.attrs.get("customer_collisions_reassigned", 0),
                "rest": {"pages": len(pages_), "page_size": page_size, "drift_from_page": drift_from_page, "records_served": len(stream), **{k: v for k, v in app_stats.items() if k != "invalid_request_ids"}},
                "statements": len(st), "payments_cdc": cdc_stats, "outcomes": len(frame),
                "oracle_fingerprint": synthetic.fingerprint(frame[["request_id", *synthetic.FEATURES]]),
                "timezone": {"persisted": "UTC", "business": "America/Sao_Paulo"}}
    (src / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (work / "invalid_ids.json").write_text(json.dumps(app_stats["invalid_request_ids"]), encoding="utf-8")
    return manifest
