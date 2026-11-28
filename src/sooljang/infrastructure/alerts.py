"""선택형 운영 알림 Webhook(Discord / Slack / Telegram 호환).

`SOOLJANG_ALERT_WEBHOOK_URL` 이 비어 있으면 조용히 건너뛴다.
알림 실패가 업무 요청이나 백업을 깨뜨리지 않도록 예외를 삼키고 로그만 남긴다.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import httpx

from sooljang.logging_config import scrub_text

logger = logging.getLogger(__name__)


def build_webhook_payload(webhook_url: str, *, title: str, message: str) -> dict[str, Any]:
    """URL 호스트에 맞춰 Discord / Slack / 일반 Webhook 페이로드를 구성한다."""
    safe_title = scrub_text(title)[:200]
    safe_message = scrub_text(message)[:1500]
    text = f"**[술장] {safe_title}**\n{safe_message}"
    host = (urlparse(webhook_url).hostname or "").lower()
    if "discord" in host:
        return {"content": text}
    return {"text": text}


async def send_alert(
    webhook_url: str,
    *,
    title: str,
    message: str,
    timeout: float = 5.0,
) -> bool:
    """Webhook 으로 운영 알림을 비동기 전송한다. 전송 성공 여부를 돌려준다."""
    url = webhook_url.strip()
    if not url:
        return False
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        logger.warning("유효하지 않은 알림 Webhook URL 입니다")
        return False
    payload = build_webhook_payload(url, title=title, message=message)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json=payload)
            return 200 <= response.status_code < 300
    except httpx.HTTPError:
        logger.warning("운영 알림 Webhook 전송에 실패했습니다", exc_info=True)
        return False
