from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config.settings import get_settings
from src.data.finmind_client_factory import create_finmind_client
from src.data.stock_universe import load_watchlist, seed_stocks
from src.storage.csv_store import CsvStore


def main() -> None:
    settings = get_settings()
    if not settings.finmind_token:
        print("請在 .env 設定 FINMIND_TOKEN")
        sys.exit(1)

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store = CsvStore(settings.data_dir)
    client = create_finmind_client(settings)

    stocks = seed_stocks(settings, client, store)
    watchlist = load_watchlist(settings.watchlist_path)
    print(f"已寫入 stocks.csv：{len(stocks)} 檔")
    print(f"watchlist：{len(watchlist)} 檔")


if __name__ == "__main__":
    main()
