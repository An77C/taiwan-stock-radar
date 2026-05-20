from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.config.settings import Settings
from src.llm.build_report_context import build_report_context, context_to_json
from src.storage.csv_store import CsvStore
from src.storage.schema import DAILY_REPORTS_COLUMNS
from src.model.params import SIGNAL_TYPES
from src.utils.numbers import format_pct, format_sector_return


def generate_fallback_report(ctx: dict) -> str:
    """MVP 預設：依結構化訊號產出規則報告（不呼叫 OpenAI）。"""
    lines = [
        f"# 台股前瞻訊號雷達｜{ctx['date']}",
        "",
        "> MVP 規則報告（非 AI 生成）",
        "",
        "## 市場狀態",
        ctx["market_state"]["description"],
        f"- 風險等級：{ctx['market_state'].get('risk_level', 'medium')}",
        f"- 今日訊號數：{ctx['market_state'].get('signal_count', 0)}",
        "",
        "## 資金輪動方向（族群強度 Top 5）",
    ]
    for s in ctx.get("top_sectors", [])[:5]:
        r5s = format_sector_return(s.get("avg_return_5d"), s.get("avg_return_5d_quality"))
        lines.append(f"- {s['sector']}｜排名 {s['rank']}｜5日均報酬 {r5s}")

    mp = ctx.get("model_params") or {}
    if mp:
        lines.extend(
            [
                "",
                "## 本日採用模型參數（動態調整）",
                f"- 進場門檻：{mp.get('min_signal_score', 75)}（基準 {mp.get('base_min_signal_score', 75)}）",
            ]
        )
        enabled = mp.get("enabled_signal_types") or {}
        for st, on in enabled.items():
            lines.append(f"- {st}：{'啟用' if on else '暫停'}")
        for adj in (mp.get("adjustments") or [])[:5]:
            lines.append(f"- 調整：{adj.get('reason', adj)}")

    yv = ctx.get("yesterday_validation") or {}
    if yv.get("total"):
        lines.extend(
            [
                "",
                f"## 昨日劇本覆盤（訊號日 {yv.get('signal_date')} → 驗證日 {yv.get('validation_date')}）",
                f"- 已驗證 {yv.get('total')} 筆｜確認 {yv.get('confirmed')}｜"
                f"失效 {yv.get('invalidated')}｜待觀察 {yv.get('pending')}",
                f"- 平均 1 日報酬：{yv.get('avg_return_1d')}",
            ]
        )
        for st, info in (yv.get("by_type") or {}).items():
            lines.append(
                f"  - {st}：命中率 {info.get('hit_rate', 0):.0%}，"
                f"均報酬 {info.get('avg_return_1d', 0):.2%}（n={info.get('total', 0)}）"
            )
        details = ctx.get("yesterday_validation_detail") or []
        if details:
            lines.append("\n**昨日候選覆盤（節錄）**")
            for d in details[:12]:
                lines.append(
                    f"- {d.get('symbol')} {d.get('signal_type')}｜"
                    f"{d.get('outcome')}｜1D {d.get('return_1d', 0):.2%}｜{d.get('outcome_note')}"
                )

    hist = ctx.get("historical_validation") or {}
    rule_hist = hist.get("rule_outcome") if isinstance(hist, dict) else {}
    fwd_hist = hist.get("forward_return") if isinstance(hist, dict) else {}
    if not rule_hist and not fwd_hist and hist and "meta" not in hist:
        fwd_hist = hist

    if rule_hist:
        meta = hist.get("meta") or {}
        lb = meta.get("validation_lookback_days", 90)
        lines.extend(["", f"## 歷史驗證摘要（劇本覆盤，近 {lb} 日）"])
        for st in SIGNAL_TYPES:
            v = rule_hist.get(st) or {}
            n = v.get("count", 0)
            if n == 0:
                lines.append(f"- {st}：尚無樣本")
                continue
            hr = v.get("hit_rate")
            hr_s = f"{hr:.0%}" if hr is not None else "—"
            ar = v.get("avg_return_1d")
            ar_s = format_pct(ar) if ar is not None else "—"
            lines.append(
                f"- {st}：命中率 {hr_s}，均 1 日報酬 {ar_s}（n={n}，"
                f"已結算 {v.get('resolved', 0)}）"
            )

    if fwd_hist:
        meta = hist.get("meta") or {}
        blb = meta.get("backtest_lookback_days", 365)
        lines.extend(["", f"## 前瞻報酬回測（近 {blb} 日）"])
        shown = 0
        for st in SIGNAL_TYPES:
            for h in ("5d", "10d", "20d"):
                key = f"{st}_{h}"
                v = fwd_hist.get(key) or {}
                n = v.get("count", 0)
                if n == 0:
                    continue
                wr = v.get("win_rate")
                wr_s = f"{wr:.0%}" if wr is not None else "—"
                ar = v.get("avg_return")
                ar_s = format_pct(ar) if ar is not None else "—"
                win_note = "（轉弱：下跌算勝）" if st == "轉弱預警" else ""
                lines.append(f"- {key}{win_note}：勝率 {wr_s}，均報酬 {ar_s}（n={n}）")
                shown += 1
                if shown >= 9:
                    break
            if shown >= 9:
                break

    by_type: dict[str, list] = {}
    for sig in ctx.get("forward_signals", []):
        by_type.setdefault(sig["signal_type"], []).append(sig)

    lines.extend(["", "## 今日前瞻候選"])
    if not by_type:
        lines.append("（今日無達門檻訊號）")
    for signal_type, items in by_type.items():
        lines.append(f"\n### {signal_type}")
        for i, sig in enumerate(items[:10], 1):
            lines.append(f"\n{i}. {sig['symbol']} {sig['name']}｜{sig.get('sector', '')}｜Score {sig['score']}")
            lines.append("**理由**")
            for r in sig.get("reasons", []):
                lines.append(f"- {r}")
            lines.append("**確認條件**")
            for c in sig.get("confirmation_conditions", []):
                lines.append(f"- {c}")
            lines.append("**失效條件**")
            for c in sig.get("invalidation_conditions", []):
                lines.append(f"- {c}")

    lines.extend(
        [
            "",
            "## 明日優先觀察",
            "- 強勢族群是否延續擴散",
            "- 候選股是否出現放量突破或站回關鍵均線",
            "- 轉弱預警標的是否跌破失效條件",
            "",
            "## 主要風險",
            "- 本報告僅供結構觀察，不構成買賣建議",
            "- 訊號基於日線技術條件，未含基本面與消息面",
        ]
    )
    return "\n".join(lines)


