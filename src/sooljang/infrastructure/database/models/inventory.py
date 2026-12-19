"""구매처·구매 건·개별 병 모델 (v2.0)."""

from __future__ import annotations

import datetime
import enum
import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sooljang.infrastructure.database.base import Base, EntityMixin, str_enum_column
from sooljang.infrastructure.database.models.product import Sku
from sooljang.infrastructure.database.models.storage_location import StorageLocation


class VendorKind(enum.StrEnum):
    """구매처 종류."""

    MART = "mart"
    ONLINE = "online"
    DUTY_FREE = "duty_free"
    BOTTLE_SHOP = "bottle_shop"
    BAR = "bar"
    BREWERY = "brewery"
    EVENT = "event"
    GIFT = "gift"
    OTHER = "other"


class BottleStatus(enum.StrEnum):
    """개별 병의 상태."""

    UNOPENED = "unopened"
    OPEN = "open"
    FINISHED = "finished"
    GIFTED = "gifted"
    SOLD = "sold"


IN_STOCK_STATUSES = frozenset({BottleStatus.UNOPENED, BottleStatus.OPEN})


class Vendor(Base, EntityMixin):
    """구매처."""

    __tablename__ = "vendor"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[VendorKind] = mapped_column(
        str_enum_column(VendorKind, "vendor_kind"),
        nullable=False,
        default=VendorKind.OTHER,
    )
    url: Mapped[str | None] = mapped_column(Text, default=None)
    note: Mapped[str | None] = mapped_column(Text, default=None)

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_vendor_user_id_name"),
        Index("ix_vendor_user_id_updated_at", "user_id", "updated_at"),
    )

    def __repr__(self) -> str:
        return f"<Vendor {self.name!r} kind={self.kind}>"


class Purchase(Base, EntityMixin):
    """구매 건. 금액에서 `NULL` 은 미기록, `0` 은 선물/무료를 뜻한다."""

    __tablename__ = "purchase"

    sku_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("sku.id", ondelete="CASCADE"), nullable=False
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("vendor.id", ondelete="SET NULL"), default=None
    )
    purchased_on: Mapped[datetime.date | None] = mapped_column(Date, default=None)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    unit_list_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)
    unit_paid_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)

    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="KRW")
    fx_rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), default=None)
    foreign_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), default=None)

    discount_note: Mapped[str | None] = mapped_column(Text, default=None)
    import_note: Mapped[str | None] = mapped_column(Text, default=None)
    # 수정·분할·삭제 이력에서도 보존할 원본 행의 식별자. 메모와 분리한다.
    import_source_id: Mapped[str | None] = mapped_column(String(64), default=None)

    sku: Mapped[Sku] = relationship("Sku", lazy="selectin")
    vendor: Mapped[Vendor | None] = relationship("Vendor", lazy="selectin")
    bottles: Mapped[list[Bottle]] = relationship(
        "Bottle", back_populates="purchase", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint(
            "unit_list_price IS NULL OR unit_list_price >= 0", name="unit_list_price_non_negative"
        ),
        CheckConstraint(
            "unit_paid_price IS NULL OR unit_paid_price >= 0", name="unit_paid_price_non_negative"
        ),
        CheckConstraint("fx_rate IS NULL OR fx_rate > 0", name="fx_rate_positive"),
        CheckConstraint(
            "foreign_unit_price IS NULL OR fx_rate IS NOT NULL", name="foreign_price_needs_fx_rate"
        ),
        CheckConstraint("char_length(currency) = 3", name="currency_is_iso4217"),
        Index("ix_purchase_sku_id", "sku_id"),
        Index("ix_purchase_user_id_purchased_on", "user_id", "purchased_on"),
        Index("ix_purchase_user_id_updated_at", "user_id", "updated_at"),
        Index("ix_purchase_user_id_deleted_at_sku_id", "user_id", "deleted_at", "sku_id"),
        Index(
            "ix_purchase_user_id_import_source_id",
            "user_id",
            "import_source_id",
            postgresql_where="import_source_id IS NOT NULL",
        ),
    )

    def __repr__(self) -> str:
        return f"<Purchase sku={self.sku_id} qty={self.quantity}>"


class Bottle(Base, EntityMixin):
    """개별 병. 단일 `storage_location_id` 로 보관 위치를 참조한다."""

    __tablename__ = "bottle"

    purchase_id: Mapped[uuid.UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("purchase.id", ondelete="CASCADE"), nullable=False
    )
    label_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[BottleStatus] = mapped_column(
        str_enum_column(BottleStatus, "bottle_status"),
        nullable=False,
        default=BottleStatus.UNOPENED,
    )
    opened_on: Mapped[datetime.date | None] = mapped_column(Date, default=None)
    finished_on: Mapped[datetime.date | None] = mapped_column(Date, default=None)
    remaining_ml: Mapped[int | None] = mapped_column(Integer, default=None)
    storage_location_id: Mapped[uuid.UUID | None] = mapped_column(
        PgUUID(as_uuid=True),
        ForeignKey("storage_location.id", ondelete="SET NULL"),
        default=None,
    )
    note: Mapped[str | None] = mapped_column(Text, default=None)

    purchase: Mapped[Purchase] = relationship("Purchase", back_populates="bottles")
    storage_location: Mapped[StorageLocation | None] = relationship(
        "StorageLocation", lazy="selectin"
    )

    __table_args__ = (
        UniqueConstraint("purchase_id", "label_no", name="uq_bottle_purchase_id_label_no"),
        CheckConstraint("label_no > 0", name="label_no_positive"),
        CheckConstraint("remaining_ml IS NULL OR remaining_ml >= 0", name="remaining_non_negative"),
        CheckConstraint(
            "status <> 'unopened' OR opened_on IS NULL", name="unopened_has_no_opened_on"
        ),
        CheckConstraint(
            "status <> 'finished' OR remaining_ml = 0", name="finished_has_zero_remaining"
        ),
        CheckConstraint(
            "opened_on IS NULL OR finished_on IS NULL OR finished_on >= opened_on",
            name="finished_after_opened",
        ),
        Index("ix_bottle_purchase_id_status", "purchase_id", "status"),
        Index("ix_bottle_user_id_status", "user_id", "status"),
        Index("ix_bottle_storage_location_id", "storage_location_id"),
        Index("ix_bottle_user_id_updated_at", "user_id", "updated_at"),
    )

    @property
    def counts_as_stock(self) -> bool:
        return self.status in IN_STOCK_STATUSES

    def __repr__(self) -> str:
        return f"<Bottle purchase={self.purchase_id} no={self.label_no} {self.status}>"
