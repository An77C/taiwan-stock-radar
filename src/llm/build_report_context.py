from __future__ import annotations

import json
from typing import Any

import pandas as pd

from src.storage.csv_store import CsvStore
from src.utils.numbers import sanitize_rate

RETURN_QUALITY_LABELS = {
    "ok": None,
    "abnormal": "資料異常（含 inf 或分母為 0）",
    "insufficient": "有效樣本不足",
}


def _parse_json_list(val: Any) -> list:
    return CsvStore.from_json_col(val)


def build_report_context(
    store: CsvStore,
    trade_date: str,
    backtest_stats: dict | None = None,
    model_params: dict | None = None,
    validation_summary: dict | None = None,
    yesterday_validation_rows: list[dict] | None = None,
) -> dict:
    sectors = store.read("sector_strength_daily.csv")
    signals = store.read("forward_signals.csv")
    stocks = store.read("stocks.csv")

    sectors = sectors[sectors["date"].astype(str) == trade_date] if not sectors.empty else sectors
    signals = signals[signals["date"].astype(str) == trade_date] if not signals.empty else signals

    stock_name = dict(zip(stocks["symbol"], stocks["name"])) if not stocks.empty else {}
    stock_sector = dict(zip(stocks["symbol"], stocks["sector"])) if not stocks.empty else {}

    top_sectors = []
    if not sectors.empty:
        top = sectors.sort_values("rank").head(8)
        for _, r in top.iterrows():
            quality = str(r.get("avg_return_5d_quality", "ok"))
            if quality not in RETURN_QUALITY_LABELS:
                quality = "abnormal" if not sanitize_rate(r["avg_return_5d"]) else "ok"
            top_sectors.append(
                {
                    "sector": r["sector"],
                    "rank": int(r["rank"]),
                    "avg_return_5d": sanitize_rate(r["avg_return_5d"]),
                    "avg_return_5d_quality": quality,
                    "avg_return_5d_note": RETURN_QUALITY_LABELS.get(quality),
                    "new_high_20d_ratio": round(float(r["new_high_20d_ratio"]), 4)
                    if pd.notna(r["new_high_20d_ratio"])
                    else None,
                    "advance_ratio": round(float(r["advance_ratio"]), 4) if pd.notna(r["advance_ratio"]) else None,
                }
            )

    forward_signals = []
    if not signals.empty:
        signals = signals.sort_values("score", ascending=False)
        for _, r in signals.iterrows():
            sym = str(r["symbol"])
            forward_signals.append(
                {
                    "symbol": sym,
                    "name": stock_name.get(sym, sym),
                    "sector": stock_sector.get(sym, "未分類"),
                    "signal_type": r["signal_type"],
                    "score": float(r["score"]),
                    "reasons": _parse_json_list(r.get("reasons")),
                    "confirmation_conditions": _parse_json_list(r.get("confirmation_conditions")),
                    "invalidation_conditions": _parse_json_list(r.get("invalidation_conditions")),
                    "risks": _parse_json_list(r.get("risks")),
                }
            )

    risk_level = "medium"
    if len(forward_signals) >= 20:
        risk_level = "high"
    elif len(forward_signals) <= 5:
        risk_level = "low"

    ctx: dict[str, Any] = {
        "date": trade_date,
        "market_state": {
            "description": "候選訊號偏少，擴散有限" if len(forward_signals) < 8 else "多族群出現前瞻候選",
            "risk_level": risk_level,
            "signal_count": len(forward_signals),
        },
        "top_sectors": top_sectors,
        "forward_signals": forward_signals[:30],
    }

    if backtest_stats:
        ctx["historical_validation"] = backtest_stats

    if validation_summary:
        ctx["yesterday_validation"] = validation_summary
    if yesterday_validation_rows:
        ctx["yesterday_validation_detail"] = yesterday_validation_rows[:25]
    if model_params:
        ctx["model_params"] = model_params

    return ctx


def context_to_json(ctx: dict) -> str:
    return json.dumps(ctx, ensure_ascii=False, indent=2)
