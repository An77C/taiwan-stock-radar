from __future__ import annotations

from dataclasses import dataclass

from src.signals.breakout_candidate import CandidateInput, SignalResult


@dataclass(kw_only=True)
class WeaknessInput(CandidateInput):
    rsi_prev: float
    volume_ratio_prev: float


def score_weakness_warning(inp: WeaknessInput) -> SignalResult:
    score = 0.0
    reasons: list[str] = []
    risks: list[str] = []

    if inp.close < inp.ma20:
        score += 25
        reasons.append("股價跌破 MA20")
    if inp.volume_ratio_20d > 1.3:
        score += 25
        reasons.append("成交量放大")
    if inp.rsi14 < inp.rsi_prev and inp.rsi_prev >= 70:
        score += 25
        reasons.append("RSI 從高檔轉弱")
    if inp.sector_rank_change_5d < 0:
        score += 25
        reasons.append("族群強度排名下降")

    if inp.close > inp.ma60:
        score -= 10
        risks.append("仍站上 MA60，趨勢尚未完全轉空")

    return SignalResult(
        symbol=inp.symbol,
        name=inp.name,
        sector=inp.sector,
        signal_type="轉弱預警",
        score=score,
        horizon="1-5d",
        reasons=reasons,
        confirmation_conditions=[
            "收盤續跌且量增",
            "跌破近 20 日低點",
            "族群強度持續下滑",
        ],
        invalidation_conditions=[
            "站回 MA20 之上",
            "放量紅 K 收復失地",
            "族群強度重回前 10",
        ],
        risks=risks,
    )
