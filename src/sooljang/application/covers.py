"""제품의 대표 이미지. 인터넷에서 구한 이미지만 대표가 되고, 대표는 여기서만 바꾼다.

내 사진은 어떤 경로로도 대표가 되지 않는다. 대표가 없는 제품은 화면이 주종 그림을 보인다.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.attachments import (
    cleanup_unreferenced,
    ensure_owner_exists,
    save_image_files,
)
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import (
    Attachment,
    AttachmentKind,
    Bottle,
    Product,
    Purchase,
    Sku,
    TastingSession,
)
from sooljang.infrastructure.media import ProcessedImage

GALLERY_LIMIT = 200

#: exact 같은 술 · edition 연도나 도안이 다를 수 있음 · pack 묶음이나 다른 용기 · chosen 직접 고름
type CoverMatch = Literal["exact", "edition", "pack", "chosen"]


def _web_address(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("http:// 또는 https:// 주소여야 합니다")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("계정 정보가 든 주소는 저장하지 않습니다")
    return value


type WebAddress = Annotated[str, Field(max_length=2000), AfterValidator(_web_address)]


class CoverSource(BaseModel):
    """대표 이미지를 구한 곳. 이미지와 함께 저장한다."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    image_url: WebAddress
    page_url: WebAddress
    title: str | None = Field(default=None, max_length=300)
    match: CoverMatch
    fetched_at: AwareDatetime
    #: 내려받은 원본의 지문. 같은 이미지를 다시 받았는지 확인한다.
    original_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CoverChoice(BaseModel):
    """대표로 쓸 인터넷 이미지. 서버가 이 주소에서 다시 받아 저장한다."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    image_url: WebAddress
    #: 없으면 이미지 주소를 출처로 남긴다.
    page_url: WebAddress | None = None
    title: str | None = Field(default=None, max_length=300)
    #: 화면에서 본 이미지의 지문. 그 사이 다른 이미지가 되었으면 저장하지 않는다.
    original_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


async def _point_to(
    session: AsyncSession, product_id: uuid.UUID, attachment_id: uuid.UUID | None
) -> None:
    # 대표 이미지는 편집 양식에 없는 값이다. updated_at 을 그대로 두어 열어 둔 편집 화면이
    # 충돌로 막히지 않게 한다.
    await session.execute(
        update(Product)
        .where(Product.id == product_id)
        .values(cover_attachment_id=attachment_id, updated_at=Product.updated_at)
    )


async def live_cover(
    session: AsyncSession, *, user_id: uuid.UUID, product_id: uuid.UUID
) -> Attachment | None:
    return await session.scalar(
        select(Attachment).where(
            Attachment.user_id == user_id,
            Attachment.product_id == product_id,
            Attachment.kind == AttachmentKind.COVER,
            Attachment.deleted_at.is_(None),
        )
    )


async def apply_cover(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    image: ProcessedImage,
    source: CoverSource,
    upload_dir: str,
) -> Attachment:
    """대표 이미지를 바꾸고 커밋한다. 이전 대표 이미지는 행과 파일을 함께 정리한다."""
    await lock_user_writes(session, user_id)
    await ensure_owner_exists(
        session,
        user_id=user_id,
        product_id=product_id,
        purchase_id=None,
        bottle_id=None,
        tasting_session_id=None,
    )
    details = source.model_dump(mode="json")
    current = await live_cover(session, user_id=user_id, product_id=product_id)
    if current is not None and current.sha256 == image.sha256:
        current.source = details
        await _point_to(session, product_id, current.id)
        await session.commit()
        return current

    paths = await save_image_files(upload_dir, user_id, image)
    try:
        if current is not None:
            current.deleted_at = utc_now()
            await session.flush()
        row = Attachment(
            user_id=user_id,
            kind=AttachmentKind.COVER,
            storage_path=paths[0],
            medium_path=paths[1],
            thumb_path=paths[2],
            content_type=image.original_content_type,
            byte_size=len(image.original_bytes),
            width=image.width,
            height=image.height,
            sha256=image.sha256,
            etag=image.etag,
            source=details,
            product_id=product_id,
        )
        session.add(row)
        await session.flush()
        await _point_to(session, product_id, row.id)
        await session.commit()
    except Exception:
        await session.rollback()
        await cleanup_unreferenced(session, user_id, upload_dir, image.sha256, paths)
        raise
    await session.refresh(row)
    if current is not None:
        await cleanup_unreferenced(
            session,
            user_id,
            upload_dir,
            current.sha256,
            (current.storage_path, current.medium_path, current.thumb_path),
        )
        await session.commit()
    return row


async def forget_cover(session: AsyncSession, row: Attachment) -> None:
    """지운 첨부가 대표였다면 제품을 주종 그림으로 되돌린다. 내 사진으로 대신하지 않는다."""
    if row.product_id is not None and row.kind == AttachmentKind.COVER:
        await _point_to(session, row.product_id, None)


async def product_photos(
    session: AsyncSession, *, user_id: uuid.UUID, product_id: uuid.UUID
) -> list[tuple[Attachment, datetime.date | None]]:
    """제품·병·시음에 붙은 내 사진과 시음 날짜. 최근에 올린 순서이며 영수증은 뺀다."""
    skus = select(Sku.id).where(
        Sku.user_id == user_id, Sku.product_id == product_id, Sku.deleted_at.is_(None)
    )
    bottles = (
        select(Bottle.id)
        .join(Purchase, Purchase.id == Bottle.purchase_id)
        .where(
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
            Purchase.deleted_at.is_(None),
            Purchase.sku_id.in_(skus),
        )
    )
    rows = await session.execute(
        select(Attachment, TastingSession.tasted_on)
        .outerjoin(TastingSession, TastingSession.id == Attachment.tasting_session_id)
        .where(
            Attachment.user_id == user_id,
            Attachment.deleted_at.is_(None),
            Attachment.kind.not_in([AttachmentKind.COVER, AttachmentKind.RECEIPT]),
            (Attachment.product_id == product_id)
            | Attachment.bottle_id.in_(bottles)
            | ((TastingSession.product_id == product_id) & TastingSession.deleted_at.is_(None)),
        )
        .order_by(Attachment.created_at.desc(), Attachment.id.desc())
    )
    return [(attachment, tasted_on) for attachment, tasted_on in rows]
