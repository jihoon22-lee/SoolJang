"""위시리스트(사고 싶은 술) 모델.

v1 의 `interest`·`interest_conversion`·`price_watch` 목표가를 하나의 깔끔한 테이블로 통합한다.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from sooljang.infrastructure.database.base import Base, EntityMixin


class WishlistItem(Base, EntityMixin):
    """사고 싶은 술과 목표가·참고 링크·구매 전환 추적."""

    __tablename__ = "wishlist_item"

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(300), default=None)
    category_name: Mapped[str | None] = mapped_column(String(120), default=None)
    abv: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None)
    vintage: Mapped[int | None] = mapped_column(Integer, default=None)
    age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), default=None)
    volume_ml: Mapped[int | None] = mapped_column(Integer, default=None)

    target_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KRW")
    reference_urls: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    note: Mapped[str | None] = mapped_column(Text, default=None)

    archived_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    converted_product_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="SET NULL"), default=None
    )
    converted_purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("purchase.id", ondelete="SET NULL"), default=None
    )

    __table_args__ = (
        CheckConstraint(
            "target_price IS NULL OR target_price >= 0", name="target_price_non_negative"
        ),
        CheckConstraint("volume_ml IS NULL OR volume_ml > 0", name="volume_ml_positive"),
        CheckConstraint("char_length(currency) = 3", name="currency_is_iso4217"),
        Index("ix_wishlist_item_user_id_archived_at", "user_id", "archived_at"),
    )

    def __repr__(self) -> str:
        return f"<WishlistItem {self.name!r} target={self.target_price}>"
