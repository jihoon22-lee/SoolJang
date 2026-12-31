"""FastAPI 애플리케이션 팩토리 (v2.0)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from sooljang import __version__
from sooljang.api.deps import active_session
from sooljang.api.errors import ProblemDetail, register_error_handlers
from sooljang.api.private_settings import private_settings_cache
from sooljang.api.routes import (
    ai,
    attachments,
    auth,
    backup,
    barcodes,
    categories,
    covers,
    exports,
    health,
    legacy_import,
    producers,
    products,
    purchases,
    quality,
    saved_views,
    stats,
    storage_locations,
    tags,
    tastings,
    wishlist,
)
from sooljang.application.auth import purge_expired_sessions
from sooljang.config import Settings, get_settings
from sooljang.infrastructure.database.session import get_session_factory
from sooljang.logging_config import configure_logging, request_logging_middleware

API_PREFIX = "/api/v1"
SESSION_PURGE_INTERVAL_SECONDS = 6 * 3600

logger = logging.getLogger(__name__)

#: 모든 엔드포인트 공통 에러 응답. OpenAPI 에 한 번만 기술한다.
_COMMON_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ProblemDetail, "description": "잘못된 요청"},
    401: {"model": ProblemDetail, "description": "인증이 필요함"},
    403: {"model": ProblemDetail, "description": "CSRF 토큰 불일치 등 권한 문제"},
    404: {"model": ProblemDetail, "description": "대상을 찾을 수 없음"},
    409: {"model": ProblemDetail, "description": "현재 상태와 충돌"},
    422: {"model": ProblemDetail, "description": "요청 값 검증 실패"},
    429: {"model": ProblemDetail, "description": "요청이 너무 많음"},
}


async def _session_purge_loop() -> None:
    """만료된 세션을 주기적으로 정리한다."""
    while True:
        try:
            await asyncio.sleep(SESSION_PURGE_INTERVAL_SECONDS)
            async with get_session_factory().begin() as session:
                purged = await purge_expired_sessions(session)
                if purged:
                    logger.info("만료 세션 정리 완료: %d건", purged)
        except asyncio.CancelledError:
            raise
        except (SQLAlchemyError, OSError) as error:
            logger.warning("만료 세션 정리 생략: %s", type(error).__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """애플리케이션을 조립한다. 테스트가 설정을 주입할 수 있도록 인자를 받는다."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        purge_task: asyncio.Task[None] | None = None
        if settings.environment != "test":
            purge_task = asyncio.create_task(_session_purge_loop())
        application.state.session_purge_task = purge_task
        try:
            yield
        finally:
            if purge_task is not None:
                purge_task.cancel()
                await asyncio.gather(purge_task, return_exceptions=True)

    app = FastAPI(
        lifespan=lifespan,
        title="술장 (SoolJang) API",
        description=(
            "개인 주류 컬렉션 기록·관리·분석 API (v2.0).\n\n"
            "에러는 RFC 9457 Problem Details 형식이다. 파생 지표는 저장하지 않고 매번 계산하며, "
            "금액이 `null` 인 것은 가격 미기록(모수 제외), `0` 은 무료/선물(모수 포함)이다. "
            "평점은 10점 정수 체계이며, 기본 100ml당 가격·가성비는 실구매가 기준이다."
        ),
        version=__version__,
        openapi_url=None if settings.is_production else f"{API_PREFIX}/openapi.json",
        docs_url=None if settings.is_production else f"{API_PREFIX}/docs",
        redoc_url=None,
        responses=_COMMON_RESPONSES,
    )

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_error_handlers(app, cors_origins=settings.cors_origins)
    app.middleware("http")(private_settings_cache)
    app.middleware("http")(request_logging_middleware)
    if settings.environment != "test":
        configure_logging(json_logs=settings.use_json_logs, debug=settings.debug)

    # `/health` 와 `/auth` 만 인증 없이 접근한다.
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth.router, prefix=API_PREFIX)

    protected = Depends(active_session)
    for router in (
        categories.router,
        backup.router,
        products.router,
        covers.router,
        products.skus_router,
        purchases.vendors_router,
        purchases.purchases_router,
        tastings.bottles_router,
        tastings.tastings_router,
        stats.router,
        barcodes.router,
        attachments.router,
        legacy_import.router,
        saved_views.router,
        tags.router,
        storage_locations.router,
        producers.router,
        wishlist.router,
        quality.router,
        ai.router,
        exports.router,
    ):
        app.include_router(router, prefix=API_PREFIX, dependencies=[protected])
    return app
