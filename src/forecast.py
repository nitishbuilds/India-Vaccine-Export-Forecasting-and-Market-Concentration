"""Expanding origins with a separate, frozen selection period."""

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import SimpleExpSmoothing

from .source import check

METHODS = ["Last", "Year ago", "Mean 6", "SES"]
VERSION = "1.0"
HORIZONS = (1, 2, 3)
RULE = "First in Last, Year ago, Mean 6, SES within 0.50 WAPE points of minimum"
ALPHA = 0.3


def predict(history, h):
    # Fixed smoothing and initial level avoid fitting on future data.
    fit = SimpleExpSmoothing(history, initialization_method="known", initial_level=history[0]).fit(
        smoothing_level=ALPHA, optimized=False
    )
    return dict(zip(METHODS, map(float, [history[-1], history[h - 13], history[-6:].mean(), fit.level[-1]])))


def metrics(actual, est):
    errors = np.abs(np.asarray(actual) - np.asarray(est))
    denom = np.abs(actual).sum()
    return dict(
        n=len(errors), mae=float(errors.mean()), wape=float(100 * errors.sum() / denom) if denom else None
    )


def rolling(series, start="2023-01", minimum=36):
    rows = []
    for i, t in enumerate(series.index):
        if t < start:
            continue
        for h in HORIZONS:
            past = series.iloc[: i - h + 1]
            if len(past) >= minimum:
                rows.append(
                    dict(
                        target=t,
                        h=h,
                        origin=past.index[-1],
                        actual=series.iloc[i],
                        **predict(past.to_numpy(), h),
                    )
                )
    return pd.DataFrame(rows)


def select(series):
    # Freeze the rule and ranking before loading any evaluation targets.
    valid = rolling(series.loc[:"2024-12"])
    selection = dict(version=VERSION, rule=RULE, alpha=ALPHA, cutoff="2024-12", start="2023-01", horizons={})
    for h in HORIZONS:
        rows = valid[valid.h == h]
        check(len(rows) == 24, "Insufficient validation history")
        scores = {m: metrics(rows.actual, rows[m]) for m in METHODS}
        best = min(x["wape"] for x in scores.values())
        choice = next(m for m in METHODS if scores[m]["wape"] <= best + 0.50)
        selection["horizons"][str(h)] = dict(method=choice, validation=scores)
    return selection


def band(point, past):
    if len(past) < 20:
        return dict(low=None, high=None, support=len(past))
    lo, hi = np.quantile(past, [0.1, 0.9])
    return dict(low=max(0.0, float(point + lo)), high=max(0.0, float(point + hi)), support=len(past))


def timing(target, issue):
    now = issue[:7]
    return "Elapsed estimate" if target < now else "Current month" if target == now else "Forward forecast"


def analyse(series, lock, issued):
    check(lock["version"] == VERSION and lock["alpha"] == ALPHA and lock["rule"] == RULE, "Method lock changed")
    history = rolling(series)
    # Compare identical evaluation targets after removing 2020 and 2021.
    short = rolling(series.loc["2022-01":"2026-10"], start="2025-03")
    scores, errors, forecasts = [], [], []
    for h in HORIZONS:
        method = lock["horizons"][str(h)]["method"]
        rows = history[history.h == h].copy()
        rows["error"] = rows.actual - rows[method]
        test = rows[rows.target.between("2025-01", "2026-10")]
        hits = []
        for _, r in test.iterrows():
            # A multi-step issue cannot see errors for unresolved intermediate months.
            past = rows.loc[rows.target <= r.origin, "error"]
            limits = band(r[method], past)
            hit = None if len(past) < 20 else bool(limits["low"] <= r.actual <= limits["high"])
            if hit is not None:
                hits.append(hit)
            errors.append(
                dict(
                    h=h,
                    target=r.target,
                    error=r.error,
                    inside=hit,
                    review=bool(abs(r.error) > past.abs().quantile(0.95)),
                    **limits,
                )
            )
        cut = short[short.h == h]
        paired = test[test.target.isin(cut.target)]
        for m in METHODS:
            scores.append(
                dict(
                    h=h,
                    method=m,
                    selected=m == method,
                    **metrics(test.actual, test[m]),
                    full_common=metrics(paired.actual, paired[m])["wape"],
                    since_2022=metrics(cut.actual, cut[m])["wape"],
                )
            )
        target = str(pd.Period(series.index[-1], freq="M") + h)
        point = predict(series.to_numpy(), h)[method]
        forecasts.append(
            dict(
                h=h,
                target=target,
                method=method,
                point=point,
                **band(point, rows.error),
                timing=timing(target, issued),
                coverage=float(np.mean(hits)) if hits else None,
                scored=len(hits),
            )
        )
    return scores, errors, forecasts


def update_ledger(old, series, forecasts, issued, fingerprint):
    ledger = [x.copy() for x in old]
    for row in ledger:
        target = row["target"]
        if target in series and "first_actual" not in row:
            row.update(first_actual=series[target], first_seen=issued, error=series[target] - row["point"])
    # Idempotence is per release. Restoring an earlier vintage is also a new event.
    if not ledger or ledger[-1]["fingerprint"] != fingerprint:
        for f in forecasts:
            ledger.append(
                dict(issue=issued, cutoff=series.index[-1], fingerprint=fingerprint, version=VERSION, **f)
            )
    return ledger
