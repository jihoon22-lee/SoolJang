"""통계·인사이트·향미 프로필 API 스키마 (v2.0)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from sooljang.domain.metrics import quantize_money, quantize_rating, quantize_ratio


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


def _decimal(value: Any) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(repr(value))


StoryPoints = Annotated[Decimal, BeforeValidator(lambda v: quantize_rating(_decimal(v)))]
StoryMoney = Annotated[Decimal, BeforeValidator(lambda v: quantize_money(_decimal(v)))]
StoryShare = Annotated[Decimal, BeforeValidator(lambda v: quantize_ratio(_decimal(v)))]


class StoryPart(BaseModel):
    """`domain/story` 의 값을 그대로 옮긴다."""

    model_config = ConfigDict(from_attributes=True)


class StoryDrinkOut(StoryPart):
    id: uuid.UUID
    name: str
    path: list[str]
    cover_id: uuid.UUID | None
    rating: StoryPoints | None


class StoryPickOut(StoryPart):
    drink: StoryDrinkOut
    reason: str = Field(description="고른 까닭 또는 내가 적은 문장")
    bottle_id: uuid.UUID | None


class StoryPicksOut(StoryPart):
    total: int = Field(description="다 보내지 못해도 전체 수")
    items: list[StoryPickOut]


class StoryTypeOut(StoryPart):
    name: str
    path: list[str]
    category_id: uuid.UUID | None
    count: int
    mean: StoryPoints
    scores: list[int] = Field(description="0점부터 10점까지 준 술의 수")
    stance: Literal["high", "low", "even"]
    words: list[str]
    favorites: list[StoryDrinkOut]


class StoryWordOut(StoryPart):
    word: str
    count: int
    gap: StoryPoints = Field(description="같은 종류의 다른 술과의 평균 차이")
    picks: list[StoryPickOut]


class StoryPriceStepOut(StoryPart):
    low: StoryMoney | None = Field(description="100ml 값이 이보다 비싸다. 끝이 열려 있으면 null")
    high: StoryMoney | None = Field(description="100ml 값이 이 값까지다. 끝이 열려 있으면 null")
    count: int
    mean: StoryPoints


class StoryPriceOut(StoryPart):
    name: str
    path: list[str]
    category_id: uuid.UUID | None
    verdict: Literal["rises", "flat", "by_type"]
    sentence: str
    steps: list[StoryPriceStepOut]


class StoryNowOut(StoryPart):
    key: Literal["soon", "open", "unrated", "stocked", "beer"]
    title: str
    note: str | None
    picks: StoryPicksOut


class StorySpendingOut(StoryPart):
    name: str
    path: list[str]
    category_id: uuid.UUID | None
    paid: StoryMoney
    left: StoryMoney = Field(description="그중 아직 가진 병의 산 값")
    left_share: StoryShare


class StoryOut(StoryPart):
    rated_count: int
    liked_count: int = Field(description="8점 이상을 준 술의 수")
    mean: StoryPoints | None
    taste: list[str] = Field(description="이어서 읽는 문장. 말할 근거가 모자라면 비어 있다")
    types: list[StoryTypeOut]
    words: list[StoryWordOut]
    prices: list[StoryPriceOut]
    compared_count: int = Field(description="비슷한 값의 술과 견줄 수 있었던 술의 수")
    worth: StoryPicksOut
    unworth: StoryPicksOut
    rebuy: StoryPicksOut
    same_money: list[str]
    now: list[StoryNowOut]
    spending: list[StorySpendingOut]
    spending_note: str | None
