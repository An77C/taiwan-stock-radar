from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.backtest.signal_outcomes import compute_signal_outcomes
from src.validation.validation_history import (
    backfill_validation_history,
    build_historical_validation,
    compute_rule_outcome_history,
)
from src.config.settings import get_settings
from src.data.daily_price_sync import local_prices_fresh_enough, sync_latest_day
from src.data.finmind_client_factory import create_finmind_client
from src.data.stock_universe import seed_stocks, select_universe_symbols
from src.indicators.calculator import calculate_all_indicators
from src.jobs.sync_log import log_sync_run
from src.llm.generate_report import generate_report
from src.model.params import ModelParams
from src.notifications.telegram import send_telegram_message
from src.sectors.sector_strength import calculate_sector_strength
from src.signals.signal_scanner import scan_signals
from src.storage.csv_store import CsvStore
from src.validation.adapt_params import adapt_model_params
from src.validation.data_qa import resolve_trade_date, run_data_qa
from src.validation.validate_previous_day import validate_previous_day


def run_analysis_only(
    store: CsvStore,
    settings,
    trade_date: str,
    symbols: list[str],
    model_params: ModelParams,
    *,
    use_llm: bool = False,
) -> None:
    """僅讀本地 CSV：驗證 → 調參 → 指標 → 族群 → 訊號 → 報告。"""
    print("【分析階段】僅使用 data/*.csv，不向 FinMind 請求")
    print(f"universe: {len(symbols)} 檔")
    print(f"本日門檻 score >= {model_params.min_signal_score}")

    print("計算族群強度…")
    calculate_sector_strength(store, trade_date)

    print("掃描前瞻訊號（動態參數）…")
    signals = scan_signals(store, settings, trade_date, model_params=model_params)
    n_sig = len(signals[signals["date"].astype(str) == trade_date]) if not signals.empty else 0
    print(f"訊號數：{n_sig}")

    print("回測統計…")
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

    val_store = store.read("signal_validation_daily.csv")
    validation_rows = []
    if not val_store.empty:
        v = val_store[val_store["validation_date"].astype(str) == trade_date]
        validation_rows = v.to_dict(orient="records")

    print("產生報告…")
    report = generate_report(
        store,
        settings,
        trade_date,
        backtest_stats,
        use_llm=use_llm,
        model_params=model_params.to_dict(),
        validation_summary=model_params.validation_summary,
        yesterday_validation_rows=validation_rows,
    )

    print("推送 Telegram…")
    send_telegram_message(settings, report)


def run_daily_pipeline(
    trade_date: str | None = None,
    skip_fetch: bool = False,
    use_llm: bool | None = None,
) -> None:
    settings = get_settings()
    if use_llm is None:
        use_llm = settings.use_llm_report
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    store = CsvStore(settings.data_dir)

    client = create_finmind_client(settings)
    symbols = select_universe_symbols(store, settings, client)
    trade_date = resolve_trade_date(store, trade_date, symbols)

    try:
        do_fetch = not skip_fetch and bool(settings.finmind_token)

        if do_fetch and settings.skip_fetch_if_local_fresh:
            if local_prices_fresh_enough(store, symbols, trade_date):
                print(
                    f"本地日線已涵蓋 ≥85% 標的至 {trade_date}，略過 FinMind 同步，直接分析。"
                )
                do_fetch = False

        if do_fetch:
            if not store.exists("stocks.csv"):
                seed_stocks(settings, client, store)
            print("【同步階段】向 FinMind 更新日線（會消耗 API 配額）…")
            sync_stats = sync_latest_day(settings, client, store, trade_date)
            print("同步結果：", sync_stats)
            if sync_stats.get("quota_exceeded"):
                print("配額用盡，改以現有 CSV 繼續分析。")
        elif skip_fetch:
            print("已指定 --skip-fetch，略過 FinMind。")
        elif not settings.finmind_token:
            print("未設定 FINMIND_TOKEN，略過同步。")

        print("計算技術指標（供驗證與掃描）…")
        calculate_all_indicators(store, symbols)

        print("【驗證階段】資料 QA + 歷史劇本回填 + 昨日訊號覆盤…")
        data_qa = run_data_qa(store, trade_date, symbols)
        print(f"  日線覆蓋率：{data_qa['coverage_ratio']:.0%}（{data_qa['status']}）")

        bf = backfill_validation_history(
            store,
            trade_date,
            lookback_days=settings.validation_backfill_days,
            max_days_per_run=settings.validation_backfill_per_run,
        )
        if bf.get("filled"):
            print(
                f"  歷史驗證回填：{bf['filled']} 個交易日、{bf.get('rows_added', 0)} 筆"
                f"（尚餘 {bf.get('remaining', 0)} 日待補）"
            )

        _, validation_summary = validate_previous_day(store, trade_date)
        if validation_summary.get("total"):
            print(
                f"  昨日訊號 {validation_summary['total']} 筆："
                f"確認 {validation_summary['confirmed']} / "
                f"失效 {validation_summary['invalidated']} / "
                f"待觀察 {validation_summary['pending']}"
            )
        else:
            print("  無昨日訊號可驗證（首日或缺資料）")

        print("【調參階段】依近期驗證動態調整門檻…")
        model_params = adapt_model_params(
            store, settings, trade_date, validation_summary, data_qa
        )
        print(f"  採用 min_signal_score={model_params.min_signal_score}")

        run_analysis_only(
            store, settings, trade_date, symbols, model_params, use_llm=use_llm
        )

        log_sync_run(store, "daily_after_market", trade_date, "success")
        print("每日流程完成")
    except Exception as exc:  # noqa: BLE001
        log_sync_run(store, "daily_after_market", trade_date, "failed", str(exc))
        send_telegram_message(settings, f"⚠️ 台股雷達 job 失敗：{exc}")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="台股前瞻訊號雷達 — 每日盤後 job"
    )
    parser.add_argument("--date", help="交易日 YYYY-MM-DD")
    parser.add_argument("--skip-fetch", action="store_true", help="略過 FinMind 同步")
    parser.add_argument("--analyze-only", action="store_true", help="同 --skip-fetch")
    parser.add_argument("--use-llm", action="store_true", help="啟用 OpenAI 產報告")
    parser.add_argument("--skip-llm", action="store_true", help="強制本地規則報告")
    args = parser.parse_args()
    skip = args.skip_fetch or args.analyze_only
    if args.skip_llm:
        use_llm = False
    elif args.use_llm:
        use_llm = True
    else:
        use_llm = None
    run_daily_pipeline(args.date, skip_fetch=skip, use_llm=use_llm)


if __name__ == "__main__":
    main()
