"""제품·규격·구매·구매처·태그 API 스키마 (v2.0)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from sooljang.domain.purchase_fx import MAX_AMOUNT, MAX_FX_RATE, reconcile_foreign_price
from sooljang.infrastructure.database.models import BarcodeType, BottleStatus, VendorKind

_MAX_AMOUNT = MAX_AMOUNT
_MAX_FX_RATE = MAX_FX_RATE

SearchAliases = Annotated[
    list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]],
    Field(max_length=20),
]


class TagBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str | None = None


class SkuCreate(BaseModel):
    volume_ml: int = Field(gt=0, le=100_000, description="병당 용량(ml)")
    barcode: str | None = Field(default=None, max_length=64)
    barcode_type: BarcodeType | None = None
    package_note: str | None = None


class SkuUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    barcode: str | None = Field(default=None, max_length=64)
    barcode_type: BarcodeType | None = None
    package_note: str | None = None


class SkuOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    updated_at: datetime.datetime

    id: uuid.UUID
    volume_ml: int
    barcode: str | None
    barcode_type: BarcodeType | None
    package_note: str | None


class ProductBase(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    search_aliases: SearchAliases = Field(default_factory=list)
    category_id: uuid.UUID | None = None
    producer_id: uuid.UUID | None = None
    country: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100, description="도수(%)")
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0, le=Decimal("999.9"))
    #: 10점 만점 1점 단위 정수 (0~10, NULL=시음 평균 자동 사용).
    personal_rating: int | None = Field(default=None, ge=0, le=10)
    note: str | None = None


class ProductCreate(ProductBase):
    variety_names: list[str] = Field(default_factory=list, max_length=20)
    tag_names: list[str] = Field(default_factory=list, max_length=20)
    skus: list[SkuCreate] = Field(default_factory=list, max_length=20)
    producer_name: str | None = Field(default=None, max_length=200)


class ProductUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    name: str | None = Field(default=None, min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    search_aliases: SearchAliases = Field(default_factory=list)
    category_id: uuid.UUID | None = None
    producer_id: uuid.UUID | None = None
    country: str | None = Field(default=None, max_length=80)
    region: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100)
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0, le=Decimal("999.9"))
    personal_rating: int | None = Field(default=None, ge=0, le=10)
    note: str | None = None
    variety_names: list[str] | None = Field(default=None, max_length=20)
    tag_names: list[str] | None = Field(default=None, max_length=20)
    producer_name: str | None = Field(default=None, max_length=200)


class ProductCoverUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    attachment_id: uuid.UUID | None = None


class ProductBulkUpdate(BaseModel):
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    add_tag_names: list[str] = Field(default_factory=list, max_length=10)


class ProductMetricsOut(BaseModel):
    """파생 지표 (v2.0: NULL 제외, 실구매가 기준 100ml 단가)."""

    purchased_count: int = 0
    consumed_count: int = 0
    in_stock_count: int = 0
    unopened_count: int = 0
    opened_count: int = 0
    gifted_count: int = 0
    sold_count: int = 0
    avg_list_price: Decimal | None = None
    avg_paid_price: Decimal | None = None
    price_per_100ml: Decimal | None = Field(default=None, description="실구매가 기준 100ml당 가격")
    price_per_100ml_paid: Decimal | None = None
    price_per_100ml_list: Decimal | None = Field(default=None, description="정가 기준 보조 100ml가")
    list_total: Decimal | None = None
    paid_total: Decimal | None = None
    discount_rate: Decimal | None = None
    total_volume_ml: int = 0
    inventory_value_at_cost: Decimal | None = None
    value_for_money: Decimal | None = None


class SkuSummaryOut(BaseModel):
    sku_id: uuid.UUID
    volume_ml: int
    metrics: ProductMetricsOut


class FilteredPricesOut(BaseModel):
    purchased_count: int = 0
    total_volume_ml: int = 0
    list_total: Decimal | None = None
    paid_total: Decimal | None = None
    avg_list_price: Decimal | None = None
    avg_paid_price: Decimal | None = None
    price_per_100ml: Decimal | None = None
    price_per_100ml_paid: Decimal | None = None
    price_per_100ml_list: Decimal | None = None
    discount_rate: Decimal | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    name_en: str | None
    search_aliases: list[str] = Field(default_factory=list)
    category_id: uuid.UUID | None
    category_path: list[str] = Field(default_factory=list)
    producer_id: uuid.UUID | None
    producer_name: str | None = None
    cover_attachment_id: uuid.UUID | None = None
    country: str | None
    region: str | None
    abv: Decimal | None
    vintage: int | None
    age_years: Decimal | None
    personal_rating: int | None
    effective_rating: Decimal | None = None
    avg_tasting_rating: Decimal | None = None
    tasting_count: int = 0
    note: str | None
    varieties: list[str] = Field(default_factory=list)
    tags: list[TagBrief] = Field(default_factory=list)
    skus: list[SkuOut] = Field(default_factory=list)
    sku_summaries: list[SkuSummaryOut] = Field(default_factory=list)
    filtered_prices: FilteredPricesOut | None = None
    filtered_stock_count: int | None = None
    metrics: ProductMetricsOut = Field(default_factory=ProductMetricsOut)
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ProductPage(BaseModel):
    items: list[ProductOut]
    next_cursor: str | None = None


class PurchaseBasisOut(BaseModel):
    sku_id: uuid.UUID
    volume_ml: int
    sample_count: int
    free_count: int
    missing_count: int
    median_price: Decimal | None
    min_price: Decimal | None
    recent_price: Decimal | None
    recent_date: datetime.date | None
    recent_vendor: str | None
    min_date: datetime.date | None
    min_vendor: str | None


class RecommendationVote(BaseModel):
    feedback: Literal["helpful", "irrelevant"] | None


class RecommendationFeedbackOut(RecommendationVote):
    helpful: int
    irrelevant: int


class SimilarProductOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    score: float
    shared_flavors: list[str] = Field(default_factory=list)
    axis_differences: dict[str, float] = Field(default_factory=dict)
    rating_count: int = 0
    feedback: Literal["helpful", "irrelevant"] | None = None
    in_stock_count: int = 0
    effective_rating: Decimal | None = None


def _validate_optional_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > 2000:
        raise ValueError("URL은 2000자를 넘을 수 없습니다")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL은 http:// 또는 https:// 형식이어야 합니다")
    return cleaned


class VendorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: VendorKind = VendorKind.OTHER
    url: str | None = Field(default=None, max_length=2000)
    note: str | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)


class VendorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: VendorKind | None = None
    url: str | None = Field(default=None, max_length=2000)
    note: str | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _validate_optional_http_url(value)


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: VendorKind
    url: str | None
    note: str | None
    purchase_count: int = 0


class VendorMerge(BaseModel):
    target_id: uuid.UUID


class PurchaseCreate(BaseModel):
    sku_id: uuid.UUID
    vendor_id: uuid.UUID | None = None
    purchased_on: datetime.date | None = None
    quantity: int = Field(default=1, gt=0, le=1000)
    unit_list_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    unit_paid_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    currency: str = Field(default="KRW", min_length=3, max_length=3)
    fx_rate: Decimal | None = Field(default=None, gt=0, lt=_MAX_FX_RATE)
    foreign_unit_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    discount_note: str | None = None
    create_bottles: bool = True

    @model_validator(mode="after")
    def _foreign_price_needs_rate(self) -> PurchaseCreate:
        self.unit_paid_price = reconcile_foreign_price(
            currency=self.currency,
            fx_rate=self.fx_rate,
            foreign_unit_price=self.foreign_unit_price,
            unit_paid_price=self.unit_paid_price,
        )
        return self


class PurchaseUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    vendor_id: uuid.UUID | None = None
    quantity: int | None = Field(default=None, gt=0, le=1000)
    purchased_on: datetime.date | None = None
    unit_list_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    unit_paid_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    fx_rate: Decimal | None = Field(default=None, gt=0, lt=_MAX_FX_RATE)
    foreign_unit_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    discount_note: str | None = None


class PurchaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime.datetime
    updated_at: datetime.datetime
    sku_id: uuid.UUID
    volume_ml: int | None = None
    vendor_id: uuid.UUID | None
    vendor_name: str | None = None
    purchased_on: datetime.date | None
    quantity: int
    unit_list_price: Decimal | None
    unit_paid_price: Decimal | None
    list_total: Decimal | None = None
    paid_total: Decimal | None = None
    currency: str
    fx_rate: Decimal | None
    foreign_unit_price: Decimal | None
    discount_note: str | None
    import_note: str | None = None
    bottle_count: int = 0


class PurchaseSplitPart(BaseModel):
    quantity: int = Field(gt=0)
    vendor_id: uuid.UUID | None = None
    purchased_on: datetime.date | None = None
    unit_list_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)
    unit_paid_price: Decimal | None = Field(default=None, ge=0, lt=_MAX_AMOUNT)


class PurchaseSplit(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    parts: list[PurchaseSplitPart] = Field(min_length=2, max_length=20)


class BottleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    updated_at: datetime.datetime
    purchase_id: uuid.UUID
    sku_id: uuid.UUID
    volume_ml: int
    label_no: int
    status: BottleStatus
    opened_on: datetime.date | None
    finished_on: datetime.date | None
    remaining_ml: int | None
    storage_location_id: uuid.UUID | None = None
    storage_location_name: str | None = None
    note: str | None
