from __future__ import annotations

import numpy as np
import pandas as pd

from src.storage.csv_store import CsvStore
from src.storage.schema import SECTOR_STRENGTH_COLUMNS
from src.utils.numbers import finite_mean, sanitize_rate


def _prepare_price_returns(prices: pd.DataFrame) -> pd.DataFrame:
    hist = prices.copy()
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.sort_values(["symbol", "date"])
    hist["close"] = pd.to_numeric(hist["close"], errors="coerce")
    hist["ret_5d"] = hist.groupby("symbol")["close"].pct_change(5)
    hist["ret_20d"] = hist.groupby("symbol")["close"].pct_change(20)
    for col, lag in (("ret_5d", 5), ("ret_20d", 20)):
        lag_close = hist.groupby("symbol")["close"].shift(lag)
        hist.loc[(lag_close <= 0) | lag_close.isna(), col] = np.nan
        hist[col] = hist[col].replace([np.inf, -np.inf], np.nan)
    return hist


def _sector_metrics_for_date(
    trade_date: pd.Timestamp,
    prices: pd.DataFrame,
    indicators: pd.DataFrame,
    stocks: pd.DataFrame,
    hist: pd.DataFrame,
) -> pd.DataFrame:
    px = hist[hist["date"] == trade_date].copy()
    ind = indicators[indicators["date"] == trade_date].copy()
    merged = px.merge(ind, on=["symbol", "date"], how="inner", suffixes=("", "_ind"))
    merged = merged.merge(stocks[["symbol", "sector"]], on="symbol", how="left")
    merged["sector"] = merged["sector"].fillna("未分類")
    merged["is_new_high"] = merged["close"] >= pd.to_numeric(merged.get("high_20d"), errors="coerce")
    merged["volume_ratio_20d"] = pd.to_numeric(merged.get("volume_ratio_20d"), errors="coerce")

    rows = []
    for sector, g in merged.groupby("sector"):
        ret5_raw = finite_mean(g["ret_5d"]) if "ret_5d" in g.columns else float("nan")
        ret20_raw = finite_mean(g["ret_20d"]) if "ret_20d" in g.columns else float("nan")
        ret5 = sanitize_rate(ret5_raw)
        ret20 = sanitize_rate(ret20_raw)
        ret5_for_score = ret5 if ret5 is not None else 0.0
        valid_ret5 = g["ret_5d"].replace([np.inf, -np.inf], np.nan)
        valid_n = int(valid_ret5.notna().sum())
        total_n = len(g)
        if valid_n < max(2, int(total_n * 0.3)):
            ret_quality = "insufficient"
        elif ret5 is None:
            ret_quality = "abnormal"
        else:
            ret_quality = "ok"
        advance = (valid_ret5 > 0).mean() if len(g) else 0
        new_high_ratio = g["is_new_high"].mean() if len(g) else 0
        vol_ratio = g["volume_ratio_20d"].mean()
        score = 0.4 * ret5_for_score + 0.3 * new_high_ratio + 0.3 * advance
        rows.append(
            {
                "date": trade_date.strftime("%Y-%m-%d"),
                "sector": sector,
                "avg_return_5d": ret5 if ret5 is not None else np.nan,
                "avg_return_5d_quality": ret_quality,
                "avg_return_20d": ret20 if ret20 is not None else np.nan,
                "advance_ratio": advance,
                "new_high_20d_ratio": new_high_ratio,
                "volume_ratio_20d": vol_ratio,
                "_score": score,
            }
        )

    out = pd.DataFrame(rows)
    if out.empty:
        return pd.DataFrame(columns=SECTOR_STRENGTH_COLUMNS)

    out = out.sort_values("_score", ascending=False).reset_index(drop=True)
    out["rank"] = range(1, len(out) + 1)
    out = out.drop(columns=["_score"])
    return out


def calculate_sector_strength(
    store: CsvStore,
    trade_date: str | None = None,
) -> pd.DataFrame:
    prices = store.read("daily_prices.csv")
    indicators = store.read("daily_indicators.csv")
    stocks = store.read("stocks.csv")

    if prices.empty or indicators.empty:
        return pd.DataFrame(columns=SECTOR_STRENGTH_COLUMNS)

    prices["date"] = pd.to_datetime(prices["date"])
    indicators["date"] = pd.to_datetime(indicators["date"])

    if trade_date is None:
        trade_date = prices["date"].max().strftime("%Y-%m-%d")

    td = pd.Timestamp(trade_date)
    hist = _prepare_price_returns(prices)
    today_metrics = _sector_metrics_for_date(td, prices, indicators, stocks, hist)

    # 5 日前 rank
    td_5d = td - pd.Timedelta(days=7)
    available = hist["date"].unique()
    prior_dates = sorted([d for d in available if d <= td_5d])
    rank_5d_ago_map: dict[str, int] = {}
    if prior_dates:
        prior = _sector_metrics_for_date(prior_dates[-1], prices, indicators, stocks, hist)
        rank_5d_ago_map = dict(zip(prior["sector"], prior["rank"]))

    today_metrics["rank_5d_ago"] = today_metrics["sector"].map(rank_5d_ago_map)
    today_metrics["rank_change_5d"] = today_metrics["rank_5d_ago"] - today_metrics["rank"]

    # upsert 當日
    existing = store.read("sector_strength_daily.csv", SECTOR_STRENGTH_COLUMNS)
    if not existing.empty:
        existing = existing[existing["date"].astype(str) != trade_date]
        if "avg_return_5d_quality" not in existing.columns:
            existing["avg_return_5d_quality"] = "ok"
    out = pd.concat([existing, today_metrics[SECTOR_STRENGTH_COLUMNS]], ignore_index=True)
    store.write("sector_strength_daily.csv", out)
    return today_metrics
