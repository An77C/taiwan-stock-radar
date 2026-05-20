from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.config.settings import Settings
from src.model.params import ModelParams
from src.signals.breakout_candidate import CandidateInput, SignalResult, score_breakout_candidate
from src.signals.laggard_candidate import LaggardInput, score_laggard_candidate
from src.signals.weakness_warning import WeaknessInput, score_weakness_warning
from src.storage.csv_store import CsvStore
from src.storage.schema import FORWARD_SIGNALS_COLUMNS


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if pd.isna(val):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _vol_ma5_rising(prices: pd.DataFrame, symbol: str, trade_date: pd.Timestamp) -> bool:
    sub = prices[prices["symbol"] == symbol].sort_values("date")
    sub = sub[sub["date"] <= trade_date].tail(10)
    if len(sub) < 10:
        return False
    vol = pd.to_numeric(sub["volume"], errors="coerce")
    ma5 = vol.rolling(5).mean()
    return bool(ma5.iloc[-1] > ma5.iloc[-6])


def scan_signals(
    store: CsvStore,
    settings: Settings,
    trade_date: str | None = None,
    model_params: ModelParams | None = None,
) -> pd.DataFrame:
    min_score = (
        model_params.min_signal_score
        if model_params
        else settings.min_signal_score
    )
    prices = store.read("daily_prices.csv")
    indicators = store.read("daily_indicators.csv")
    stocks = store.read("stocks.csv")
    sectors = store.read("sector_strength_daily.csv")

    if indicators.empty:
        return pd.DataFrame(columns=FORWARD_SIGNALS_COLUMNS)

    prices["date"] = pd.to_datetime(prices["date"])
    indicators["date"] = pd.to_datetime(indicators["date"])

    if trade_date is None:
        trade_date = indicators["date"].max().strftime("%Y-%m-%d")
    td = pd.Timestamp(trade_date)

    ind_today = indicators[indicators["date"] == td].copy()
    px_today = prices[prices["date"] == td][["symbol", "close", "volume"]].rename(
        columns={"close": "px_close", "volume": "px_volume"}
    )
    ind_today = ind_today.merge(px_today, on="symbol", how="left")
    ind_prev = indicators[indicators["date"] < td].sort_values("date").groupby("symbol").tail(1)

    stock_map = stocks.set_index("symbol") if not stocks.empty else pd.DataFrame()
    sector_today = sectors[sectors["date"].astype(str) == trade_date] if not sectors.empty else pd.DataFrame()
    sector_rank = dict(zip(sector_today["sector"], sector_today["rank"])) if not sector_today.empty else {}
    sector_rank_chg = dict(zip(sector_today["sector"], sector_today["rank_change_5d"])) if not sector_today.empty else {}
    sector_nh = dict(zip(sector_today["sector"], sector_today["new_high_20d_ratio"])) if not sector_today.empty else {}

    results: list[SignalResult] = []
    prev_map = ind_prev.set_index("symbol") if not ind_prev.empty else pd.DataFrame()

    for _, row in ind_today.iterrows():
        symbol = str(row["symbol"])
        name = str(stock_map.loc[symbol, "name"]) if symbol in stock_map.index else symbol
        sector = str(stock_map.loc[symbol, "sector"]) if symbol in stock_map.index else "未分類"

        vol_rising = _vol_ma5_rising(prices, symbol, td)
        base = CandidateInput(
            symbol=symbol,
            name=name,
            sector=sector,
            close=_safe_float(row.get("px_close", 0)),
            ma20=_safe_float(row["ma20"]),
            ma60=_safe_float(row["ma60"]),
            ma20_slope=_safe_float(row["ma20_slope"]),
            rsi14=_safe_float(row["rsi14"]),
            volume_ratio_20d=_safe_float(row["volume_ratio_20d"]),
            volatility_percentile_1y=_safe_float(row["volatility_percentile_1y"], 50),
            close_to_20d_high_pct=_safe_float(row["close_to_20d_high_pct"]),
            sector_rank=int(sector_rank.get(sector, 99)),
            sector_rank_change_5d=_safe_float(sector_rank_chg.get(sector, 0)),
            sector_new_high_20d_ratio=_safe_float(sector_nh.get(sector, 0)),
            vol_ma5_rising=vol_rising,
        )

        br = score_breakout_candidate(base)
        if br.score >= min_score and (
            model_params is None or model_params.is_type_enabled(br.signal_type)
        ):
            results.append(br)

        high_20d = _safe_float(row["high_20d"])
        lag = LaggardInput(
            **{f.name: getattr(base, f.name) for f in CandidateInput.__dataclass_fields__.values()},
            at_new_high=base.close >= high_20d if high_20d else False,
            high_20d=high_20d,
        )
        lg = score_laggard_candidate(lag)
        if lg.score >= min_score and (
            model_params is None or model_params.is_type_enabled(lg.signal_type)
        ):
            results.append(lg)

        rsi_prev = _safe_float(prev_map.loc[symbol, "rsi14"]) if symbol in prev_map.index else base.rsi14
        vol_prev = _safe_float(prev_map.loc[symbol, "volume_ratio_20d"]) if symbol in prev_map.index else 1
        wk = WeaknessInput(
            **{f.name: getattr(base, f.name) for f in CandidateInput.__dataclass_fields__.values()},
            rsi_prev=rsi_prev,
            volume_ratio_prev=vol_prev,
        )
        ww = score_weakness_warning(wk)
        if ww.score >= min_score and (
            model_params is None or model_params.is_type_enabled(ww.signal_type)
        ):
            results.append(ww)

    store.delete_where("forward_signals.csv", {"date": trade_date})

    if not results:
        return pd.DataFrame(columns=FORWARD_SIGNALS_COLUMNS)

    rows = []
    now = datetime.now().isoformat(timespec="seconds")
    for r in results:
        rows.append(
            {
                "date": trade_date,
                "symbol": r.symbol,
                "signal_type": r.signal_type,
                "score": r.score,
                "horizon": r.horizon,
                "reasons": CsvStore.to_json_col(r.reasons),
                "confirmation_conditions": CsvStore.to_json_col(r.confirmation_conditions),
                "invalidation_conditions": CsvStore.to_json_col(r.invalidation_conditions),
                "risks": CsvStore.to_json_col(r.risks),
                "created_at": now,
            }
        )

    df = pd.DataFrame(rows)
    store.append("forward_signals.csv", df, FORWARD_SIGNALS_COLUMNS)
    return store.read("forward_signals.csv")
