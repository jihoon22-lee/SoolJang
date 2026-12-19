"""멀티 프로바이더 AI 설정·어시스턴트 라우터 (v2.0)."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status
from starlette.concurrency import run_in_threadpool

from sooljang.api.deps import SessionDep, SettingsDep, UserDep
from sooljang.api.errors import DomainError, ValidationFailedError
from sooljang.api.schemas.ai import (
    AiSettingsOverviewOut,
    FlavorSuggestOut,
    FlavorSuggestRequest,
    IntakeExtractOut,
    ProductLookupOut,
    ProductLookupRequest,
    ProviderModelsOut,
    ProviderSettingUpsert,
    ProviderStatusOut,
    ProviderTestOut,
    ProviderTestRequest,
    SommelierRequest,
    SommelierResponseOut,
)
from sooljang.application.ai_service import (
    delete_provider_setting,
    extract_intake_from_images,
    get_settings_overview,
    list_available_models,
    lookup_product_with_ai,
    recommend_from_cellar,
    suggest_flavors_from_note,
    test_provider_connection,
    upsert_provider_setting,
)
from sooljang.infrastructure.ai.providers import AiProviderError, ImageInput
from sooljang.infrastructure.database.models.ai_settings import ProviderKind
from sooljang.infrastructure.media import InvalidImageError, process_vision_image
from sooljang.infrastructure.storage import (
    UploadTooLargeError,
    read_upload_within_limit,
    sniff_image_extension,
)

router = APIRouter(prefix="/ai", tags=["ai"])

MAX_OCR_IMAGE_BYTES = 12 * 1024 * 1024
AI_RATE_LIMIT_PER_MINUTE = 20
_ai_rate_buckets: dict[uuid.UUID, deque[float]] = {}


class AiRateLimitedError(DomainError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_type = "ai-rate-limited"
    title = "AI 요청이 너무 많습니다"


def _enforce_ai_rate_limit(user_id: uuid.UUID) -> None:
    now = time.monotonic()
    bucket = _ai_rate_buckets.setdefault(user_id, deque())
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= AI_RATE_LIMIT_PER_MINUTE:
        raise AiRateLimitedError("잠시 후 다시 시도하세요 (분당 AI 요청 한도 초과)")
    bucket.append(now)


def reset_ai_rate_limiter() -> None:
    _ai_rate_buckets.clear()


class AiUpstreamError(DomainError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_type = "ai-provider-error"
    title = "AI 제공자 호출에 실패했습니다"


def _raise_ai_error(error: AiProviderError) -> None:
    err = AiUpstreamError(str(error))
    # 외부 인증 거절이 앱 세션 만료로 전파되면 작성 중인 사용자 기록이 지워진다.
    err.status_code = 502 if error.status_code in {401, 403} else error.status_code
    raise err from error


@router.get("/settings", response_model=AiSettingsOverviewOut, summary="AI·검색 제공자 상태")
async def list_ai_settings(
    session: SessionDep, settings: SettingsDep, user_id: UserDep
) -> AiSettingsOverviewOut:
    return await get_settings_overview(session, settings, user_id)


@router.put(
    "/settings/{provider}", response_model=ProviderStatusOut, summary="AI·검색 제공자 설정 저장"
)
async def update_ai_setting(
    provider: ProviderKind,
    payload: ProviderSettingUpsert,
    session: SessionDep,
    settings: SettingsDep,
    user_id: UserDep,
) -> ProviderStatusOut:
    return await upsert_provider_setting(session, settings, user_id, provider, payload)


@router.delete(
    "/settings/{provider}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="저장된 제공자 설정 삭제",
)
async def remove_ai_setting(provider: ProviderKind, session: SessionDep, user_id: UserDep) -> None:
    await delete_provider_setting(session, user_id, provider)


@router.get(
    "/settings/{provider}/models",
    response_model=ProviderModelsOut,
    summary="제공자 API 에서 최신 모델 목록 조회",
)
async def fetch_ai_provider_models(
    provider: ProviderKind, session: SessionDep, settings: SettingsDep, user_id: UserDep
) -> ProviderModelsOut:
    return await list_available_models(session, settings, user_id, provider)


@router.post(
    "/settings/{provider}/test", response_model=ProviderTestOut, summary="제공자 연결 테스트"
)
async def test_ai_setting(
    provider: ProviderKind,
    session: SessionDep,
    settings: SettingsDep,
    user_id: UserDep,
    payload: ProviderTestRequest | None = None,
) -> ProviderTestOut:
    return await test_provider_connection(
        session,
        settings,
        user_id,
        provider,
        model_override=payload.model if payload else None,
    )


async def _prepare_vision_image(upload: UploadFile, *, optional: bool = False) -> ImageInput | None:
    try:
        raw = await read_upload_within_limit(upload, max_bytes=MAX_OCR_IMAGE_BYTES)
    except UploadTooLargeError as error:
        raise ValidationFailedError("이미지 크기가 12MB 제한을 초과했습니다") from error
    if not raw:
        if optional:
            return None
        raise ValidationFailedError("지원하는 이미지 파일(JPG/PNG/WebP/HEIC)을 첨부하세요")
    if sniff_image_extension(raw) is None:
        raise ValidationFailedError("지원하는 이미지 파일(JPG/PNG/WebP/HEIC)을 첨부하세요")
    try:
        vision_bytes = await run_in_threadpool(process_vision_image, raw)
    except InvalidImageError as error:
        raise ValidationFailedError(str(error)) from error
    return ImageInput(data=vision_bytes, media_type="image/webp")


@router.post(
    "/extract-intake",
    response_model=IntakeExtractOut,
    summary="라벨 + 영수증 원샷 AI OCR 등록 추출",
)
async def ai_extract_intake(
    session: SessionDep,
    settings: SettingsDep,
    user_id: UserDep,
    label_image: Annotated[UploadFile, File(description="병 라벨 사진")],
    receipt_image: Annotated[UploadFile | None, File(description="선택 영수증 사진")] = None,
    provider: Annotated[ProviderKind | None, Form()] = None,
) -> IntakeExtractOut:
    _enforce_ai_rate_limit(user_id)
    if receipt_image is not None:
        prepared_label, prepared_receipt = await asyncio.gather(
            _prepare_vision_image(label_image),
            _prepare_vision_image(receipt_image, optional=True),
        )
        assert prepared_label is not None
        images = [prepared_label] + ([prepared_receipt] if prepared_receipt is not None else [])
    else:
        prepared_label = await _prepare_vision_image(label_image)
        assert prepared_label is not None
        images = [prepared_label]
    try:
        return await extract_intake_from_images(
            session, settings, user_id, images=images, preferred_provider=provider
        )
    except AiProviderError as error:
        _raise_ai_error(error)
        raise  # pragma: no cover


@router.post(
    "/sommelier", response_model=SommelierResponseOut, summary="오늘 뭐 마실까? AI 소믈리에"
)
async def ai_sommelier(
    payload: SommelierRequest, session: SessionDep, settings: SettingsDep, user_id: UserDep
) -> SommelierResponseOut:
    _enforce_ai_rate_limit(user_id)
    try:
        return await recommend_from_cellar(
            session,
            settings,
            user_id,
            mood=payload.mood,
            pairing=payload.pairing,
            open_only=payload.open_only,
            category_hint=payload.category_hint,
            preferred_provider=payload.provider,
        )
    except AiProviderError as error:
        _raise_ai_error(error)
        raise  # pragma: no cover


@router.post(
    "/lookup-product", response_model=ProductLookupOut, summary="경량 검색 + AI 제품·시세 조회"
)
async def ai_lookup_product(
    payload: ProductLookupRequest, session: SessionDep, settings: SettingsDep, user_id: UserDep
) -> ProductLookupOut:
    _enforce_ai_rate_limit(user_id)
    try:
        return await lookup_product_with_ai(
            session,
            settings,
            user_id,
            query=payload.query,
            use_web_search=payload.use_web_search,
            volume_ml=payload.volume_ml,
            preferred_provider=payload.provider,
        )
    except AiProviderError as error:
        _raise_ai_error(error)
        raise  # pragma: no cover


@router.post(
    "/suggest-flavors", response_model=FlavorSuggestOut, summary="시음 노트 향미 태그 추천"
)
async def ai_suggest_flavors(
    payload: FlavorSuggestRequest, session: SessionDep, settings: SettingsDep, user_id: UserDep
) -> FlavorSuggestOut:
    _enforce_ai_rate_limit(user_id)
    try:
        return await suggest_flavors_from_note(
            session,
            settings,
            user_id,
            note=payload.note,
            category_path=payload.category_path,
            preferred_provider=payload.provider,
        )
    except AiProviderError as error:
        _raise_ai_error(error)
        raise  # pragma: no cover
