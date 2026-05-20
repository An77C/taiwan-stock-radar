"""
匯出 MVP 核心交付物（Markdown + JSON），方便貼到 OpenAI Chat 再分析。

用法：
  .venv\\Scripts\\python.exe scripts/export_for_chat.py
  .venv\\Scripts\\python.exe scripts/export_for_chat.py --date 2026-05-15
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.backtest.signal_outcomes import compute_signal_outcomes
from src.validation.validation_history import (
    build_historical_validation,
    compute_rule_outcome_history,
)
from src.config.settings import get_settings
from src.model.params import load_model_params
from src.llm.build_report_context import build_report_context, context_to_json
from src.llm.generate_report import generate_fallback_report
from src.storage.csv_store import CsvStore


def main() -> None:
    parser = argparse.ArgumentParser(description="匯出給 ChatGPT 的分析包")
    parser.add_argument("--date", help="交易日 YYYY-MM-DD，預設為 forward_signals 最新一日")
    args = parser.parse_args()

    settings = get_settings()
    store = CsvStore(settings.data_dir)

    trade_date = args.date
    if not trade_date:
        sigs = store.read("forward_signals.csv")
        if sigs.empty:
            print("尚無 forward_signals.csv，請先跑 daily_after_market")
            sys.exit(1)
        trade_date = str(sigs["date"].max())

    fwd_stats = compute_signal_outcomes(
        store,
        trade_date=trade_date,
        lookback_days=settings.backtest_lookback_days,
    )
    rule_stats = compute_rule_outcome_history(
        store,
        trade_date,
        lookback_days=settings.validation_history_lookback_days,
    )
    backtest_stats = build_historical_validation(
        fwd_stats,
        rule_stats,
        backtest_lookback_days=settings.backtest_lookback_days,
        validation_lookback_days=settings.validation_history_lookback_days,
    )
    model_params = load_model_params(settings.data_dir, trade_date, settings.min_signal_score)
    val = store.read("signal_validation_daily.csv")
    val_rows = []
    if not val.empty:
        v = val[val["validation_date"].astype(str) == trade_date]
        val_rows = v.to_dict(orient="records")
    ctx = build_report_context(
        store,
        trade_date,
        backtest_stats,
        model_params=model_params.to_dict(),
        validation_summary=model_params.validation_summary,
        yesterday_validation_rows=val_rows,
    )
    md_report = generate_fallback_report(ctx)
    json_ctx = context_to_json(ctx)

    out_dir = settings.data_dir / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / f"chat_bundle_{trade_date}.md"
    json_path = out_dir / f"chat_bundle_{trade_date}.json"

    bundle = f"""# 台股前瞻訊號雷達｜Chat 分析用資料包｜{trade_date}

以下為 MVP 核心交付物，請依此分析（勿捏造未提供的數字或新聞）。

---

## 一、每日候選清單（結構化 JSON）

```json
{json.dumps(ctx.get("forward_signals", []), ensure_ascii=False, indent=2)}
```

---

## 二、歷史驗證（同類訊號統計）

```json
{json.dumps(ctx.get("historical_validation", {}), ensure_ascii=False, indent=2)}
```

---

## 三、可讀報告（候選 + 條件式劇本 + 失效條件）

{md_report}
"""
    md_path.write_text(bundle, encoding="utf-8")
    json_path.write_text(json_ctx, encoding="utf-8")

    print(f"已匯出：\n  {md_path}\n  {json_path}")
    print("\n建議：將 .md 全文貼到 ChatGPT，並要求「只根據資料、分開事實與推論」。")


if __name__ == "__main__":
    main()
