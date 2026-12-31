"""시음 기록과 미디어 첨부 모델 (v2.0).

보유 병 시음뿐 아니라 바·외식에서 잔으로 마신 비보유 시음(`bottle_id=NULL`, `sku_id=NULL`)도
`product_id` 직접 연결로 깔끔하게 기록한다.
"""

from __future__ import annotations

import datetime
import enum
import uuid
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sooljang.infrastructure.database.base import Base, EntityMixin, str_enum_column

MAX_RATING = 10
MIN_RATING = 0


class AttachmentKind(enum.StrEnum):
    """첨부 이미지 종류."""

    LABEL = "label"
    TASTING = "tasting"
    BOTTLE = "bottle"
    RECEIPT = "receipt"
    OTHER = "other"
    #: 인터넷에서 구한 대표 이미지. 서버가 출처와 함께 만들며 직접 올릴 수 없다.
    COVER = "cover"


class TastingSession(Base, EntityMixin):
    """한 번의 시음 기록 (10점 만점 정수 평점, 향미 태그, 5축 감각 프로필, 시음 사진)."""

    __tablename__ = "tasting_session"

    product_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False
    )
    bottle_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("bottle.id", ondelete="CASCADE"), default=None
    )
    sku_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sku.id", ondelete="SET NULL"), default=None
    )
    tasted_on: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    poured_ml: Mapped[int | None] = mapped_column(Integer, default=None)
    #: 10점 만점 1점 단위 정수 (0~10, NULL=미평가).
    rating: Mapped[int | None] = mapped_column(SmallInteger, default=None)

    nose: Mapped[str | None] = mapped_column(Text, default=None)
    palate: Mapped[str | None] = mapped_column(Text, default=None)
    finish: Mapped[str | None] = mapped_column(Text, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)
    #: 주종별 구조화 향미 태그 (예: ["피트", "바닐라", "셰리"]).
    flavor_tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    #: 선택형 5축 감각 점수 (body/sweetness/acidity/intensity/finish, 각 1~5).
    sensory_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB, default=None)
    photo_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey(
            "attachment.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_tasting_session_photo_attachment_id_attachment",
        ),
        default=None,
    )

    place: Mapped[str | None] = mapped_column(String(200), default=None)
    companions: Mapped[str | None] = mapped_column(Text, default=None)

    bottle: Mapped[object | None] = relationship("Bottle", lazy="selectin")
    attachments: Mapped[list[Attachment]] = relationship(
        "Attachment",
        back_populates="tasting_session",
        foreign_keys="Attachment.tasting_session_id",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint("poured_ml IS NULL OR poured_ml > 0", name="poured_ml_positive"),
        CheckConstraint(
            "rating IS NULL OR (rating >= 0 AND rating <= 10)",
            name="rating_within_range",
        ),
        Index("ix_tasting_session_product_id_tasted_on", "product_id", "tasted_on"),
        Index("ix_tasting_session_bottle_id_tasted_on", "bottle_id", "tasted_on"),
        Index("ix_tasting_session_sku_id_tasted_on", "sku_id", "tasted_on"),
        Index("ix_tasting_session_user_id_tasted_on", "user_id", "tasted_on"),
        Index("ix_tasting_session_user_id_updated_at", "user_id", "updated_at"),
        Index(
            "ix_tasting_session_user_id_deleted_at_product_id",
            "user_id",
            "deleted_at",
            "product_id",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<TastingSession product={self.product_id} on={self.tasted_on} rating={self.rating}>"
        )


class Attachment(Base, EntityMixin):
    """첨부 이미지 메타데이터(원본 + WebP 썸네일/미디엄 + ETag)."""

    __tablename__ = "attachment"

    kind: Mapped[AttachmentKind] = mapped_column(
        str_enum_column(AttachmentKind, "attachment_kind"),
        nullable=False,
        default=AttachmentKind.OTHER,
    )
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_path: Mapped[str | None] = mapped_column(String(500), default=None)
    medium_path: Mapped[str | None] = mapped_column(String(500), default=None)
    original_filename: Mapped[str | None] = mapped_column(String(300), default=None)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int | None] = mapped_column(Integer, default=None)
    height: Mapped[int | None] = mapped_column(Integer, default=None)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    etag: Mapped[str | None] = mapped_column(String(64), default=None)
    caption: Mapped[str | None] = mapped_column(Text, default=None)
    #: 대표 이미지를 구한 곳(이미지·페이지 주소, 제목, 일치 정도, 받은 시각). 내 사진은 비운다.
    source: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), default=None)

    product_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), default=None
    )
    purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("purchase.id", ondelete="CASCADE"), default=None
    )
    bottle_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("bottle.id", ondelete="CASCADE"), default=None
    )
    tasting_session_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tasting_session.id", ondelete="CASCADE"), default=None
    )

    tasting_session: Mapped[TastingSession | None] = relationship(
        "TastingSession",
        back_populates="attachments",
        foreign_keys=[tasting_session_id],
    )

    __table_args__ = (
        CheckConstraint("byte_size > 0", name="byte_size_positive"),
        CheckConstraint(
            "(product_id IS NOT NULL)::int + (bottle_id IS NOT NULL)::int"
            " + (purchase_id IS NOT NULL)::int"
            " + (tasting_session_id IS NOT NULL)::int = 1",
            name="attachment_has_exactly_one_owner",
        ),
        CheckConstraint(
            "kind <> 'cover' OR (product_id IS NOT NULL"
            " AND source ->> 'image_url' IS NOT NULL AND source ->> 'page_url' IS NOT NULL)",
            name="cover_has_source",
        ),
        Index(
            "uq_attachment_live_cover",
            "product_id",
            unique=True,
            postgresql_where=text("kind = 'cover' AND deleted_at IS NULL"),
        ),
        Index(
            "uq_attachment_user_sha256_kind_owner",
            "user_id",
            "sha256",
            "kind",
            "product_id",
            "bottle_id",
            "tasting_session_id",
            "purchase_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_attachment_product_id", "product_id"),
        Index("ix_attachment_purchase_id", "purchase_id"),
        Index("ix_attachment_bottle_id", "bottle_id"),
        Index("ix_attachment_tasting_session_id", "tasting_session_id"),
        Index("ix_attachment_user_id_updated_at", "user_id", "updated_at"),
        Index("ix_attachment_user_id_sha256", "user_id", "sha256"),
    )

    def __repr__(self) -> str:
        return f"<Attachment {self.kind} {self.storage_path!r}>"