def _generate_llm_report(ctx: dict, settings: Settings) -> str:
    try:
        from openai import APIConnectionError, APIStatusError, OpenAI, RateLimitError

        from src.llm.prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
    except ImportError:
        print("未安裝 openai，請執行 pip install -e \".[llm]\"，改用本地規則報告。")
        return generate_fallback_report(ctx)

    context_json = context_to_json(ctx)
    try:
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.openai_model,
            temperature=0.3,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": USER_PROMPT_TEMPLATE.format(context_json=context_json)},
            ],
        )
        return resp.choices[0].message.content or generate_fallback_report(ctx)
    except (RateLimitError, APIStatusError, APIConnectionError) as exc:
        print(f"OpenAI 無法使用（{type(exc).__name__}），改用本地規則報告。")
        return generate_fallback_report(ctx)


def generate_report(
    store: CsvStore,
    settings: Settings,
    trade_date: str,
    backtest_stats: dict | None = None,
    *,
    use_llm: bool | None = None,
    model_params: dict | None = None,
    validation_summary: dict | None = None,
    yesterday_validation_rows: list[dict] | None = None,
) -> str:
    ctx = build_report_context(
        store,
        trade_date,
        backtest_stats,
        model_params=model_params,
        validation_summary=validation_summary,
        yesterday_validation_rows=yesterday_validation_rows,
    )

    if use_llm is None:
        use_llm = settings.use_llm_report

    content: str
    if not use_llm or not settings.openai_api_key:
        if use_llm and not settings.openai_api_key:
            print("未設定 OPENAI_API_KEY，改用本地規則報告。")
        else:
            print("使用本地規則報告（未呼叫 OpenAI）。")
        content = generate_fallback_report(ctx)
    else:
        content = _generate_llm_report(ctx, settings)

    store.delete_where("daily_reports.csv", {"date": trade_date})
    row = pd.DataFrame(
        [
            {
                "date": trade_date,
                "report_type": (
                    "daily_forward_llm" if use_llm else "daily_forward_rule"
                ),
                "content": content,
                "raw_context": CsvStore.to_json_col(ctx),
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
        ]
    )
    store.append("daily_reports.csv", row, DAILY_REPORTS_COLUMNS)
    return content
