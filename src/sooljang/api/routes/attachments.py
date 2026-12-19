"""첨부 이미지 업로드·조회·캐시 서빙·삭제 라우터 (v2.0)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from sooljang.api.deps import SessionDep, SettingsDep, UserDep
from sooljang.api.errors import NotFoundError, ValidationFailedError
from sooljang.api.schemas.attachments import AttachmentOut
from sooljang.application.attachments import ensure_owner_exists, live_attachment_conditions
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import (
    Attachment,
    AttachmentKind,
    Product,
    TastingSession,
)
from sooljang.infrastructure.media import InvalidImageError, process_uploaded_image
from sooljang.infrastructure.storage import (
    ALLOWED_IMAGE_EXTENSIONS,
    StoredImageUnavailableError,
    UploadTooLargeError,
    delete_stored_file,
    read_stored_bytes,
    read_upload_within_limit,
    save_upload,
    sniff_image_extension,
)

router = APIRouter(prefix="/attachments", tags=["attachments"])

MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def _to_out(row: Attachment) -> AttachmentOut:
    return AttachmentOut(
        id=row.id,
        kind=row.kind,
        original_filename=row.original_filename,
        content_type=row.content_type,
        byte_size=row.byte_size,
        width=row.width,
        height=row.height,
        etag=row.etag,
        has_thumb=bool(row.thumb_path),
        caption=row.caption,
        product_id=row.product_id,
        purchase_id=row.purchase_id,
        bottle_id=row.bottle_id,
        tasting_session_id=row.tasting_session_id,
        created_at=row.created_at,
    )


async def _cleanup_unreferenced(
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


@router.post("", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    session: SessionDep,
    user_id: UserDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="라벨·시음·병·영수증 사진")],
    kind: Annotated[AttachmentKind, Form()],
    product_id: Annotated[uuid.UUID | None, Form()] = None,
    purchase_id: Annotated[uuid.UUID | None, Form()] = None,
    bottle_id: Annotated[uuid.UUID | None, Form()] = None,
    tasting_session_id: Annotated[uuid.UUID | None, Form()] = None,
    caption: Annotated[str | None, Form()] = None,
    set_as_cover: Annotated[bool, Form()] = False,
) -> AttachmentOut:
    """이미지를 검증·EXIF 제거·WebP 리사이즈(원본/미디엄/썸네일)해 저장한다."""
    owners = (product_id, purchase_id, bottle_id, tasting_session_id)
    if sum(owner is not None for owner in owners) != 1:
        raise ValidationFailedError(
            "product_id·purchase_id·bottle_id·tasting_session_id 중 정확히 하나를 지정하세요"
        )
    if set_as_cover and (product_id is None or kind == AttachmentKind.RECEIPT):
        raise ValidationFailedError("제품 사진만 대표 이미지로 지정할 수 있습니다")
    try:
        raw_data = await read_upload_within_limit(file, max_bytes=MAX_UPLOAD_BYTES)
    except UploadTooLargeError as error:
        raise ValidationFailedError(
            f"파일이 너무 큽니다. 상한은 {MAX_UPLOAD_BYTES:,} bytes 입니다"
        ) from error
    if not raw_data:
        raise ValidationFailedError("빈 파일입니다")

    sniffed = sniff_image_extension(raw_data)
    if sniffed is None:
        raise ValidationFailedError(
            f"지원하지 않는 이미지 형식입니다. 허용: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}"
        )

    try:
        processed = await run_in_threadpool(process_uploaded_image, raw_data)
    except InvalidImageError as error:
        raise ValidationFailedError(str(error)) from error

    await lock_user_writes(session, user_id)
    await ensure_owner_exists(
        session,
        user_id=user_id,
        product_id=product_id,
        purchase_id=purchase_id,
        bottle_id=bottle_id,
        tasting_session_id=tasting_session_id,
    )

    existing = await session.scalar(
        select(Attachment).where(
            Attachment.user_id == user_id,
            Attachment.sha256 == processed.sha256,
            Attachment.kind == kind,
            Attachment.product_id == product_id,
            Attachment.purchase_id == purchase_id,
            Attachment.bottle_id == bottle_id,
            Attachment.tasting_session_id == tasting_session_id,
            Attachment.deleted_at.is_(None),
        )
    )
    storage_path = await run_in_threadpool(
        save_upload,
        settings.upload_dir,
        user_id=user_id,
        sha256=processed.sha256,
        extension=processed.original_extension,
        data=processed.original_bytes,
    )
    medium_path = await run_in_threadpool(
        save_upload,
        settings.upload_dir,
        user_id=user_id,
        sha256=processed.sha256,
        extension=".webp",
        data=processed.medium_bytes,
        suffix="_med",
    )
    thumb_path = await run_in_threadpool(
        save_upload,
        settings.upload_dir,
        user_id=user_id,
        sha256=processed.sha256,
        extension=".webp",
        data=processed.thumb_bytes,
        suffix="_thumb",
    )

    if existing is not None:
        if set_as_cover and product_id is not None:
            product = await session.get(Product, product_id)
            if product is not None:
                product.cover_attachment_id = existing.id
                await session.commit()
        return _to_out(existing)

    safe_filename = file.filename[:300] if file.filename else None
    attachment = Attachment(
        user_id=user_id,
        kind=kind,
        storage_path=storage_path,
        medium_path=medium_path,
        thumb_path=thumb_path,
        original_filename=safe_filename,
        content_type=processed.original_content_type,
        byte_size=len(processed.original_bytes),
        width=processed.width,
        height=processed.height,
        sha256=processed.sha256,
        etag=processed.etag,
        caption=caption,
        product_id=product_id,
        purchase_id=purchase_id,
        bottle_id=bottle_id,
        tasting_session_id=tasting_session_id,
    )
    try:
        session.add(attachment)
        await session.flush()

        if product_id is not None and kind != AttachmentKind.RECEIPT:
            product = await session.get(Product, product_id)
            if product is not None and (set_as_cover or product.cover_attachment_id is None):
                product.cover_attachment_id = attachment.id
        elif tasting_session_id is not None:
            tasting = await session.get(TastingSession, tasting_session_id)
            if tasting is not None and tasting.photo_attachment_id is None:
                tasting.photo_attachment_id = attachment.id

        await session.commit()
    except Exception:
        await session.rollback()
        await _cleanup_unreferenced(
            session,
            user_id,
            settings.upload_dir,
            processed.sha256,
            (storage_path, medium_path, thumb_path),
        )
        raise
    await session.refresh(attachment)
    return _to_out(attachment)


@router.get("", response_model=list[AttachmentOut])
async def list_attachments(
    session: SessionDep,
    user_id: UserDep,
    product_id: uuid.UUID | None = None,
    purchase_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    tasting_session_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AttachmentOut]:
    """제품·구매·병·시음에 연결된 첨부 목록을 조회한다."""
    count = sum(key is not None for key in (product_id, purchase_id, bottle_id, tasting_session_id))
    if count > 1:
        raise ValidationFailedError("첨부 소유자를 하나만 지정하세요")
    if count:
        await ensure_owner_exists(
            session,
            user_id=user_id,
            product_id=product_id,
            purchase_id=purchase_id,
            bottle_id=bottle_id,
            tasting_session_id=tasting_session_id,
        )
    stmt = select(Attachment).where(*live_attachment_conditions(user_id))
    if purchase_id is not None:
        stmt = stmt.where(Attachment.purchase_id == purchase_id)
    if product_id is not None:
        stmt = stmt.where(Attachment.product_id == product_id)
    if bottle_id is not None:
        stmt = stmt.where(Attachment.bottle_id == bottle_id)
    if tasting_session_id is not None:
        stmt = stmt.where(Attachment.tasting_session_id == tasting_session_id)
    rows = await session.scalars(
        stmt.order_by(Attachment.created_at.desc(), Attachment.id).limit(limit).offset(offset)
    )
    return [_to_out(row) for row in rows]


@router.get("/{attachment_id}/content", response_class=Response)
async def attachment_content(
    attachment_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    user_id: UserDep,
    settings: SettingsDep,
    size: Annotated[Literal["thumb", "medium", "original"], Query()] = "medium",
) -> Response:
    """ETag/304 캐싱을 지원해 썸네일·미디엄·원본 이미지를 반환한다."""
    await lock_user_writes(session, user_id)
    row = await session.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.user_id == user_id,
            Attachment.deleted_at.is_(None),
        )
    )
    if row is None:
        raise NotFoundError("첨부 이미지를 찾을 수 없습니다")
    await ensure_owner_exists(
        session,
        user_id=user_id,
        product_id=row.product_id,
        purchase_id=row.purchase_id,
        bottle_id=row.bottle_id,
        tasting_session_id=row.tasting_session_id,
    )

    etag_value = f'"{(row.etag or row.sha256[:32])}-{size}"'
    inm = request.headers.get("if-none-match", "")
    inm_tokens = [token.strip().removeprefix("W/") for token in inm.split(",") if token.strip()]
    if "*" in inm_tokens or etag_value in inm_tokens:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={
                "ETag": etag_value,
                "Cache-Control": "private, max-age=86400, immutable",
                "Vary": "Cookie",
            },
        )

    if size == "thumb" and row.thumb_path:
        target_path, media_type = row.thumb_path, "image/webp"
    elif size == "medium" and row.medium_path:
        target_path, media_type = row.medium_path, "image/webp"
    else:
        target_path, media_type = row.storage_path, row.content_type

    try:
        data = await run_in_threadpool(
            read_stored_bytes,
            settings.upload_dir,
            target_path,
            max_bytes=MAX_UPLOAD_BYTES,
        )
    except StoredImageUnavailableError as error:
        raise NotFoundError("첨부 이미지를 찾을 수 없습니다") from error

    ext = ALLOWED_IMAGE_EXTENSIONS.get(media_type, ".webp")
    return Response(
        data,
        media_type=media_type,
        headers={
            "ETag": etag_value,
            "Cache-Control": "private, max-age=86400, immutable",
            "Vary": "Cookie",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": f'inline; filename="{row.id}{ext}"',
        },
    )


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attachment(
    attachment_id: uuid.UUID,
    session: SessionDep,
    user_id: UserDep,
    settings: SettingsDep,
) -> None:
    """첨부 이미지를 삭제하고 대표 사진 참조·미사용 디스크 파일을 정리한다."""
    await lock_user_writes(session, user_id)
    row = await session.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.user_id == user_id,
        )
    )
    if row is None:
        raise NotFoundError("첨부 이미지를 찾을 수 없습니다")

    if row.deleted_at is not None:
        # 이전 요청이 커밋 뒤 파일 정리 전 끊겼다면 같은 DELETE로 마무리한다.
        await _cleanup_unreferenced(
            session,
            user_id,
            settings.upload_dir,
            row.sha256,
            (row.storage_path, row.medium_path, row.thumb_path),
        )
        return
    row.deleted_at = utc_now()
    if row.product_id is not None:
        product = await session.get(Product, row.product_id)
        if product is not None and product.cover_attachment_id == row.id:
            next_cover = await session.scalar(
                select(Attachment.id)
                .where(
                    Attachment.user_id == user_id,
                    Attachment.product_id == row.product_id,
                    Attachment.id != row.id,
                    Attachment.kind != AttachmentKind.RECEIPT,
                    Attachment.deleted_at.is_(None),
                )
                .order_by(Attachment.created_at.asc())
                .limit(1)
            )
            product.cover_attachment_id = next_cover
    if row.tasting_session_id is not None:
        tasting = await session.get(TastingSession, row.tasting_session_id)
        if tasting is not None and tasting.photo_attachment_id == row.id:
            tasting.photo_attachment_id = None

    paths = (row.storage_path, row.medium_path, row.thumb_path)
    sha256 = row.sha256
    await session.commit()
    await _cleanup_unreferenced(session, user_id, settings.upload_dir, sha256, paths)
