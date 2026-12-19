"""첨부 이미지 응답 스키마 (v2.0)."""

from __future__ import annotations

import datetime
import uuid

from pydantic import BaseModel, ConfigDict

from sooljang.infrastructure.database.models import AttachmentKind


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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
