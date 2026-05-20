"""
一次性補齊 signal_validation_daily 歷史劇本驗證。

用法：
  .venv\\Scripts\\python.exe scripts\\backfill_validation.py
  .venv\\Scripts\\python.exe scripts\\backfill_validation.py --days 365 --max-per-run 200
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config.settings import get_settings
from src.storage.csv_store import CsvStore
from src.validation.data_qa import resolve_trade_date
from src.validation.validation_history import backfill_validation_history


def main() -> None:
    parser = argparse.ArgumentParser(description="回填歷史劇本驗證")
    parser.add_argument("--date", help="結束交易日 YYYY-MM-DD")
    parser.add_argument("--days", type=int, help="回溯日曆天數")
    parser.add_argument("--max-per-run", type=int, help="單次最多處理交易日數")
    args = parser.parse_args()

    settings = get_settings()
    store = CsvStore(settings.data_dir)
    trade_date = resolve_trade_date(store, args.date, [])
    lookback = args.days or settings.validation_backfill_days
    max_run = args.max_per_run or settings.validation_backfill_per_run

    result = backfill_validation_history(
        store,
        trade_date,
        lookback_days=lookback,
        max_days_per_run=max_run,
    )
    print("回填完成：", result)


if __name__ == "__main__":
    main()
