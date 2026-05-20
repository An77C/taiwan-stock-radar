from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.storage.csv_store import CsvStore
from src.storage.schema import SIGNAL_VALIDATION_DAILY_COLUMNS
from src.utils.numbers import sanitize_rate


def previous_trading_day(prices: pd.DataFrame, trade_date: str) -> str | None:
    prices = prices.copy()
    prices["date"] = pd.to_datetime(prices["date"])
    td = pd.Timestamp(trade_date)
    prior = prices[prices["date"] < td]["date"].unique()
    if len(prior) == 0:
        return None
    return pd.Timestamp(max(prior)).strftime("%Y-%m-%d")


def _eval_outcome(signal_type: str, row: dict) -> tuple[str, str]:
    """回傳 (outcome, note)。outcome: confirmed | invalidated | pending"""
    close = row["close"]
    ma20 = row.get("ma20")
    high_20d = row.get("high_20d")
    vol_ratio = row.get("volume_ratio_20d", 1.0)
    ret_1d = row.get("return_1d", 0.0)

    if pd.isna(ma20) or pd.isna(close):
        return "pending", "指標不足"

    if signal_type == "蓄勢突破候選":
        if close < ma20:
            return "invalidated", "收盤跌破 MA20"
        if high_20d and close >= high_20d and vol_ratio > 1.05:
            return "confirmed", "放量突破 20 日高點"
        if ret_1d > 0.02:
            return "confirmed", "單日漲幅 > 2%"
        return "pending", "尚未突破或失效"

    if signal_type == "族群補漲候選":
        if close < ma20:
            return "invalidated", "收盤跌破 MA20"
        if high_20d and close >= high_20d:
            return "confirmed", "創 20 日新高（補漲反映）"
        if ret_1d > 0.015:
            return "confirmed", "單日漲幅 > 1.5%"
        return "pending", "補漲尚未完成"

    if signal_type == "轉弱預警":
        if close > ma20 and ret_1d > 0:
            return "invalidated", "站回 MA20 且收紅"
        if close < ma20 and ret_1d < -0.01:
            return "confirmed", "跌破 MA20 且續弱"
        if ret_1d < -0.02:
            return "confirmed", "單日跌幅 > 2%"
        return "pending", "轉弱訊號待確認"

    return "pending", "未知訊號類型"


def validate_previous_day(
    store: CsvStore,
    trade_date: str,
    *,
    persist: bool = True,
) -> tuple[pd.DataFrame, dict]:
    """
    以 trade_date 收盤驗證前一交易日的 forward_signals。
    回傳 (validation_df, summary_dict)。
    """
    signals = store.read("forward_signals.csv")
    prices = store.read("daily_prices.csv")
    indicators = store.read("daily_indicators.csv")

    empty_summary = {
        "signal_date": None,
        "validation_date": trade_date,
        "total": 0,
        "confirmed": 0,
        "invalidated": 0,
        "pending": 0,
        "avg_return_1d": None,
        "by_type": {},
    }

    if signals.empty or prices.empty:
        return pd.DataFrame(columns=SIGNAL_VALIDATION_DAILY_COLUMNS), empty_summary

    prices["date"] = pd.to_datetime(prices["date"])
    indicators["date"] = pd.to_datetime(indicators["date"])
    signal_date = previous_trading_day(prices, trade_date)
    if not signal_date:
        return pd.DataFrame(columns=SIGNAL_VALIDATION_DAILY_COLUMNS), empty_summary

    prev_signals = signals[signals["date"].astype(str) == signal_date]
    if prev_signals.empty:
        empty_summary["signal_date"] = signal_date
        return pd.DataFrame(columns=SIGNAL_VALIDATION_DAILY_COLUMNS), empty_summary

    td = pd.Timestamp(trade_date)
    px_today = prices.loc[prices["date"] == td, ["symbol", "close"]].copy()
    px_prev = prices.loc[prices["date"] == pd.Timestamp(signal_date), ["symbol", "close"]].copy()
    px_today["symbol"] = px_today["symbol"].astype(str)
    px_prev["symbol"] = px_prev["symbol"].astype(str)
    today_close = dict(zip(px_today["symbol"], pd.to_numeric(px_today["close"], errors="coerce")))
    prev_close = dict(zip(px_prev["symbol"], pd.to_numeric(px_prev["close"], errors="coerce")))

    ind_today = indicators[indicators["date"] == td][
        ["symbol", "ma20", "high_20d", "volume_ratio_20d"]
    ].copy()
    ind_today["symbol"] = ind_today["symbol"].astype(str)
    ind_map = ind_today.set_index("symbol") if not ind_today.empty else pd.DataFrame()

    rows = []
    now = datetime.now().isoformat(timespec="seconds")

    for _, sig in prev_signals.iterrows():
        sym = str(sig["symbol"])
        if sym not in today_close or pd.isna(today_close[sym]):
            continue

        merged: dict = {"symbol": sym, "close": float(today_close[sym])}
        entry = prev_close.get(sym)
        if entry is not None and not pd.isna(entry) and entry != 0:
            merged["return_1d"] = sanitize_rate((merged["close"] - float(entry)) / float(entry)) or 0.0
        else:
            merged["return_1d"] = 0.0

        if sym in ind_map.index:
            ir = ind_map.loc[sym]
            merged["ma20"] = float(ir["ma20"]) if pd.notna(ir["ma20"]) else None
            merged["high_20d"] = float(ir["high_20d"]) if pd.notna(ir["high_20d"]) else None
            merged["volume_ratio_20d"] = (
                float(ir["volume_ratio_20d"]) if pd.notna(ir["volume_ratio_20d"]) else 1.0
            )

        outcome, note = _eval_outcome(str(sig["signal_type"]), merged)
        rows.append(
            {
                "validation_date": trade_date,
                "signal_date": signal_date,
                "symbol": sym,
                "signal_type": sig["signal_type"],
                "signal_score": sig["score"],
                "return_1d": round(float(merged.get("return_1d", 0)), 6),
                "outcome": outcome,
                "outcome_note": note,
                "created_at": now,
            }
        )

    df = pd.DataFrame(rows)
    if df.empty:
        empty_summary["signal_date"] = signal_date
        return df, empty_summary

    if persist:
        existing = store.read("signal_validation_daily.csv", SIGNAL_VALIDATION_DAILY_COLUMNS)
        if not existing.empty:
            existing = existing[existing["validation_date"].astype(str) != trade_date]
        out = pd.concat([existing, df], ignore_index=True)
        store.write("signal_validation_daily.csv", out[SIGNAL_VALIDATION_DAILY_COLUMNS])

    summary = {
        "signal_date": signal_date,
        "validation_date": trade_date,
        "total": len(df),
        "confirmed": int((df["outcome"] == "confirmed").sum()),
        "invalidated": int((df["outcome"] == "invalidated").sum()),
        "pending": int((df["outcome"] == "pending").sum()),
        "avg_return_1d": sanitize_rate(df["return_1d"].mean()),
        "by_type": {},
    }
    for st, g in df.groupby("signal_type"):
        n = len(g)
        summary["by_type"][st] = {
            "total": n,
            "confirmed": int((g["outcome"] == "confirmed").sum()),
            "invalidated": int((g["outcome"] == "invalidated").sum()),
            "pending": int((g["outcome"] == "pending").sum()),
            "hit_rate": round(float((g["outcome"] == "confirmed").sum() / n), 4) if n else 0,
            "avg_return_1d": sanitize_rate(g["return_1d"].mean()),
        }

    return df, summary
