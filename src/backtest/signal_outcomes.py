from __future__ import annotations

import numpy as np
import pandas as pd

from src.model.params import SIGNAL_TYPES
from src.storage.csv_store import CsvStore
from src.storage.schema import SIGNAL_OUTCOMES_COLUMNS
from src.utils.numbers import sanitize_rate

HORIZONS = [5, 10, 20]
WEAKNESS_SIGNAL = "轉弱預警"


def _is_forward_win(signal_type: str, fwd_ret: float) -> bool:
    """轉弱預警：下跌為勝；其餘類型：上漲為勝。"""
    if signal_type == WEAKNESS_SIGNAL:
        return fwd_ret < 0
    return fwd_ret > 0


def compute_signal_outcomes(
    store: CsvStore,
    *,
    trade_date: str | None = None,
    lookback_days: int = 365,
) -> dict:
    signals = store.read("forward_signals.csv")
    prices = store.read("daily_prices.csv")

    if signals.empty or prices.empty:
        return {}

    prices["date"] = pd.to_datetime(prices["date"])
    prices["close"] = pd.to_numeric(prices["close"], errors="coerce")
    signals["date"] = pd.to_datetime(signals["date"])

    if trade_date:
        end = pd.Timestamp(trade_date)
    else:
        end = signals["date"].max()
    cutoff = end - pd.Timedelta(days=lookback_days + 30)
    signals = signals[(signals["date"] >= cutoff) & (signals["date"] <= end)].copy()

    price_idx = prices.set_index(["symbol", "date"])["close"]

    rows = []
    summary: dict[str, dict] = {}

    for _, sig in signals.iterrows():
        symbol = str(sig["symbol"])
        start = pd.Timestamp(sig["date"])
        signal_type = str(sig["signal_type"])
        if (symbol, start) not in price_idx.index:
            continue
        entry = float(price_idx.loc[(symbol, start)])
        if not entry or entry <= 0:
            continue

        for h in HORIZONS:
            future_dates = prices[(prices["symbol"] == symbol) & (prices["date"] > start)].head(h)
            if future_dates.empty:
                continue
            end_close = float(future_dates["close"].iloc[-1])
            fwd_ret_raw = (end_close - entry) / entry
            fwd_ret = sanitize_rate(fwd_ret_raw)
            if fwd_ret is None:
                continue

            path = future_dates["close"]
            peak = path.cummax()
            dd = ((path - peak) / peak).min()

            rows.append(
                {
                    "signal_id": sig.get("id"),
                    "horizon": f"{h}d",
                    "forward_return": round(fwd_ret, 6),
                    "max_drawdown": round(float(dd), 6) if pd.notna(dd) else None,
                }
            )

            key = f"{signal_type}_{h}d"
            summary.setdefault(key, {"returns": [], "wins": 0, "n": 0})
            summary[key]["returns"].append(fwd_ret)
            summary[key]["n"] += 1
            if _is_forward_win(signal_type, fwd_ret):
                summary[key]["wins"] += 1

    if rows:
        store.write("signal_outcomes.csv", pd.DataFrame(rows)[SIGNAL_OUTCOMES_COLUMNS])

    stats: dict[str, dict] = {}
    for key, v in summary.items():
        if v["n"] == 0:
            continue
        rets = v["returns"]
        stats[key] = {
            "count": v["n"],
            "win_rate": round(v["wins"] / v["n"], 4),
            "avg_return": round(float(np.mean(rets)), 4),
            "signal_type": key.rsplit("_", 1)[0],
            "horizon": key.rsplit("_", 1)[-1],
        }

    for signal_type in SIGNAL_TYPES:
        for h in HORIZONS:
            key = f"{signal_type}_{h}d"
            if key not in stats:
                stats[key] = {
                    "count": 0,
                    "win_rate": None,
                    "avg_return": None,
                    "signal_type": signal_type,
                    "horizon": f"{h}d",
                }
    return stats
