"""통계·인사이트·향미 프로필 API 스키마 (v2.0)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class RankingEntryOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    value: Decimal


class RankingsOut(BaseModel):
    by_bottle_price: list[RankingEntryOut]
    by_total_spend: list[RankingEntryOut]
    by_price_per_100ml: list[RankingEntryOut]
    by_personal_rating: list[RankingEntryOut]
    by_value_for_money: list[RankingEntryOut] = Field(default_factory=list)


class CategoryStatOut(BaseModel):
    category_id: uuid.UUID | None
    name: str
    product_count: int
    in_stock_count: int
    unopened_count: int
    opened_count: int
    consumed_count: int
    gifted_count: int
    sold_count: int
    parent_category_id: uuid.UUID | None
    inventory_value_at_cost: Decimal | None
    bottle_count: int
    total_spend: Decimal | None
    avg_abv: Decimal | None
    avg_rating: Decimal | None
    avg_price_per_100ml: Decimal | None
    discount_rate: Decimal | None


class StatsSummaryOut(BaseModel):
    purchased_count: int
    consumed_count: int
    in_stock_count: int
    unopened_count: int
    opened_count: int
    total_volume_ml: int
    list_total: Decimal | None
    paid_total: Decimal | None
    avg_list_price: Decimal | None
    avg_paid_price: Decimal | None
    avg_price_per_100ml: Decimal | None
    discount_rate: Decimal | None
    avg_personal_rating: Decimal | None
    vendor_count: int
    inventory_value_at_cost: Decimal | None = None


GroupDimensionIn = Literal["category", "vendor", "country", "vintage_decade"]
PivotMetricIn = Literal[
    "bottle_count",
    "list_total",
    "paid_total",
    "avg_price_per_100ml",
    "avg_rating",
    "discount_rate",
    "value_for_money",
]


class PivotRequest(BaseModel):
    row_dimension: GroupDimensionIn
    column_dimension: GroupDimensionIn | None = None
    metric: PivotMetricIn
    category_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    purchased_on_min: date | None = None
    purchased_on_max: date | None = None


class PivotCellOut(BaseModel):
    row_key: str | None
    row_label: str
    column_key: str | None
    column_label: str
    value: Decimal | None
    bottle_count: int


class TimeSeriesPointOut(BaseModel):
    month: str = Field(description="YYYY-MM")
    bottle_count: int
    paid_total: Decimal | None
    tasting_count: int = 0
    poured_ml: int = 0


class FlavorStatOut(BaseModel):
    tag: str
    count: int
    avg_rating: Decimal | None = None


class SensoryAverageOut(BaseModel):
    axis: str
    label: str
    average: Decimal | None = None
    sample_count: int = 0


class FlavorProfileOut(BaseModel):
    top_flavors: list[FlavorStatOut]
    sensory_averages: list[SensoryAverageOut]
    total_tastings: int


class PeriodInsightsOut(BaseModel):
    date_from: date | None
    date_to: date | None
    purchases_count: int
    bottles_bought: int
    spend_total: Decimal | None
    tastings_count: int
    poured_ml_total: int
    avg_tasting_rating: Decimal | None
    monthly_series: list[TimeSeriesPointOut]
    unrated_in_stock_count: int = Field(description="전체 보유 제품 중 대표 평점 미기록 제품 수")
    missing_price_purchases_count: int = Field(description="전체 구매 중 실구매가 미기록 건수")


class RebuyCandidateOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    effective_rating: Decimal
    avg_paid_price: Decimal | None = None
    price_per_100ml: Decimal | None = None
    value_for_money: Decimal | None = None
    consumed_count: int = 0
