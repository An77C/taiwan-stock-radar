from __future__ import annotations

import pandas as pd

from src.utils.numbers import sanitize_rate


def latest_per_row(per_df: pd.DataFrame) -> dict | None:
    if per_df.empty:
        return None
    df = per_df.sort_values("date")
    row = df.iloc[-1]
    return {
        "as_of_date": str(row["date"]),
        "per": sanitize_rate(row.get("per")),
        "pbr": sanitize_rate(row.get("pbr")),
        "dividend_yield": sanitize_rate(row.get("dividend_yield")),
    }


def revenue_yoy(revenue_df: pd.DataFrame) -> dict | None:
    if revenue_df.empty:
        return None
    df = revenue_df.sort_values("date").dropna(subset=["revenue"])
    if df.empty:
        return None
    latest = df.iloc[-1]
    y = int(latest["revenue_year"])
    m = int(latest["revenue_month"])
    prior = df[(df["revenue_year"] == y - 1) & (df["revenue_month"] == m)]
    if prior.empty:
        return {
            "revenue": float(latest["revenue"]),
            "revenue_month": m,
            "revenue_year": y,
            "revenue_yoy_pct": None,
            "revenue_date": str(latest["date"]),
        }
    pval = float(prior.iloc[-1]["revenue"])
    lval = float(latest["revenue"])
    yoy = sanitize_rate((lval - pval) / pval) if pval else None
    return {
        "revenue": lval,
        "revenue_month": m,
        "revenue_year": y,
        "revenue_yoy_pct": yoy,
        "revenue_date": str(latest["date"]),
    }


def latest_eps(eps_df: pd.DataFrame) -> dict | None:
    if eps_df.empty:
        return None
    df = eps_df.sort_values("date").dropna(subset=["eps"])
    if df.empty:
        return None
    row = df.iloc[-1]
    period = str(row["date"])[:7]
    return {
        "eps": sanitize_rate(row["eps"]),
        "eps_period": period,
    }
