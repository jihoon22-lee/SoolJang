"""첨부 이미지 응답 스키마 (v2.0)."""

from __future__ import annotations

import datetime
import uuid
from typing import Self

from pydantic import BaseModel

from sooljang.application.covers import CoverMatch
from sooljang.infrastructure.database.models import Attachment, AttachmentKind


class CoverSourceOut(BaseModel):
    """대표 이미지를 구한 곳. 화면에 출처로 보인다."""

    image_url: str
    page_url: str
    title: str | None = None
    match: CoverMatch
    fetched_at: datetime.datetime


class AttachmentOut(BaseModel):
    id: uuid.UUID
    kind: AttachmentKind
    original_filename: str | None
    content_type: str
    byte_size: int
    width: int | None = None
    height: int | None = None
    etag: str | None = None
    has_thumb: bool = False
    caption: str | None
    product_id: uuid.UUID | None
    purchase_id: uuid.UUID | None
    bottle_id: uuid.UUID | None
    tasting_session_id: uuid.UUID | None
    created_at: datetime.datetime
    #: 대표 이미지에만 있다.
    source: CoverSourceOut | None = None

    @classmethod
    def of(cls, row: Attachment, **extra: object) -> Self:
        is_cover = row.kind == AttachmentKind.COVER
        return cls.model_validate(
            {
                "id": row.id,
                "kind": row.kind,
                "original_filename": row.original_filename,
                "content_type": row.content_type,
                "byte_size": row.byte_size,
                "width": row.width,
                "height": row.height,
                "etag": row.etag,
                "has_thumb": bool(row.thumb_path),
                "caption": row.caption,
                "product_id": row.product_id,
                "purchase_id": row.purchase_id,
                "bottle_id": row.bottle_id,
                "tasting_session_id": row.tasting_session_id,
                "created_at": row.created_at,
                "source": row.source if is_cover else None,
                **extra,
            }
        )


class GalleryPhotoOut(AttachmentOut):
    #: 시음에 붙은 사진이면 마신 날.
    tasted_on: datetime.date | None = None


class ProductGalleryOut(BaseModel):
    cover: AttachmentOut | None
    #: 최근에 올린 순서. 200장을 넘으면 최근 것만 담고 `total` 로 전체 수를 알린다.
    photos: list[GalleryPhotoOut]
    total: int
