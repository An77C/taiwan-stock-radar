from __future__ import annotations

from src.config.settings import Settings
from src.data.finmind_client import FinMindClient


def create_finmind_client(settings: Settings) -> FinMindClient:
    return FinMindClient(
        settings.finmind_token,
        interval_sec=settings.finmind_request_interval_sec,
        timeout_sec=settings.finmind_timeout_sec,
        max_retries=settings.finmind_max_retries,
    )
