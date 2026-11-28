"""FastAPI 애플리케이션 팩토리."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sooljang import __version__
from sooljang.api.deps import active_session
from sooljang.api.errors import ProblemDetail, register_error_handlers
from sooljang.api.private_settings import private_settings_cache
from sooljang.api.routes import (
    attachments,
    auth,
    barcodes,
    categories,
    collection_management,
    discovery,
    external_sources,
    health,
    interest_purchase,
    interests,
    legacy_import,
    llm_settings,
    ocr,
    price_watch,
    products,
    provider_connections,
    purchases,
    saved_views,
    stats,
    sync,
    tastings,
)
from sooljang.config import Settings, get_settings
from sooljang.logging_config import configure_logging, request_logging_middleware

API_PREFIX = "/api/v1"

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


def create_app(settings: Settings | None = None) -> FastAPI:
    """애플리케이션을 조립한다. 테스트가 설정을 주입할 수 있도록 인자를 받는다."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        from sooljang.application.price_watch_worker import worker_loop

        worker_status: dict[str, Any] = {"state": "disabled", "last_tick_at": None}
        application.state.price_watch_worker = worker_status
        task: asyncio.Task[None] | None = None
        if settings.price_watch_worker_enabled and settings.environment != "test":
            worker_status["state"] = "starting"
            task = asyncio.create_task(worker_loop(settings, worker_status))
        application.state.price_watch_task = task
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(
        lifespan=lifespan,
        title="술장 (SoolJang) API",
        description=(
            "개인 주류 컬렉션 기록·관리·분석 API.\n\n"
            "에러는 RFC 9457 Problem Details 형식이다. 파생 지표는 저장하지 않고 매번 "
            "계산하며, 금액이 `null` 인 것은 0원이 아니라 가격 정보가 없다는 뜻이다."
        ),
        version=__version__,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        responses=_COMMON_RESPONSES,
    )

    if settings.cors_origins:
        # 운영에서는 단일 리버스 프록시로 같은 origin 을 쓰므로 비어 있다.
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

    # `/health` 와 `/auth` 만 인증 없이 접근한다. 나머지는 **라우터 단위로** 인증을 걸어,
    # 새 라우터를 추가할 때 인증을 빠뜨려 조용히 공개 엔드포인트가 되는 일을 막는다.
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth.router, prefix=API_PREFIX)

    protected = Depends(active_session)
    for router in (
        discovery.router,
        interests.router,
        price_watch.router,
        provider_connections.router,
        interest_purchase.router,
        categories.router,
        collection_management.router,
        products.router,
        products.skus_router,
        purchases.vendors_router,
        purchases.purchases_router,
        legacy_import.router,
        tastings.bottles_router,
        tastings.tastings_router,
        stats.router,
        sync.router,
        barcodes.router,
        attachments.router,
        llm_settings.router,
        ocr.router,
        saved_views.router,
        external_sources.router,
        external_sources.lookup_router,
    ):
        app.include_router(router, prefix=API_PREFIX, dependencies=[protected])
    return app
