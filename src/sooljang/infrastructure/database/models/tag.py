"""자유 태그 모델 (`#홈파티`, `#선물용`, `#재구매각` 등)."""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sooljang.infrastructure.database.base import Base, EntityMixin


class Tag(Base, EntityMixin):
    """사용자 정의 태그."""

    __tablename__ = "tag"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    color: Mapped[str | None] = mapped_column(String(32), default=None)

    __table_args__ = (
        Index(
            "uq_tag_user_id_name",
            "user_id",
            "name",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    def __repr__(self) -> str:
        return f"<Tag {self.name!r}>"


class ProductTag(Base, EntityMixin):
    """제품과 태그의 다대다 연결."""

    __tablename__ = "product_tag"

    product_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("tag.id", ondelete="CASCADE"), nullable=False
    )

    tag: Mapped[Tag] = relationship("Tag", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("product_id", "tag_id", name="uq_product_tag_product_id_tag_id"),
        Index("ix_product_tag_tag_id", "tag_id"),
    )
