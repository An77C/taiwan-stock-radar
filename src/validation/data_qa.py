from __future__ import annotations

import pandas as pd

import pandas as pd

from src.storage.csv_store import CsvStore


def latest_price_date(store: CsvStore) -> str | None:
    prices = store.read("daily_prices.csv")
    if prices.empty:
        return None
    return str(pd.to_datetime(prices["date"]).max().date())


def resolve_trade_date(
    store: CsvStore,
    trade_date: str | None,
    symbols: list[str],
    min_coverage: float = 0.85,
) -> str:
    """若指定日資料不足，改用 daily_prices 最新交易日。"""
    from datetime import date

    if trade_date is None:
        trade_date = date.today().isoformat()

    qa = run_data_qa(store, trade_date, symbols)
    if qa["coverage_ratio"] >= min_coverage:
        return trade_date

    latest = latest_price_date(store)
    if latest and latest != trade_date:
        print(
            f"警告：{trade_date} 日線覆蓋率僅 {qa['coverage_ratio']:.0%}，"
            f"改用最新交易日 {latest}"
        )
        return latest
    return trade_date


def run_data_qa(
    store: CsvStore,
    trade_date: str,
    symbols: list[str],
) -> dict:
    """檢查當日資料覆蓋率（分析前）。"""
    prices = store.read("daily_prices.csv")
    result = {
        "trade_date": trade_date,
        "universe_size": len(symbols),
        "symbols_with_trade_date": 0,
        "symbols_missing_trade_date": 0,
        "missing_symbols_sample": [],
        "coverage_ratio": 0.0,
        "status": "ok",
    }

    if prices.empty or not symbols:
        result["status"] = "no_data"
        return result

    prices["date"] = prices["date"].astype(str)
    has_day = set(prices[prices["date"] == trade_date]["symbol"].astype(str))
    universe = set(str(s) for s in symbols)
    covered = universe & has_day
    missing = sorted(universe - has_day)

    result["symbols_with_trade_date"] = len(covered)
    result["symbols_missing_trade_date"] = len(missing)
    result["missing_symbols_sample"] = missing[:15]
    result["coverage_ratio"] = round(len(covered) / len(universe), 4) if universe else 0.0

    if result["coverage_ratio"] < 0.85:
        result["status"] = "low_coverage"
    return result
