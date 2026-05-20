from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd


def is_finite_number(val: Any) -> bool:
    if val is None:
        return False
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f)


def sanitize_rate(val: Any) -> float | None:
    """將 inf / nan 轉為 None，供儲存與顯示。"""
    if not is_finite_number(val):
        return None
    return float(val)


def finite_mean(series: pd.Series) -> float:
    s = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)
    if s.notna().sum() == 0:
        return float("nan")
    return float(s.mean(skipna=True))


def format_pct(val: Any, *, fallback: str = "—") -> str:
    """格式化比例為百分比；inf / nan 不顯示。"""
    if not is_finite_number(val):
        return fallback
    return f"{float(val):.2%}"


def format_sector_return(val: Any, quality: str | None = None) -> str:
    """族群 5 日均報酬顯示；異常或樣本不足時加註記。"""
    if quality == "abnormal":
        return "—（資料異常）"
    if quality == "insufficient":
        return "—（樣本不足）"
    return format_pct(val)
