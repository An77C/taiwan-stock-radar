from __future__ import annotations

import httpx

from src.config.settings import Settings

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"
MAX_LEN = 4000


def send_telegram_message(settings: Settings, text: str) -> bool:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        print("Telegram 未設定，略過推送")
        return False

    url = TELEGRAM_API.format(token=settings.telegram_bot_token)
    chunks = [text[i : i + MAX_LEN] for i in range(0, len(text), MAX_LEN)] or [text]

    with httpx.Client(timeout=30.0) as client:
        for chunk in chunks:
            resp = client.post(
                url,
                json={
                    "chat_id": settings.telegram_chat_id,
                    "text": chunk,
                    "parse_mode": "Markdown",
                },
            )
            if resp.status_code != 200:
                # Markdown 失敗時改純文字
                resp = client.post(
                    url,
                    json={"chat_id": settings.telegram_chat_id, "text": chunk},
                )
            resp.raise_for_status()
    return True
