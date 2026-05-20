"""CSV 欄位定義（對應原 PostgreSQL schema）。"""

STOCKS_COLUMNS = [
    "symbol",
    "name",
    "market",
    "sector",
    "is_active",
    "created_at",
]

DAILY_PRICES_COLUMNS = [
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "trading_value",
]

DAILY_INDICATORS_COLUMNS = [
    "symbol",
    "date",
    "ma5",
    "ma20",
    "ma60",
    "ma20_slope",
    "rsi14",
    "volume_ma20",
    "volume_ratio_20d",
    "volatility_20d",
    "volatility_percentile_1y",
    "high_20d",
    "low_20d",
    "close_to_20d_high_pct",
]

SECTOR_STRENGTH_COLUMNS = [
    "date",
    "sector",
    "avg_return_5d",
    "avg_return_5d_quality",
    "avg_return_20d",
    "advance_ratio",
    "new_high_20d_ratio",
    "volume_ratio_20d",
    "rank",
    "rank_5d_ago",
    "rank_change_5d",
]

FORWARD_SIGNALS_COLUMNS = [
    "id",
    "date",
    "symbol",
    "signal_type",
    "score",
    "horizon",
    "reasons",
    "confirmation_conditions",
    "invalidation_conditions",
    "risks",
    "created_at",
]

DAILY_REPORTS_COLUMNS = [
    "id",
    "date",
    "report_type",
    "content",
    "raw_context",
    "created_at",
]

SYNC_RUNS_COLUMNS = [
    "id",
    "job_name",
    "trade_date",
    "status",
    "error",
    "finished_at",
]

SIGNAL_OUTCOMES_COLUMNS = [
    "signal_id",
    "horizon",
    "forward_return",
    "max_drawdown",
]

STOCK_FUNDAMENTALS_COLUMNS = [
    "symbol",
    "as_of_date",
    "per",
    "pbr",
    "dividend_yield",
    "revenue",
    "revenue_month",
    "revenue_year",
    "revenue_yoy_pct",
    "eps",
    "eps_period",
    "updated_at",
]

SIGNAL_VALIDATION_DAILY_COLUMNS = [
    "validation_date",
    "signal_date",
    "symbol",
    "signal_type",
    "signal_score",
    "return_1d",
    "outcome",
    "outcome_note",
    "created_at",
]
