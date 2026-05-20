from __future__ import annotations

from datetime import datetime

import pandas as pd

from src.storage.csv_store import CsvStore
from src.storage.schema import SYNC_RUNS_COLUMNS


def log_sync_run(
    store: CsvStore,
    job_name: str,
    trade_date: str,
    status: str,
    error: str | None = None,
) -> None:
    row = pd.DataFrame(
        [
            {
                "job_name": job_name,
                "trade_date": trade_date,
                "status": status,
                "error": error or "",
                "finished_at": datetime.now().isoformat(timespec="seconds"),
            }
        ]
    )
    store.append("sync_runs.csv", row, SYNC_RUNS_COLUMNS)
