"""구조화 로깅과 운영 알림 Webhook 단위 테스트."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from sooljang.infrastructure.alerts import build_webhook_payload, send_alert
from sooljang.logging_config import (
    JsonLogFormatter,
    TextLogFormatter,
    configure_logging,
    scrub_text,
)


def test_scrub_text_redacts_api_keys_and_session_cookies() -> None:
    sample = (
        "err sk-1234567890abcdef123456 sooljang_session=secretval "  # scan-secrets-allow
        "Bearer abcdef1234567890"
    )
    cleaned = scrub_text(sample)
    assert "sk-1234567890" not in cleaned
    assert "secretval" not in cleaned
    assert "abcdef1234567890" not in cleaned
    assert cleaned.count("[REDACTED]") == 3


def test_json_and_text_formatters_emit_structured_output() -> None:
    record = logging.LogRecord(
        name="sooljang.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="hello %s",
        args=("world",),
        exc_info=None,
    )
    record.method = "GET"
    record.path = "/api/v1/health"
    record.status_code = 200
    parsed = json.loads(JsonLogFormatter().format(record))
    assert parsed["level"] == "INFO"
    assert parsed["message"] == "hello world"
    assert parsed["status_code"] == 200
    assert "hello world" in TextLogFormatter().format(record)


def test_configure_logging_sets_handler() -> None:
    configure_logging(json_logs=True, debug=True)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0].formatter, JsonLogFormatter)
    configure_logging(json_logs=False, debug=False)
    assert isinstance(root.handlers[0].formatter, TextLogFormatter)


def test_build_webhook_payload_handles_discord_and_slack() -> None:
    discord = build_webhook_payload(
        "https://discord.com/api/webhooks/1/abc", title="실패", message="상세"
    )
    assert "content" in discord
    slack = build_webhook_payload(
        "https://hooks.slack.com/services/T/B/X", title="실패", message="상세"
    )
    assert "text" in slack


async def test_send_alert_handles_empty_invalid_and_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await send_alert("", title="t", message="m") is False
    assert await send_alert("ftp://invalid", title="t", message="m") is False

    class _Client:
        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, json: dict[str, object]) -> httpx.Response:
            return httpx.Response(204, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "AsyncClient", lambda timeout=5.0: _Client())
    assert await send_alert("https://hooks.slack.com/x", title="ok", message="body") is True
