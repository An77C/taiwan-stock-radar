from __future__ import annotations

import pandas as pd

from src.model.params import SIGNAL_TYPES
from src.storage.csv_store import CsvStore
from src.storage.schema import SIGNAL_VALIDATION_DAILY_COLUMNS
from src.utils.numbers import sanitize_rate
from src.validation.validate_previous_day import validate_previous_day


def backfill_validation_history(
    store: CsvStore,
    trade_date: str,
    *,
    lookback_days: int = 365,
    max_days_per_run: int = 90,
) -> dict:
    """
    對缺漏的交易日補跑 validate_previous_day，擴充 signal_validation_daily 樣本。
    每次最多處理 max_days_per_run 個交易日，避免單次 job 過久。
    """
    prices = store.read("daily_prices.csv")
    if prices.empty:
        return {"filled": 0, "skipped": 0, "reason": "no_prices"}

    prices["date"] = pd.to_datetime(prices["date"])
    end = pd.Timestamp(trade_date)
    cutoff = end - pd.Timedelta(days=lookback_days + 30)
    trading_days = sorted(
        d.strftime("%Y-%m-%d")
        for d in prices.loc[(prices["date"] >= cutoff) & (prices["date"] <= end), "date"].unique()
    )
    if len(trading_days) < 2:
        return {"filled": 0, "skipped": 0, "reason": "insufficient_trading_days"}

    existing = store.read("signal_validation_daily.csv")
    done_dates: set[str] = set()
    if not existing.empty:
        done_dates = set(existing["validation_date"].astype(str).unique())

    to_fill = [d for d in trading_days[1:] if d not in done_dates]
    batch = to_fill[:max_days_per_run]

    frames: list[pd.DataFrame] = []
    for td in batch:
        df, _ = validate_previous_day(store, td, persist=False)
        if not df.empty:
            frames.append(df)

    if not frames:
        return {
            "filled": 0,
            "skipped": len(to_fill),
            "remaining": max(0, len(to_fill) - len(batch)),
            "reason": "no_new_rows",
        }

    new_rows = pd.concat(frames, ignore_index=True)
    if existing.empty:
        out = new_rows
    else:
        out = pd.concat([existing, new_rows], ignore_index=True)
        out = out.drop_duplicates(
            subset=["validation_date", "symbol", "signal_date", "signal_type"],
            keep="last",
        )
    store.write("signal_validation_daily.csv", out[SIGNAL_VALIDATION_DAILY_COLUMNS])

    return {
        "filled": len(batch),
        "rows_added": len(new_rows),
        "remaining": max(0, len(to_fill) - len(batch)),
    }


def compute_rule_outcome_history(
    store: CsvStore,
    trade_date: str,
    *,
    lookback_days: int = 90,
) -> dict[str, dict]:
    """
    依 signal_validation_daily 彙總各訊號類型劇本命中率（含轉弱預警）。
  """
    validations = store.read("signal_validation_daily.csv")
    result: dict[str, dict] = {}

    for signal_type in SIGNAL_TYPES:
        result[signal_type] = {
            "count": 0,
            "resolved": 0,
            "confirmed": 0,
            "invalidated": 0,
            "pending": 0,
            "hit_rate": None,
            "avg_return_1d": None,
            "lookback_days": lookback_days,
        }

    if validations.empty:
        return result

    validations["validation_date"] = pd.to_datetime(validations["validation_date"])
    cutoff = pd.Timestamp(trade_date) - pd.Timedelta(days=lookback_days + 10)
    recent = validations[
        (validations["validation_date"] >= cutoff)
        & (validations["validation_date"] <= pd.Timestamp(trade_date))
    ].copy()

    for signal_type in SIGNAL_TYPES:
        sub = recent[recent["signal_type"] == signal_type]
        if sub.empty:
            continue

        resolved = sub[sub["outcome"].isin(["confirmed", "invalidated"])]
        hit_rate = None
        if len(resolved) > 0:
            hit_rate = round(float((resolved["outcome"] == "confirmed").mean()), 4)

        rets = pd.to_numeric(sub["return_1d"], errors="coerce").replace(
            [float("inf"), float("-inf")], pd.NA
        )
        avg_ret = sanitize_rate(rets.mean()) if rets.notna().any() else None

        result[signal_type] = {
            "count": int(len(sub)),
            "resolved": int(len(resolved)),
            "confirmed": int((sub["outcome"] == "confirmed").sum()),
            "invalidated": int((sub["outcome"] == "invalidated").sum()),
            "pending": int((sub["outcome"] == "pending").sum()),
            "hit_rate": hit_rate,
            "avg_return_1d": avg_ret,
            "lookback_days": lookback_days,
        }

    return result


def build_historical_validation(
    forward_stats: dict,
    rule_stats: dict[str, dict],
    *,
    backtest_lookback_days: int,
    validation_lookback_days: int,
) -> dict:
    """合併前瞻報酬回測與劇本驗證歷史，供報告與 Chat 匯出。"""
    return {
        "meta": {
            "backtest_lookback_days": backtest_lookback_days,
            "validation_lookback_days": validation_lookback_days,
        },
        "forward_return": forward_stats,
        "rule_outcome": rule_stats,
    }
