from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SignalResult:
    symbol: str
    name: str
    sector: str
    signal_type: str
    score: float
    horizon: str
    reasons: list[str] = field(default_factory=list)
    confirmation_conditions: list[str] = field(default_factory=list)
    invalidation_conditions: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)


@dataclass(kw_only=True)
class CandidateInput:
    symbol: str
    name: str
    sector: str
    close: float
    ma20: float
    ma60: float
    ma20_slope: float
    rsi14: float
    volume_ratio_20d: float
    volatility_percentile_1y: float
    close_to_20d_high_pct: float
    sector_rank: int
    sector_rank_change_5d: float
    sector_new_high_20d_ratio: float
    vol_ma5_rising: bool = False


def score_breakout_candidate(inp: CandidateInput) -> SignalResult:
    score = 0.0
    reasons: list[str] = []
    risks: list[str] = []

    if inp.close > inp.ma60:
        score += 10
        reasons.append("股價站上 MA60")
    if inp.ma20_slope > 0:
        score += 10
        reasons.append("MA20 開始上彎")
    if inp.close_to_20d_high_pct >= -3:
        score += 10
        reasons.append("收盤價接近 20 日高點")
    if inp.volatility_percentile_1y < 40:
        score += 10
        reasons.append("近 20 日波動率處於低分位，具備壓縮結構")
    if inp.volume_ratio_20d > 1:
        score += 10
        reasons.append("成交量高於 20 日均量")
    if inp.vol_ma5_rising:
        score += 10
        reasons.append("近 5 日均量上升")
    if inp.sector_rank <= 10:
        score += 10
        reasons.append("所屬族群強度排名前 10")
    if inp.sector_rank_change_5d > 0:
        score += 10
        reasons.append("族群強度較 5 日前上升")
    if inp.sector_new_high_20d_ratio > 0.25:
        score += 10
        reasons.append("族群內創 20 日新高比例偏高")

    if inp.rsi14 > 80:
        score -= 5
        risks.append("RSI 偏熱，追價風險較高")

    dist_ma20 = abs(inp.close - inp.ma20) / inp.ma20 * 100 if inp.ma20 else 0
    if dist_ma20 > 15:
        score -= 5
        risks.append("距 MA20 過遠，拉回風險較高")

    return SignalResult(
        symbol=inp.symbol,
        name=inp.name,
        sector=inp.sector,
        signal_type="蓄勢突破候選",
        score=score,
        horizon="1-20d",
        reasons=reasons,
        confirmation_conditions=[
            "放量突破 20 日高點",
            "族群強度維持前 10",
            "收盤價不跌破 MA20",
        ],
        invalidation_conditions=[
            "跌破 MA20",
            "放量長黑",
            "族群強度明顯下滑",
        ],
        risks=risks,
    )
