"""제품과 규격 모델 (v2.0)."""

from __future__ import annotations

import enum
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sooljang.infrastructure.database.base import Base, EntityMixin, str_enum_column
from sooljang.infrastructure.database.models.category import Category, Producer, Variety
from sooljang.infrastructure.database.models.tag import ProductTag

#: v2.0 통합 평점 스케일: 10점 만점 1점 단위 정수 (0~10, NULL=미평가).
MAX_RATING = 10
MIN_RATING = 0


class BarcodeType(enum.StrEnum):
    """바코드 규격."""

    EAN13 = "ean13"
    UPCA = "upca"
    EAN8 = "ean8"
    RCN = "rcn"
    OTHER = "other"


class Product(Base, EntityMixin):
    """제품. 이름·빈티지·도수로 식별되는 논리적 단위."""

    __tablename__ = "product"

    name: Mapped[str] = mapped_column(String(300), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(300), default=None)
    search_aliases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    normalized_name: Mapped[str] = mapped_column(String(300), nullable=False)

    category_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("category.id", ondelete="RESTRICT"), default=None
    )
    producer_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("producer.id", ondelete="SET NULL"), default=None
    )
    cover_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey(
            "attachment.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_product_cover_attachment_id_attachment",
        ),
        default=None,
    )

    country: Mapped[str | None] = mapped_column(String(80), default=None)
    region: Mapped[str | None] = mapped_column(String(120), default=None)
    abv: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), default=None)
    vintage: Mapped[int | None] = mapped_column(Integer, default=None)
    age_years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), default=None)

    #: 수동 총평(0~10 정수). 비워 두면 시음 세션 평균을 대표 평점으로 자동 사용한다.
    personal_rating: Mapped[int | None] = mapped_column(SmallInteger, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)
    import_note: Mapped[str | None] = mapped_column(Text, default=None)

    category: Mapped[Category | None] = relationship("Category", lazy="selectin")
    producer: Mapped[Producer | None] = relationship("Producer", lazy="selectin")
    skus: Mapped[list[Sku]] = relationship(
        "Sku", back_populates="product", cascade="all, delete-orphan"
    )
    varieties: Mapped[list[ProductVariety]] = relationship(
        "ProductVariety", back_populates="product", cascade="all, delete-orphan"
    )
    product_tags: Mapped[list[ProductTag]] = relationship(
        "ProductTag", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint("abv IS NULL OR (abv >= 0 AND abv <= 100)", name="abv_range"),
        CheckConstraint("vintage IS NULL OR (vintage BETWEEN 1800 AND 2200)", name="vintage_range"),
        CheckConstraint("age_years IS NULL OR age_years >= 0", name="age_years_non_negative"),
        CheckConstraint(
            "personal_rating IS NULL OR (personal_rating >= 0 AND personal_rating <= 10)",
            name="personal_rating_range",
        ),
        Index("ix_product_user_id_deleted_at_category_id", "user_id", "deleted_at", "category_id"),
        Index(
            "uq_product_identity",
            "user_id",
            "normalized_name",
            "vintage",
            "abv",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where="deleted_at IS NULL",
        ),
        Index(
            "ix_product_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
        Index("ix_product_user_id_updated_at", "user_id", "updated_at"),
    )

    def __repr__(self) -> str:
        return f"<Product {self.name!r} vintage={self.vintage}>"


class ProductVariety(Base, EntityMixin):
    """제품과 품종의 다대다 연결."""

    __tablename__ = "product_variety"

    product_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False
    )
    variety_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("variety.id", ondelete="CASCADE"), nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    product: Mapped[Product] = relationship("Product", back_populates="varieties")
    variety: Mapped[Variety] = relationship("Variety", lazy="selectin")

    __table_args__ = (
        UniqueConstraint(
            "product_id", "variety_id", name="uq_product_variety_product_id_variety_id"
        ),
        Index("ix_product_variety_user_id_updated_at", "user_id", "updated_at"),
    )


class Sku(Base, EntityMixin):
    """규격. 용량별 단위이며 바코드 매칭과 단위 가격 계산의 기준이다."""

    __tablename__ = "sku"

    product_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("product.id", ondelete="CASCADE"), nullable=False
    )
    volume_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    barcode: Mapped[str | None] = mapped_column(String(64), default=None)
    barcode_type: Mapped[BarcodeType | None] = mapped_column(
        str_enum_column(BarcodeType, "barcode_type"), default=None
    )
    package_note: Mapped[str | None] = mapped_column(Text, default=None)

    product: Mapped[Product] = relationship("Product", back_populates="skus")

    __table_args__ = (
        CheckConstraint("volume_ml > 0", name="volume_positive"),
        UniqueConstraint("product_id", "volume_ml", name="uq_sku_product_id_volume_ml"),
        Index(
            "uq_sku_user_id_barcode",
            "user_id",
            "barcode",
            unique=True,
            postgresql_where="barcode IS NOT NULL AND deleted_at IS NULL",
        ),
        Index("ix_sku_user_id_updated_at", "user_id", "updated_at"),
    )

    def __repr__(self) -> str:
        return f"<Sku product={self.product_id} volume={self.volume_ml}ml>"
