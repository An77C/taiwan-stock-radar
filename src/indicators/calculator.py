from __future__ import annotations

import pandas as pd

from src.indicators.moving_average import ma_slope, moving_average
from src.indicators.rsi import rsi
from src.indicators.volatility import rolling_volatility, volatility_percentile_1y
from src.storage.csv_store import CsvStore
from src.storage.schema import DAILY_INDICATORS_COLUMNS


def compute_symbol_indicators(price_df: pd.DataFrame) -> pd.DataFrame:
    df = price_df.sort_values("date").copy()
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce")
    df["high"] = pd.to_numeric(df["high"], errors="coerce")
    df["low"] = pd.to_numeric(df["low"], errors="coerce")

    close = df["close"]
    volume = df["volume"]

    df["ma5"] = moving_average(close, 5)
    df["ma20"] = moving_average(close, 20)
    df["ma60"] = moving_average(close, 60)
    df["ma20_slope"] = ma_slope(df["ma20"], 5)
    df["rsi14"] = rsi(close, 14)
    df["volume_ma20"] = moving_average(volume, 20)
    df["volume_ratio_20d"] = volume / df["volume_ma20"]
    df["volatility_20d"] = rolling_volatility(close, 20)
    df["volatility_percentile_1y"] = volatility_percentile_1y(df["volatility_20d"])
    df["high_20d"] = close.rolling(20, min_periods=20).max()
    df["low_20d"] = close.rolling(20, min_periods=20).min()
    df["close_to_20d_high_pct"] = (close - df["high_20d"]) / df["high_20d"] * 100

    return df[DAILY_INDICATORS_COLUMNS]


def calculate_all_indicators(store: CsvStore, symbols: list[str] | None = None) -> pd.DataFrame:
    prices = store.read("daily_prices.csv")
    if prices.empty:
        return pd.DataFrame(columns=DAILY_INDICATORS_COLUMNS)

    if symbols:
        prices = prices[prices["symbol"].isin(symbols)]

    frames: list[pd.DataFrame] = []
    for symbol, group in prices.groupby("symbol"):
        ind = compute_symbol_indicators(group.assign(symbol=symbol))
        frames.append(ind)

    result = pd.concat(frames, ignore_index=True)
    store.write("daily_indicators.csv", result[DAILY_INDICATORS_COLUMNS])
    return result
