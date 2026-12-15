"""구조화 JSON 로깅, 요청 ID 추적, 민감정보 마스킹."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|sk-ant-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,}|"
    r"Bearer\s+[A-Za-z0-9._-]{12,}|sooljang_session=[^;\s]+)",
    re.IGNORECASE,
)


def scrub_text(text: str) -> str:
    """로그 문자열에서 API 키·세션 쿠키·Bearer 토큰을 마스킹한다."""
    return _SECRET_PATTERN.sub("[REDACTED]", text)


class JsonLogFormatter(logging.Formatter):
    """운영 환경용 단일 행 JSON 로그 포매터."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_var.get(),
            "message": scrub_text(record.getMessage()),
        }
        for key in ("method", "path", "status_code", "duration_ms", "client_ip"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


class TextLogFormatter(logging.Formatter):
    """로컬 개발용 가독성 높은 텍스트 포매터."""

    def format(self, record: logging.LogRecord) -> str:
        req_id = request_id_var.get()
        message = scrub_text(record.getMessage())
        base = f"{record.levelname:<7} [{req_id}] {record.name}: {message}"
        if record.exc_info:
            return f"{base}\n{scrub_text(self.formatException(record.exc_info))}"
        return base


def configure_logging(*, json_logs: bool, debug: bool = False) -> None:
    """루트 로거에 구조화 포매터를 적용한다."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter() if json_logs else TextLogFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.DEBUG if debug else logging.INFO)


async def request_logging_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """요청별 ID를 부여하고 응답 시간·상태 코드를 구조화 로그로 남긴다."""
    incoming = request.headers.get("X-Request-ID", "").strip()
    req_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex[:12]
    token = request_id_var.set(req_id)
    started = time.perf_counter()
    logger = logging.getLogger("sooljang.http")
    try:
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        response.headers["X-Request-ID"] = req_id
        if not request.url.path.endswith("/health/live"):
            logger.info(
                "%s %s -> %s (%.1fms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "client_ip": request.headers.get("X-Real-IP")
                    or (request.client.host if request.client else "-"),
                },
            )
        return response
    finally:
        request_id_var.reset(token)
