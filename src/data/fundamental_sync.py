from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from src.config.settings import Settings
from src.data.finmind_client import (
    FinMindClient,
    FinMindNetworkError,
    FinMindQuotaError,
    default_date_range,
)
from src.data.stock_universe import select_universe_symbols
from src.fundamentals.metrics import latest_eps, latest_per_row, revenue_yoy
from src.storage.csv_store import CsvStore
from src.storage.schema import STOCK_FUNDAMENTALS_COLUMNS

FLUSH_EVERY = 20


def _parse_updated_date(val: object) -> date | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    text = str(val)[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def symbol_fundamental_fresh(
    existing: pd.DataFrame,
    symbol: str,
    stale_days: int,
) -> bool:
    if existing.empty:
        return False
    sub = existing[existing["symbol"].astype(str) == symbol]
    if sub.empty:
        return False
    row = sub.iloc[-1]
    upd = _parse_updated_date(row.get("updated_at"))
    if upd is None:
        return False
    return (date.today() - upd).days < stale_days


def local_fundamentals_fresh_enough(
    store: CsvStore,
    symbols: list[str],
    stale_days: int,
    min_coverage: float = 0.85,
) -> bool:
    if not symbols:
        return False
    existing = store.read("stock_fundamentals.csv", STOCK_FUNDAMENTALS_COLUMNS)
    if existing.empty:
        return False
    fresh = sum(1 for s in symbols if symbol_fundamental_fresh(existing, s, stale_days))
    return (fresh / len(symbols)) >= min_coverage


def _fundamental_date_ranges() -> tuple[str, str, str, str]:
    end = date.today().isoformat()
    per_start, _ = default_date_range(1)
    rev_start = (date.today() - timedelta(days=800)).isoformat()
    eps_start, _ = default_date_range(2)
    return per_start, end, rev_start, eps_start


def sync_symbol_fundamentals(
    client: FinMindClient,
    symbol: str,
    *,
    per_start: str | None = None,
    per_end: str | None = None,
    rev_start: str | None = None,
    eps_start: str | None = None,
) -> dict:
    """向 FinMind 抓取 PER / 月營收 / EPS，合併為單一標的紀錄（不寫檔）。"""
    p_start, p_end, r_start, e_start = _fundamental_date_ranges()
    per_start = per_start or p_start
    per_end = per_end or p_end
    rev_start = rev_start or r_start
    eps_start = eps_start or e_start

    per_df = client.fetch_per_daily(symbol, per_start, per_end)
    rev_df = client.fetch_month_revenue(symbol, rev_start, per_end)
    eps_df = client.fetch_eps_statements(symbol, eps_start, per_end)

    per_part = latest_per_row(per_df) or {}
    rev_part = revenue_yoy(rev_df) or {}
    eps_part = latest_eps(eps_df) or {}

    as_of = per_part.get("as_of_date") or rev_part.get("revenue_date") or per_end
    now = datetime.now().isoformat(timespec="seconds")

    return {
        "symbol": symbol,
        "as_of_date": as_of,
        "per": per_part.get("per"),
        "pbr": per_part.get("pbr"),
        "dividend_yield": per_part.get("dividend_yield"),
        "revenue": rev_part.get("revenue"),
        "revenue_month": rev_part.get("revenue_month"),
        "revenue_year": rev_part.get("revenue_year"),
        "revenue_yoy_pct": rev_part.get("revenue_yoy_pct"),
        "eps": eps_part.get("eps"),
        "eps_period": eps_part.get("eps_period"),
        "updated_at": now,
    }


def _flush_fundamentals(
    store: CsvStore,
    existing: pd.DataFrame,
    rows: list[dict],
) -> pd.DataFrame:
    if not rows:
        return existing
    batch = pd.DataFrame(rows)
    out = CsvStore.merge_upsert(
        existing,
        batch,
        keys=["symbol"],
        columns=STOCK_FUNDAMENTALS_COLUMNS,
    )
    store.write("stock_fundamentals.csv", out)
    return out


def _symbols_to_sync(
    symbols: list[str],
    existing: pd.DataFrame,
    stale_days: int,
    limit: int,
) -> list[str]:
    stale: list[str] = []
    for sym in symbols:
        if not symbol_fundamental_fresh(existing, sym, stale_days):
            stale.append(sym)
    if limit > 0:
        return stale[:limit]
    return stale


def sync_fundamentals_universe(
    settings: Settings,
    client: FinMindClient,
    store: CsvStore,
    symbols: list[str] | None = None,
) -> dict[str, int | bool]:
    if symbols is None:
        symbols = select_universe_symbols(store, settings, client)

    existing = store.read("stock_fundamentals.csv", STOCK_FUNDAMENTALS_COLUMNS)
    to_sync = _symbols_to_sync(
        symbols,
        existing,
        settings.fundamental_stale_days,
        settings.fundamental_sync_per_run,
    )

    stats: dict[str, int | bool] = {
        "success": 0,
        "failed": 0,
        "skipped": len(symbols) - len(to_sync),
        "api_calls": 0,
        "quota_exceeded": False,
        "network_failures": 0,
    }
    pending: list[dict] = []
    consecutive_net_fail = 0
    max_consecutive_net_fail = 10

    if not to_sync:
        print("基本面：所有標的皆在有效期內，略過同步。")
        return stats

    print(f"基本面：本次同步 {len(to_sync)} 檔（上限 {settings.fundamental_sync_per_run}）…")

    for i, symbol in enumerate(to_sync, 1):
        try:
            row = sync_symbol_fundamentals(client, symbol)
            stats["api_calls"] += 3
            pending.append(row)
            stats["success"] += 1
            consecutive_net_fail = 0

            if len(pending) >= FLUSH_EVERY:
                existing = _flush_fundamentals(store, existing, pending)
                pending = []

            if i % 20 == 0:
                print(f"  fundamental progress {i}/{len(to_sync)} (api≈{stats['api_calls']})")

        except FinMindQuotaError as exc:
            stats["quota_exceeded"] = True
            stats["failed"] += 1
            print(f"\n{exc}")
            print("已停止基本面 FinMind 同步。")
            break
        except FinMindNetworkError:
            stats["failed"] += 1
            stats["network_failures"] += 1
            consecutive_net_fail += 1
            print(f"{symbol} 基本面網路逾時：略過")
            if consecutive_net_fail >= max_consecutive_net_fail:
                print(
                    f"\n連續 {max_consecutive_net_fail} 次網路失敗，停止基本面同步。"
                )
                break
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            consecutive_net_fail = 0
            err = str(exc).split("token=")[0] if "token=" in str(exc) else str(exc)
            print(f"{symbol} fundamental sync failed: {err[:120]}")

    if pending:
        _flush_fundamentals(store, existing, pending)

    return stats
