from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("./data")
    finmind_token: str = ""
    openai_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    universe_top_n: int = 400
    watchlist_path: Path = Path("config/watchlist.txt")
    min_signal_score: int = 75
    openai_model: str = "gpt-4o-mini"
    use_llm_report: bool = False
    backfill_years: int = 2
    finmind_request_interval_sec: float = 0.6
    finmind_timeout_sec: float = 90.0
    finmind_max_retries: int = 3
    skip_fetch_if_local_fresh: bool = True
    adaptive_lookback_days: int = 20
    adaptive_min_samples: int = 5
    adaptive_hit_rate_low: float = 0.45
    adaptive_hit_rate_high: float = 0.55
    adaptive_hit_rate_disable: float = 0.35
    adaptive_min_score_floor: int = 70
    adaptive_min_score_ceil: int = 85
    backtest_lookback_days: int = 365
    validation_history_lookback_days: int = 90
    validation_backfill_days: int = 365
    validation_backfill_per_run: int = 90
    sync_fundamentals: bool = True
    fundamental_stale_days: int = 7
    fundamental_sync_per_run: int = 80
    skip_fundamental_if_local_fresh: bool = True


def get_settings() -> Settings:
    return Settings()
