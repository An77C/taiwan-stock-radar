from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config.settings import get_settings
from src.data.finmind_client_factory import create_finmind_client
from src.data.fundamental_sync import sync_fundamentals_universe
from src.data.stock_universe import load_watchlist, seed_stocks, select_universe_symbols
from src.storage.csv_store import CsvStore


def main() -> None:
    parser = argparse.ArgumentParser(description="同步 universe 基本面（PER / 月營收 / EPS）")
    parser.add_argument("--limit", type=int, help="覆寫 FUNDAMENTAL_SYNC_PER_RUN")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.finmind_token:
        print("請在 .env 設定 FINMIND_TOKEN")
        sys.exit(1)

    if args.limit:
        settings.fundamental_sync_per_run = args.limit

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store = CsvStore(settings.data_dir)
    client = create_finmind_client(settings)

    if not store.exists("stocks.csv"):
        seed_stocks(settings, client, store)

    symbols = select_universe_symbols(store, settings, client)
    watchlist = load_watchlist(settings.watchlist_path)
    symbols = list(dict.fromkeys(symbols + watchlist))

    print(f"開始同步基本面（最多 {settings.fundamental_sync_per_run} 檔）…")
    stats = sync_fundamentals_universe(settings, client, store, symbols)
    print("完成：", stats)


if __name__ == "__main__":
    main()
