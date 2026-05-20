from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config.settings import get_settings
from src.data.daily_price_sync import backfill_universe
from src.data.finmind_client_factory import create_finmind_client
from src.data.stock_universe import load_watchlist, seed_stocks, select_universe_symbols
from src.storage.csv_store import CsvStore


def main() -> None:
    parser = argparse.ArgumentParser(description="回填歷史日線")
    parser.add_argument("--limit", type=int, help="限制回填檔數（測試用）")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.finmind_token:
        print("請在 .env 設定 FINMIND_TOKEN")
        sys.exit(1)

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store = CsvStore(settings.data_dir)
    client = create_finmind_client(settings)

    if not store.exists("stocks.csv"):
        seed_stocks(settings, client, store)

    symbols = select_universe_symbols(store, settings, client)
    watchlist = load_watchlist(settings.watchlist_path)
    symbols = list(dict.fromkeys(symbols + watchlist))

    if not symbols or len(symbols) < 50:
        stocks = store.read("stocks.csv")
        symbols = stocks["symbol"].head(settings.universe_top_n + len(watchlist)).tolist()

    if args.limit:
        symbols = symbols[: args.limit]

    print(f"開始回填 {len(symbols)} 檔…")
    stats = backfill_universe(settings, client, store, symbols)
    print("完成：", stats)


if __name__ == "__main__":
    main()
