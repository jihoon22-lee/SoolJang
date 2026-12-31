"""대표 이미지 찾기·고르기 라우터."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from sooljang.api.deps import SessionDep, SettingsDep, UserDep, WebTransportDep
from sooljang.api.routes.ai import enforce_ai_rate_limit
from sooljang.api.schemas.attachments import AttachmentOut
from sooljang.api.schemas.covers import CoverSearchOut
from sooljang.application.cover_search import choose_cover, find_cover
from sooljang.application.covers import CoverChoice

router = APIRouter(prefix="/products", tags=["covers"])


@router.post(
    "/{product_id}/cover-search", response_model=CoverSearchOut, summary="대표 이미지 찾기"
)
async def search_cover(
    product_id: uuid.UUID,
    session: SessionDep,
    settings: SettingsDep,
    user_id: UserDep,
    transport: WebTransportDep,
) -> CoverSearchOut:
    """이름·주종·빈티지로 이미지를 찾는다. 확실하면 대표로 넣고, 아니면 고를 후보를 돌려준다."""
    enforce_ai_rate_limit(user_id)
    return CoverSearchOut.of(
        await find_cover(
            session, settings, user_id=user_id, product_id=product_id, transport=transport
        )
    )


@router.put("/{product_id}/cover", response_model=AttachmentOut, summary="대표 이미지 고르기")
async def put_cover(
    product_id: uuid.UUID,
    choice: CoverChoice,
    session: SessionDep,
    settings: SettingsDep,
    user_id: UserDep,
    transport: WebTransportDep,
) -> AttachmentOut:
    """고르거나 붙여 넣은 인터넷 이미지를 서버가 받아 대표로 쓴다."""
    return AttachmentOut.of(
        await choose_cover(
            session,
            settings,
            user_id=user_id,
            product_id=product_id,
            choice=choice,
            transport=transport,
        )
    )
