from __future__ import annotations



import time

from datetime import date, timedelta

from typing import Any



import httpx

import pandas as pd



FINMIND_API = "https://api.finmindtrade.com/api/v4/data"





class FinMindQuotaError(Exception):

    """HTTP 402：免費方案每小時請求上限（約 600 次）已用盡。"""





class FinMindNetworkError(Exception):

    """連線逾時或網路中斷。"""





class FinMindClient:

    def __init__(

        self,

        token: str,

        interval_sec: float = 0.6,

        timeout_sec: float = 90.0,

        max_retries: int = 3,

    ) -> None:

        self.token = token

        self.interval_sec = interval_sec

        self.timeout_sec = timeout_sec

        self.max_retries = max_retries

        self._last_request = 0.0



    def _throttle(self) -> None:

        elapsed = time.monotonic() - self._last_request

        if elapsed < self.interval_sec:

            time.sleep(self.interval_sec - elapsed)

        self._last_request = time.monotonic()



    def _fetch(

        self,

        dataset: str,

        data_id: str | None = None,

        start_date: str | None = None,

        end_date: str | None = None,

    ) -> pd.DataFrame:

        params: dict[str, Any] = {"dataset": dataset}

        if data_id:

            params["data_id"] = data_id

        if start_date:

            params["start_date"] = start_date

        if end_date:

            params["end_date"] = end_date

        if self.token:

            params["token"] = self.token



        timeout = httpx.Timeout(self.timeout_sec, connect=30.0)

        last_err: Exception | None = None



        for attempt in range(1, self.max_retries + 1):

            self._throttle()

            try:

                with httpx.Client(timeout=timeout) as client:

                    resp = client.get(FINMIND_API, params=params)

                if resp.status_code == 402:

                    raise FinMindQuotaError(

                        "FinMind API 配額已用盡 (402 Payment Required)。"

                        "請稍後再同步，或改用 --skip-fetch 僅以本地 CSV 分析。"

                    )

                resp.raise_for_status()

                payload = resp.json()



                if payload.get("status") != 200:

                    msg = payload.get("msg", "unknown error")

                    raise RuntimeError(f"FinMind API error: {msg}")



                return pd.DataFrame(payload.get("data", []))



            except FinMindQuotaError:

                raise

            except (

                httpx.TimeoutException,

                httpx.ConnectError,

                httpx.ReadError,

                httpx.NetworkError,

                httpx.RequestError,

                OSError,

                TimeoutError,

            ) as exc:

                last_err = exc

                if attempt < self.max_retries:

                    wait = 2**attempt

                    label = data_id or dataset

                    print(f"  FinMind 連線逾時 {label}，{wait}s 後重試 ({attempt}/{self.max_retries})…")

                    time.sleep(wait)

                else:

                    raise FinMindNetworkError(

                        f"FinMind 連線失敗（已重試 {self.max_retries} 次）：{exc}"

                    ) from exc

            except httpx.HTTPStatusError:

                raise



        if last_err:

            raise FinMindNetworkError(str(last_err)) from last_err

        return pd.DataFrame()



    def fetch_stock_info(self) -> pd.DataFrame:

        return self._fetch("TaiwanStockInfo")



    def fetch_per_daily(

        self,

        symbol: str,

        start_date: str,

        end_date: str,

    ) -> pd.DataFrame:

        df = self._fetch(

            "TaiwanStockPER",

            data_id=symbol,

            start_date=start_date,

            end_date=end_date,

        )

        if df.empty:

            return df

        df = df.rename(columns={"stock_id": "symbol", "PER": "per", "PBR": "pbr"})

        df["symbol"] = symbol

        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")

        df["per"] = pd.to_numeric(df["per"], errors="coerce")

        df["pbr"] = pd.to_numeric(df["pbr"], errors="coerce")

        df["motion_dividend_yield"] = pd.to_numeric(df.get("dividend_yield"), errors="coerce")

        return df[["symbol", "date", "per", "pbr", "motion_dividend_yield"]]



    def fetch_month_revenue(

        self,

        symbol: str,

        start_date: str,

        end_date: str | None = None,

    ) -> pd.DataFrame:

        df = self._fetch(

            "TaiwanStockMonthRevenue",

            data_id=symbol,

            start_date=start_date,

            end_date=end_date,

        )

        if df.empty:

            return df

        df = df.rename(columns={"stock_id": "symbol"})

        df["symbol"] = symbol

        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")

        df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce")

        df["revenue_month"] = pd.to_numeric(df["revenue_month"], errors="coerce")

        df["revenue_year"] = pd.to_numeric(df["revenue_year"], errors="coerce")

        return df[["symbol", "date", "revenue", "revenue_month", "revenue_year"]]



    def fetch_eps_statements(

        self,

        symbol: str,

        start_date: str,

        end_date: str | None = None,

    ) -> pd.DataFrame:

        df = self._fetch(

            "TaiwanStockFinancialStatements",

            data_id=symbol,

            start_date=start_date,

            end_date=end_date,

        )

        if df.empty:

            return df

        df = df.rename(columns={"stock_id": "symbol"})

        eps = df[df["type"].astype(str).str.upper() == "EPS"].copy()

        if eps.empty:

            return pd.DataFrame(columns=["symbol", "date", "eps", "origin_name"])

        eps["symbol"] = symbol

        eps["date"] = pd.to_datetime(eps["date"]).dt.strftime("%Y-%m-%d")

        eps["eps"] = pd.to_numeric(eps["value"], errors="coerce")

        return eps[["symbol", "date", "eps", "origin_name"]].sort_values("date")



    def fetch_daily_prices(

        self,

        symbol: str,

        start_date: str,

        end_date: str,

    ) -> pd.DataFrame:

        df = self._fetch(

            "TaiwanStockPrice",

            data_id=symbol,

            start_date=start_date,

            end_date=end_date,

        )

        if df.empty:

            return df



        rename_map = {

            "stock_id": "symbol",

            "date": "date",

            "open": "open",

            "max": "high",

            "min": "low",

            "close": "close",

            "Trading_Volume": "volume",

            "Trading_money": "trading_value",

        }

        df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

        if "symbol" not in df.columns and "stock_id" in df.columns:

            df["symbol"] = symbol

        else:

            df["symbol"] = symbol



        keep = ["symbol", "date", "open", "high", "low", "close", "volume", "trading_value"]

        for col in keep:

            if col not in df.columns:

                df[col] = None

        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")

        return df[keep]





def default_date_range(years: int) -> tuple[str, str]:

    end = date.today()

    start = end - timedelta(days=int(365.25 * years) + 120)

    return start.isoformat(), end.isoformat()


