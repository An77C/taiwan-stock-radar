from __future__ import annotations

from typing import Any

from src.storage.csv_store import CsvStore
from src.storage.schema import STOCK_FUNDAMENTALS_COLUMNS
from src.utils.numbers import format_pct, is_finite_number, sanitize_rate


def load_fundamentals_map(store: CsvStore) -> dict[str, dict[str, Any]]:
    df = store.read("stock_fundamentals.csv", STOCK_FUNDAMENTALS_COLUMNS)
    if df.empty:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for _, row in df.iterrows():
        sym = str(row["symbol"])
        out[sym] = {
            "symbol": sym,
            "as_of_date": row.get("as_of_date"),
            "per": sanitize_rate(row.get("per")),
            "pbr": sanitize_rate(row.get("pbr")),
            "dividend_yield": sanitize_rate(row.get("dividend_yield")),
            "revenue": sanitize_rate(row.get("revenue")),
            "revenue_month": sanitize_rate(row.get("revenue_month")),
            "revenue_year": sanitize_rate(row.get("revenue_year")),
            "revenue_yoy_pct": sanitize_rate(row.get("revenue_yoy_pct")),
            "eps": sanitize_rate(row.get("eps")),
            "eps_period": row.get("eps_period"),
            "updated_at": row.get("updated_at"),
        }
    return out


def format_fundamental_summary(fund: dict[str, Any] | None) -> str | None:
    if not fund:
        return None
    parts: list[str] = []
    per = fund.get("per")
    if is_finite_number(per):
        parts.append(f"PER {float(per):.1f}")
    pbr = fund.get("pbr")
    if is_finite_number(pbr):
        parts.append(f"PBR {float(pbr):.2f}")
    dy = fund.get("dividend_yield")
    if is_finite_number(dy):
        parts.append(f"殖利率 {format_pct(dy)}")
    yoy = fund.get("revenue_yoy_pct")
    if is_finite_number(yoy):
        parts.append(f"營收 YoY {format_pct(yoy)}")
    eps = fund.get("eps")
    if is_finite_number(eps):
        period = fund.get("eps_period") or ""
        parts.append(f"EPS {float(eps):.2f}" + (f" ({period})" if period else ""))
    if not parts:
        return None
    as_of = fund.get("as_of_date")
    if as_of:
        parts.append(f"截至 {as_of}")
    return "｜".join(parts)


def fundamental_context_dict(fund: dict[str, Any] | None) -> dict[str, Any] | None:
    if not fund:
        return None
    summary = format_fundamental_summary(fund)
    return {
        "per": fund.get("per"),
        "pbr": fund.get("pbr"),
        "dividend_yield": fund.get("dividend_yield"),
        "revenue_yoy_pct": fund.get("revenue_yoy_pct"),
        "eps": fund.get("eps"),
        "eps_period": fund.get("eps_period"),
        "as_of_date": fund.get("as_of_date"),
        "updated_at": fund.get("updated_at"),
        "summary": summary,
    }
