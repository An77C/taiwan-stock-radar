from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from src.config.settings import Settings
from src.data.finmind_client import FinMindClient
from src.storage.csv_store import CsvStore
from src.storage.schema import STOCKS_COLUMNS


def load_watchlist(path: Path) -> list[str]:
    if not path.exists():
        return []
    symbols: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        symbols.append(line.split()[0])
    return symbols


def build_stock_info_df(raw: pd.DataFrame) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame(columns=STOCKS_COLUMNS)

    df = raw.copy()
    col_map = {
        "stock_id": "symbol",
        "stock_name": "name",
        "industry_category": "sector",
        "type": "market",
    }
    df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})

    if "symbol" not in df.columns and "stock_id" in df.columns:
        df["symbol"] = df["stock_id"]

    df["symbol"] = df["symbol"].astype(str)
    df["name"] = df.get("name", df["symbol"])
    df["market"] = df.get("market", df.get("type", "unknown"))
    df["sector"] = df.get("sector", "未分類").fillna("未分類")
    df["is_active"] = True
    df["created_at"] = datetime.now().isoformat(timespec="seconds")

    # 排除 ETF、權證等（保留一般股票 4 碼數字）
    df = df[df["symbol"].str.match(r"^\d{4}$", na=False)]
    return df[STOCKS_COLUMNS].drop_duplicates(subset=["symbol"])


def select_universe_symbols(
    store: CsvStore,
    settings: Settings,
    client: FinMindClient,
) -> list[str]:
    """Top N 流動性 + watchlist 聯集。"""
    watchlist = load_watchlist(settings.watchlist_path)
    prices = store.read("daily_prices.csv", None)

    if not prices.empty and "trading_value" in prices.columns:
        prices["date"] = pd.to_datetime(prices["date"])
        latest = prices["date"].max()
        window_start = latest - pd.Timedelta(days=40)
        recent = prices[prices["date"] >= window_start].copy()
        recent["trading_value"] = pd.to_numeric(recent["trading_value"], errors="coerce").fillna(0)
        avg_tv = (
            recent.groupby("symbol")["trading_value"]
            .mean()
            .sort_values(ascending=False)
        )
        top_symbols = avg_tv.head(settings.universe_top_n).index.tolist()
    else:
        # 尚無價格資料：先取 stocks 表全部（由 seed 寫入後再 backfill 排序）
        stocks = store.read("stocks.csv", STOCKS_COLUMNS)
        top_symbols = stocks["symbol"].head(settings.universe_top_n).tolist() if not stocks.empty else []

    universe = list(dict.fromkeys(top_symbols + watchlist))
    return universe


def seed_stocks(settings: Settings, client: FinMindClient, store: CsvStore) -> pd.DataFrame:
    raw = client.fetch_stock_info()
    stocks = build_stock_info_df(raw)
    store.write("stocks.csv", stocks)
    return stocks
