from __future__ import annotations

import numpy as np
import pandas as pd


def moving_average(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(window=period, min_periods=period).mean()


def ma_slope(series: pd.Series, lookback: int = 5) -> pd.Series:
    """當日 MA 與 lookback 日前 MA 之差。"""
    return series - series.shift(lookback)
