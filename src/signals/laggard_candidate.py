from __future__ import annotations

from dataclasses import dataclass

from src.signals.breakout_candidate import CandidateInput, SignalResult


@dataclass(kw_only=True)
class LaggardInput(CandidateInput):
    at_new_high: bool
    high_20d: float


def score_laggard_candidate(inp: LaggardInput) -> SignalResult:
    score = 0.0
    reasons: list[str] = []
    risks: list[str] = []

    if inp.sector_rank_change_5d > 0:
        score += 20
        reasons.append("所屬族群近 5 日強度排名上升")
    if inp.sector_new_high_20d_ratio > 0.25:
        score += 20
        reasons.append("族群內已有多檔創 20 日新高")
    if not inp.at_new_high:
        score += 20
        reasons.append("個股尚未創 20 日新高")
    if inp.close > inp.ma20:
        score += 20
        reasons.append("股價站上 MA20")
    if inp.volume_ratio_20d > 1:
        score += 20
        reasons.append("成交量高於 20 日均量")

    if inp.sector_rank > 20:
        score -= 10
        risks.append("族群強度排名偏後")

    return SignalResult(
        symbol=inp.symbol,
        name=inp.name,
        sector=inp.sector,
        signal_type="族群補漲候選",
        score=score,
        horizon="1-10d",
        reasons=reasons,
        confirmation_conditions=[
            "放量站上區間高點",
            "族群強度維持前 10",
            "收盤價不跌破 MA20",
        ],
        invalidation_conditions=[
            "跌破 MA20",
            "族群強度跌出前 10",
            "放量長黑",
        ],
        risks=risks,
    )
