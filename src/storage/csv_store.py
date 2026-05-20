from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import pandas as pd


class CsvStore:
    """CSV 讀寫：tmp 寫入後原子替換（Windows 含重試），支援 upsert 與 append。"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        return self.data_dir / name

    def exists(self, name: str) -> bool:
        return self.path(name).exists()

    def read(self, name: str, columns: list[str] | None = None) -> pd.DataFrame:
        p = self.path(name)
        if not p.exists():
            return pd.DataFrame(columns=columns or [])
        df = pd.read_csv(p, dtype={"symbol": str, "date": str})
        if columns:
            for col in columns:
                if col not in df.columns:
                    df[col] = None
            df = df[columns]
        return df

    @staticmethod
    def _atomic_replace(src: Path, dst: Path, retries: int = 10) -> None:
        """Windows：目標檔被編輯器開啟時 replace 會 WinError 5，重試後改 copy。"""
        last_err: OSError | None = None
        for attempt in range(retries):
            try:
                os.replace(src, dst)
                return
            except OSError as exc:
                last_err = exc
                time.sleep(0.2 * (attempt + 1))

        try:
            shutil.copy2(src, dst)
            src.unlink(missing_ok=True)
            return
        except OSError:
            pass

        if last_err:
            raise PermissionError(
                f"無法寫入 {dst}（存取被拒）。請關閉正在開啟此 CSV 的程式（如 Cursor、Excel）後重試。"
            ) from last_err
        raise PermissionError(f"無法寫入 {dst}")

    def write(self, name: str, df: pd.DataFrame) -> None:
        p = self.path(name)
        tmp = p.with_suffix(p.suffix + ".tmp")
        try:
            df.to_csv(tmp, index=False)
            self._atomic_replace(tmp, p)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

    @staticmethod
    def merge_upsert(
        existing: pd.DataFrame,
        new_df: pd.DataFrame,
        keys: list[str],
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        if new_df.empty:
            return existing
        new_df = new_df.copy()
        if existing.empty:
            out = new_df
        else:
            existing = existing.copy()
            for k in keys:
                existing[k] = existing[k].astype(str)
                new_df[k] = new_df[k].astype(str)
            out = pd.concat([existing, new_df], ignore_index=True)
            out = out.drop_duplicates(subset=keys, keep="last")
        if columns:
            out = out[columns]
        return out

    def upsert(
        self,
        name: str,
        new_df: pd.DataFrame,
        keys: list[str],
        columns: list[str] | None = None,
    ) -> pd.DataFrame:
        if new_df.empty:
            return self.read(name, columns)

        existing = self.read(name, columns)
        out = self.merge_upsert(existing, new_df, keys, columns)
        self.write(name, out)
        return out

    def delete_where(self, name: str, filters: dict[str, Any]) -> None:
        df = self.read(name)
        if df.empty:
            return
        mask = pd.Series(True, index=df.index)
        for col, val in filters.items():
            mask &= df[col].astype(str) == str(val)
        self.write(name, df[~mask])

    def append(self, name: str, new_df: pd.DataFrame, columns: list[str] | None = None) -> pd.DataFrame:
        existing = self.read(name, columns)
        if "id" in (columns or []) and "id" in new_df.columns:
            max_id = 0
            if not existing.empty and existing["id"].notna().any():
                max_id = int(pd.to_numeric(existing["id"], errors="coerce").max() or 0)
            new_df = new_df.copy()
            start = max_id + 1
            new_df["id"] = range(start, start + len(new_df))

        out = pd.concat([existing, new_df], ignore_index=True)
        if columns:
            out = out[columns]
        self.write(name, out)
        return out

    @staticmethod
    def to_json_col(value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def from_json_col(value: Any) -> Any:
        if pd.isna(value) or value is None or value == "":
            return []
        if isinstance(value, (list, dict)):
            return value
        try:
            return json.loads(str(value))
        except json.JSONDecodeError:
            return []
