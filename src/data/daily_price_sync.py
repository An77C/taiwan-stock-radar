from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from src.config.settings import Settings
from src.data.finmind_client import (
    FinMindClient,
    FinMindNetworkError,
    FinMindQuotaError,
    default_date_range,
)
from src.data.stock_universe import select_universe_symbols
from src.storage.csv_store import CsvStore
from src.storage.schema import DAILY_PRICES_COLUMNS

# 每 N 檔才寫入磁碟一次，避免 Windows 上頻繁 replace 同一 CSV
FLUSH_EVERY = 25


def _symbol_last_date(existing: pd.DataFrame, symbol: str) -> str | None:
    if existing.empty:
        return None
    sub = existing[existing["symbol"].astype(str) == symbol]
    if sub.empty:
        return None
    return str(sub["date"].max())


def _next_day(iso_date: str) -> str:
    d = date.fromisoformat(iso_date) + timedelta(days=1)
    return d.isoformat()


def resolve_fetch_range(
    symbol: str,
    existing: pd.DataFrame,
    default_start: str,
    end_date: str,
) -> tuple[str, str] | None:
    """若已有資料到 end_date，回傳 None（跳過 API）。"""
    last = _symbol_last_date(existing, symbol)
    if last is None:
        return default_start, end_date
    if last >= end_date:
        return None
    fetch_start = _next_day(last)
    if fetch_start > end_date:
        return None
    return fetch_start, end_date


def sync_symbol_prices(
    client: FinMindClient,
    symbol: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """只向 FinMind 請求，不寫檔。"""
    return client.fetch_daily_prices(symbol, start_date, end_date)


def _flush_prices(store: CsvStore, existing: pd.DataFrame, chunks: list[pd.DataFrame]) -> pd.DataFrame:
    if not chunks:
        return existing
    batch = pd.concat(chunks, ignore_index=True)
    out = CsvStore.merge_upsert(existing, batch, keys=["symbol", "date"], columns=DAILY_PRICES_COLUMNS)
    store.write("daily_prices.csv", out)
    return out


def backfill_universe(
    settings: Settings,
    client: FinMindClient,
    store: CsvStore,
    symbols: list[str] | None = None,
) -> dict[str, int]:
    start_date, end_date = default_date_range(settings.backfill_years)
    if symbols is None:
        symbols = select_universe_symbols(store, settings, client)
        if not symbols:
            stocks = store.read("stocks.csv")
            symbols = stocks["symbol"].tolist()[: settings.universe_top_n + 50]

    existing = store.read("daily_prices.csv", DAILY_PRICES_COLUMNS)
    chunks: list[pd.DataFrame] = []
    stats: dict[str, int] = {
        "success": 0,
        "empty": 0,
        "failed": 0,
        "skipped": 0,
        "rows": 0,
        "api_calls": 0,
    }

    for i, symbol in enumerate(symbols, 1):
        try:
            fetch_range = resolve_fetch_range(symbol, existing, start_date, end_date)
            if fetch_range is None:
                stats["skipped"] += 1
                print(f"[{i}/{len(symbols)}] {symbol}: skip (已有資料)")
                continue

            fetch_start, fetch_end = fetch_range
            df = sync_symbol_prices(client, symbol, fetch_start, fetch_end)
            stats["api_calls"] += 1

            if df.empty:
                stats["empty"] += 1
                print(f"[{i}/{len(symbols)}] {symbol}: 0 rows")
            else:
                stats["success"] += 1
                stats["rows"] += len(df)
                chunks.append(df)
                print(f"[{i}/{len(symbols)}] {symbol}: {len(df)} rows ({fetch_start}~{fetch_end})")

            if len(chunks) >= FLUSH_EVERY:
                existing = _flush_prices(store, existing, chunks)
                chunks = []

        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            print(f"[{i}/{len(symbols)}] {symbol} FAILED: {exc}")

    if chunks:
        existing = _flush_prices(store, existing, chunks)

    return stats


def local_prices_fresh_enough(
    store: CsvStore,
    symbols: list[str],
    trade_date: str,
    min_coverage: float = 0.85,
) -> bool:
    """多數 universe 已有至 trade_date 的日線 → 分析階段不必再呼叫 FinMind。"""
    if not symbols:
        return False
    prices = store.read("daily_prices.csv", DAILY_PRICES_COLUMNS)
    if prices.empty:
        return False
    latest = prices.groupby("symbol")["date"].max()
    covered = sum(1 for s in symbols if str(latest.get(s, "")) >= trade_date)
    return (covered / len(symbols)) >= min_coverage


def sync_latest_day(
    settings: Settings,
    client: FinMindClient,
    store: CsvStore,
    trade_date: str | None = None,
) -> dict[str, int]:
    """增量：只抓缺漏日期，批次寫入 CSV。"""
    if trade_date is None:
        trade_date = date.today().isoformat()

    symbols = select_universe_symbols(store, settings, client)
    existing = store.read("daily_prices.csv", DAILY_PRICES_COLUMNS)
    chunks: list[pd.DataFrame] = []

    stats: dict[str, int | bool] = {
        "success": 0,
        "failed": 0,
        "skipped": 0,
        "rows": 0,
        "api_calls": 0,
        "quota_exceeded": False,
        "network_failures": 0,
    }
    consecutive_net_fail = 0
    max_consecutive_net_fail = 10

    for i, symbol in enumerate(symbols, 1):
        try:
            last = _symbol_last_date(existing, symbol)
            if last and last >= trade_date:
                stats["skipped"] += 1
                continue

            if last:
                start = _next_day(last)
            else:
                start = (date.fromisoformat(trade_date) - timedelta(days=14)).isoformat()

            if start > trade_date:
                stats["skipped"] += 1
                continue

            df = sync_symbol_prices(client, symbol, start, trade_date)
            stats["api_calls"] += 1

            if df.empty:
                stats["success"] += 1
            else:
                stats["success"] += 1
                stats["rows"] += len(df)
                chunks.append(df)

            if len(chunks) >= FLUSH_EVERY:
                existing = _flush_prices(store, existing, chunks)
                chunks = []

            consecutive_net_fail = 0
            if i % 50 == 0:
                print(f"sync progress {i}/{len(symbols)} (api={stats['api_calls']}, skip={stats['skipped']})")

        except FinMindQuotaError as exc:
            stats["quota_exceeded"] = True
            stats["failed"] += 1
            print(f"\n{exc}")
            print("已停止 FinMind 同步（不再對每檔重複請求）。")
            break
        except FinMindNetworkError as exc:
            stats["failed"] += 1
            stats["network_failures"] += 1
            consecutive_net_fail += 1
            print(f"{symbol} 網路逾時（已重試）：略過")
            if consecutive_net_fail >= max_consecutive_net_fail:
                print(
                    f"\n連續 {max_consecutive_net_fail} 次網路失敗，停止同步。"
                    "請檢查網路或稍後再試；分析可用 --skip-fetch。"
                )
                break
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            consecutive_net_fail = 0
            err = str(exc).split("token=")[0] if "token=" in str(exc) else str(exc)
            print(f"{symbol} sync failed: {err[:120]}")

    if chunks:
        _flush_prices(store, existing, chunks)

    return stats
