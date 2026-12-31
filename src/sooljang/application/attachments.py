"""첨부의 직접 소유자 및 상위 기록이 모두 살아 있어야 현재 화면에 노출한다."""

import uuid
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement
from starlette.concurrency import run_in_threadpool

from sooljang.api.errors import NotFoundError
from sooljang.application.tastings import tasting_conditions
from sooljang.application.write_locks import lock_user_writes
from sooljang.infrastructure.database.models import (
    Attachment,
    Bottle,
    Product,
    Purchase,
    Sku,
    TastingSession,
)
from sooljang.infrastructure.media import ProcessedImage
from sooljang.infrastructure.storage import delete_stored_file, save_upload


async def save_image_files(
    upload_dir: str, user_id: uuid.UUID, image: ProcessedImage
) -> tuple[str, str, str]:
    """원본·미디엄·썸네일을 저장하고 상대 경로를 그 순서로 돌려준다."""

    def save(data: bytes, extension: str, suffix: str = "") -> str:
        return save_upload(
            upload_dir,
            user_id=user_id,
            sha256=image.sha256,
            extension=extension,
            data=data,
            suffix=suffix,
        )

    original = await run_in_threadpool(save, image.original_bytes, image.original_extension)
    medium = original
    if image.medium_bytes != image.original_bytes:
        medium = await run_in_threadpool(save, image.medium_bytes, ".webp", "_med")
    thumb = await run_in_threadpool(save, image.thumb_bytes, ".webp", "_thumb")
    return original, medium, thumb


async def cleanup_unreferenced(
    session: AsyncSession,
    user_id: uuid.UUID,
    upload_dir: str,
    sha256: str,
    paths: tuple[str | None, ...],
) -> None:
    """커밋 후 새 잠금을 잡는다. 중간에 업로드가 끝났다면 그 파일은 보존한다."""
    await lock_user_writes(session, user_id)
    referenced = await session.scalar(
        select(Attachment.id)
        .where(
            Attachment.user_id == user_id,
            Attachment.sha256 == sha256,
            Attachment.deleted_at.is_(None),
        )
        .limit(1)
    )
    if referenced is None:
        for path in paths:
            await run_in_threadpool(delete_stored_file, upload_dir, path)


def _owners(user_id: uuid.UUID) -> dict[str, Select[Any]]:
    products = select(Product.id).where(Product.user_id == user_id, Product.deleted_at.is_(None))
    skus = select(Sku.id).where(
        Sku.user_id == user_id, Sku.deleted_at.is_(None), Sku.product_id.in_(products)
    )
    purchases = select(Purchase.id).where(
        Purchase.user_id == user_id, Purchase.deleted_at.is_(None), Purchase.sku_id.in_(skus)
    )
    bottles = select(Bottle.id).where(
        Bottle.user_id == user_id, Bottle.deleted_at.is_(None), Bottle.purchase_id.in_(purchases)
    )
    tastings = select(TastingSession.id).where(*tasting_conditions(user_id))
    return {"제품": products, "구매": purchases, "병": bottles, "시음 기록": tastings}


def live_attachment_conditions(user_id: uuid.UUID) -> list[ColumnElement[bool]]:
    live = _owners(user_id)
    return [
        Attachment.user_id == user_id,
        Attachment.deleted_at.is_(None),
        or_(
            Attachment.product_id.in_(live["제품"]),
            Attachment.purchase_id.in_(live["구매"]),
            Attachment.bottle_id.in_(live["병"]),
            Attachment.tasting_session_id.in_(live["시음 기록"]),
        ),
    ]


async def ensure_owner_exists(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID | None,
    purchase_id: uuid.UUID | None,
    bottle_id: uuid.UUID | None,
    tasting_session_id: uuid.UUID | None,
) -> None:
    for name, key in (
        ("제품", product_id),
        ("구매", purchase_id),
        ("병", bottle_id),
        ("시음 기록", tasting_session_id),
    ):
        if key is not None:
            query = _owners(user_id)[name]
            if not await session.scalar(query.where(query.selected_columns.id == key)):
                raise NotFoundError(f"{name}을 찾을 수 없습니다")
            return
    raise NotFoundError("첨부 소유자를 찾을 수 없습니다")


async def split_purchase_attachments(
    session: AsyncSession, user_id: uuid.UUID, source: uuid.UUID, children: list[uuid.UUID]
) -> None:
    """첫 구매 건에 원래 ID를 유지하고 나머지 건에는 같은 파일을 가리키는 참조만 만든다."""
    rows = await session.scalars(
        select(Attachment).where(
            Attachment.user_id == user_id,
            Attachment.purchase_id == source,
            Attachment.deleted_at.is_(None),
        )
    )
    for row in rows:
        row.purchase_id = children[0]
        for child in children[1:]:
            session.add(
                Attachment(
                    purchase_id=child,
                    user_id=user_id,
                    kind=row.kind,
                    storage_path=row.storage_path,
                    thumb_path=row.thumb_path,
                    medium_path=row.medium_path,
                    original_filename=row.original_filename,
                    content_type=row.content_type,
                    byte_size=row.byte_size,
                    width=row.width,
                    height=row.height,
                    sha256=row.sha256,
                    etag=row.etag,
                    caption=row.caption,
                    created_at=row.created_at,
                )
            )
