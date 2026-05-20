# 台股前瞻訊號雷達 MVP

盤後掃描台股、產出條件式前瞻觀察報告（規則報告，預設不呼叫 OpenAI）。

## 快速開始

```powershell
cd taiwan-stock-radar
python -m venv .venv
.venv\Scripts\pip install -e .
copy .env.example .env
# 編輯 FINMIND_TOKEN
```

### 指令

```powershell
# 建立股票清單
.venv\Scripts\python.exe scripts\seed_universe.py

# 回填歷史日線
.venv\Scripts\python.exe scripts\backfill_prices.py

# 每日盤後（建議）
.venv\Scripts\python.exe -m src.jobs.daily_after_market --skip-fetch

# 匯出給 ChatGPT
.venv\Scripts\python.exe scripts\export_for_chat.py
```

## 每日流程

```text
同步 FinMind（可選）→ 指標 → 昨日驗證 → 動態調參 → 訊號掃描 → 規則報告
```

## 核心輸出（`data/`）

| 檔案 | 說明 |
|------|------|
| forward_signals.csv | 每日候選 + 確認/失效條件 |
| signal_validation_daily.csv | 昨日劇本覆盤 |
| model_params.json | 動態門檻與訊號開關 |
| daily_reports.csv | 可讀報告 + raw_context JSON |

## 歷史驗證樣本（P1/P2）

每日 job 會自動回填缺漏的劇本驗證；若要一次補齊：

```powershell
.venv\Scripts\python.exe scripts\backfill_validation.py --days 365
```

報告含兩段：**劇本覆盤**（含轉弱預警命中率）與 **前瞻報酬回測**（轉弱預警以「下跌算勝」）。

## FinMind 連線逾時（WinError 10060）

單檔偶發逾時屬正常；程式會自動重試（預設 3 次、timeout 90 秒），失敗則略過該檔繼續。連續 10 檔網路失敗會停止同步。

若網路不穩或不想消耗 API 配額，請改用：

```powershell
.venv\Scripts\python.exe -m src.jobs.daily_after_market --skip-fetch
```

可在 `.env` 調整 `FINMIND_TIMEOUT_SEC`、`FINMIND_MAX_RETRIES`。

## 選用：OpenAI 報告

```powershell
.venv\Scripts\pip install -e ".[llm]"
# .env：USE_LLM_REPORT=true、OPENAI_API_KEY=...
.venv\Scripts\python.exe -m src.jobs.daily_after_market --skip-fetch --use-llm
```
