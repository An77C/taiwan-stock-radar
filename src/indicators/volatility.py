from __future__ import annotations

import pandas as pd


def rolling_volatility(close: pd.Series, window: int = 20) -> pd.Series:
    returns = close.pct_change()
    return returns.rolling(window=window, min_periods=window).std()


def volatility_percentile_1y(vol_series: pd.Series, lookback: int = 252) -> pd.Series:
    """當日 20 日波動率在過去 lookback 日中的百分位排名。"""

    def _pct_rank(window: pd.Series) -> float:
        if len(window) < 2 or pd.isna(window.iloc[-1]):
            return float("nan")
        current = window.iloc[-1]
        history = window.iloc[:-1].dropna()
        if history.empty:
            return float("nan")
        return float((history <= current).mean() * 100)

    return vol_series.rolling(window=lookback + 1, min_periods=30).apply(_pct_rank, raw=False)
