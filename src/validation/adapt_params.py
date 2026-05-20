from __future__ import annotations

import pandas as pd

from src.config.settings import Settings
from src.model.params import SIGNAL_TYPES, ModelParams, save_model_params
from src.storage.csv_store import CsvStore


def adapt_model_params(
    store: CsvStore,
    settings: Settings,
    trade_date: str,
    validation_summary: dict,
    data_qa: dict,
) -> ModelParams:
    """
    依近 N 日驗證結果調整 min_signal_score 與訊號類型開關。
    """
    base = settings.min_signal_score
    min_score = settings.adaptive_min_score_floor
    max_score = settings.adaptive_min_score_ceil
    lookback = settings.adaptive_lookback_days

    params = ModelParams.default_for(trade_date, base)
    params.data_qa = data_qa
    params.validation_summary = validation_summary
    params.min_signal_score = base
    params.base_min_signal_score = base

    validations = store.read("signal_validation_daily.csv")
    if validations.empty:
        params.adjustments.append({"reason": "尚無歷史驗證資料，使用預設門檻"})
        save_model_params(settings.data_dir, params)
        return params

    validations["validation_date"] = pd.to_datetime(validations["validation_date"])
    cutoff = pd.Timestamp(trade_date) - pd.Timedelta(days=lookback + 10)
    recent = validations[validations["validation_date"] >= cutoff].copy()

    score_delta = 0
    for signal_type in SIGNAL_TYPES:
        sub = recent[recent["signal_type"] == signal_type]
        if len(sub) < settings.adaptive_min_samples:
            continue

        resolved = sub[sub["outcome"].isin(["confirmed", "invalidated"])]
        if len(resolved) < settings.adaptive_min_samples:
            continue

        hit_rate = (resolved["outcome"] == "confirmed").mean()
        avg_ret = float(resolved["return_1d"].mean())

        if hit_rate < settings.adaptive_hit_rate_low:
            score_delta += 2
            params.adjustments.append(
                {
                    "signal_type": signal_type,
                    "action": "raise_threshold",
                    "hit_rate": round(hit_rate, 4),
                    "avg_return_1d": round(avg_ret, 4),
                    "samples": len(resolved),
                    "reason": f"近{lookback}日命中率偏低",
                }
            )
            if hit_rate < settings.adaptive_hit_rate_disable and len(resolved) >= 10:
                params.enabled_signal_types[signal_type] = False
                params.adjustments.append(
                    {
                        "signal_type": signal_type,
                        "action": "disable_type",
                        "reason": "命中率過低，暫停此類訊號",
                    }
                )
        elif hit_rate > settings.adaptive_hit_rate_high:
            score_delta -= 1
            params.adjustments.append(
                {
                    "signal_type": signal_type,
                    "action": "lower_threshold",
                    "hit_rate": round(hit_rate, 4),
                    "avg_return_1d": round(avg_ret, 4),
                    "samples": len(resolved),
                    "reason": f"近{lookback}日命中率偏高",
                }
            )

    params.min_signal_score = int(max(min_score, min(max_score, base + score_delta)))

    if not params.adjustments:
        params.adjustments.append({"reason": "各類訊號表現中性，維持預設門檻"})

    save_model_params(settings.data_dir, params)
    return params
