"""병 상태 전이·보관 위치·시음 세션 API 스키마 (v2.0)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from sooljang.domain.flavor_taxonomy import SENSORY_AXES
from sooljang.infrastructure.database.models import BottleStatus

_VALID_SENSORY_KEYS = frozenset(k for k, _ in SENSORY_AXES)


def _validate_sensory_profile(value: dict[str, int] | None) -> dict[str, int] | None:
    if value is None:
        return None
    cleaned: dict[str, int] = {}
    for key, score in value.items():
        if key not in _VALID_SENSORY_KEYS:
            raise ValueError(f"지원하지 않는 감각 축입니다: {key}")
        if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
            raise ValueError(f"감각 점수는 1~5 정수여야 합니다: {key}={score}")
        cleaned[key] = score
    return cleaned


class ShelfLifeAdviceOut(BaseModel):
    level: str
    label: str
    reference_days: int | None = None


class BottleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    updated_at: datetime.datetime
    purchase_id: uuid.UUID
    sku_id: uuid.UUID
    volume_ml: int
    label_no: int
    status: BottleStatus
    opened_on: datetime.date | None = None
    finished_on: datetime.date | None = None
    remaining_ml: int | None = None
    storage_location_id: uuid.UUID | None = None
    storage_location_name: str | None = None
    note: str | None = None


class DrinkableBottleOut(BottleOut):
    """홈 열린 병·빠른 시음용 풍부한 병 요약."""

    product_id: uuid.UUID
    product_name: str
    category_path: list[str] = Field(default_factory=list)
    cover_attachment_id: uuid.UUID | None = None
    vintage: int | None = None
    age_years: Decimal | None = None
    abv: Decimal | None = None
    purchased_on: datetime.date | None = None
    vendor_name: str | None = None
    days_open: int | None = None
    shelf_life_advice: ShelfLifeAdviceOut | None = None


class OpenBottleRequest(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    opened_on: datetime.date | None = None
    remaining_ml: int | None = Field(default=None, ge=0)


class FinishBottleRequest(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    finished_on: datetime.date | None = None


class HandOverRequest(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    on: datetime.date | None = None
    note: str | None = None


class SetRemainingRequest(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    remaining_ml: int = Field(ge=0, le=100_000)
    on: datetime.date | None = None


class SetOpenedOnRequest(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    # 빠뜨린 값을 모르는 날로 여기면 적어 둔 날짜가 사라지므로 기본값을 두지 않는다.
    opened_on: datetime.date | None = Field(description="연 날. 모르면 null을 보낸다")


class BottleLocationUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    storage_location_id: uuid.UUID | None = None


class TastingCreate(BaseModel):
    """시음 기록 (보유 병 OR 바/외식 비보유 제품 모두 지원)."""

    tasted_on: datetime.date
    product_id: uuid.UUID | None = None
    bottle_id: uuid.UUID | None = None
    sku_id: uuid.UUID | None = None
    poured_ml: int | None = Field(default=None, gt=0, le=100_000)
    bottle_remaining_ml: int | None = Field(
        default=None,
        ge=0,
        le=100_000,
        description="마신 뒤 병에 남은 양. 0이면 소진하고, 그 밖에는 잔량을 모르던 병에만 적는다",
    )
    rating: int | None = Field(default=None, ge=0, le=10)
    nose: str | None = None
    palate: str | None = None
    finish: str | None = None
    note: str | None = None
    flavor_tags: list[str] = Field(default_factory=list, max_length=20)
    sensory_profile: dict[str, int] | None = None
    place: str | None = Field(default=None, max_length=200)
    companions: str | None = None

    @field_validator("sensory_profile")
    @classmethod
    def _check_sensory(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _validate_sensory_profile(value)


class TastingUpdate(BaseModel):
    if_unmodified_since: AwareDatetime | None = None
    tasted_on: datetime.date | None = None
    poured_ml: int | None = Field(default=None, gt=0, le=100_000)
    rating: int | None = Field(default=None, ge=0, le=10)
    nose: str | None = None
    palate: str | None = None
    finish: str | None = None
    note: str | None = None
    flavor_tags: list[str] | None = Field(default=None, max_length=20)
    sensory_profile: dict[str, int] | None = None
    place: str | None = Field(default=None, max_length=200)
    companions: str | None = None

    @field_validator("sensory_profile")
    @classmethod
    def _check_sensory(cls, value: dict[str, int] | None) -> dict[str, int] | None:
        return _validate_sensory_profile(value)


class TastingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str = ""
    category_path: list[str] = Field(default_factory=list)
    cover_attachment_id: uuid.UUID | None = None
    bottle_id: uuid.UUID | None = None
    bottle_label_no: int | None = None
    sku_id: uuid.UUID | None = None
    volume_ml: int | None = None
    tasted_on: datetime.date
    poured_ml: int | None = None
    rating: int | None = None
    nose: str | None = None
    palate: str | None = None
    finish: str | None = None
    note: str | None = None
    flavor_tags: list[str] = Field(default_factory=list)
    sensory_profile: dict[str, Any] | None = None
    photo_attachment_id: uuid.UUID | None = None
    place: str | None = None
    companions: str | None = None
    deleted_at: datetime.datetime | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class TastingPageOut(BaseModel):
    items: list[TastingOut]
    next_cursor: str | None = None


class TastingCalendarDay(BaseModel):
    date: datetime.date
    count: int
    total_poured_ml: int
    avg_rating: Decimal | None = None


class TastingSummaryOut(BaseModel):
    session_count: int
    rated_count: int
    average_rating: Decimal | None = None
    first_rating: int | None = None
    latest_rating: int | None = None
    rating_change: int | None = None
    total_poured_ml: int
    first_tasted_on: datetime.date | None = None
    latest_tasted_on: datetime.date | None = None


class TaxonomyOut(BaseModel):
    flavors: dict[str, list[str]]
    tag_patterns: dict[str, str] = Field(
        description="태그마다 글에서 찾을 말의 정규식. 첫 묶음이 잡히면 그 태그에 맞는 말이다"
    )
    sensory_axes: list[dict[str, str]]
