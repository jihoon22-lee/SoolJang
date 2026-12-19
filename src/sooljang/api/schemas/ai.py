"""AI 설정·4종 어시스턴트 API 스키마 (v2.0)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from sooljang.infrastructure.database.models.ai_settings import ProviderKind


class ProviderStatusOut(BaseModel):
    provider: ProviderKind
    kind: Literal["ai", "search"]
    label: str
    source: Literal["db", "env", "none"]
    configured: bool
    api_key_hint: str | None = None
    extra_secret_hint: str | None = None
    model: str | None = None
    recommended_models: list[str] = Field(default_factory=list)
    is_default: bool = False
    is_enabled: bool = True
    decryption_error: bool = False


class AiSettingsOverviewOut(BaseModel):
    active_ai_provider: ProviderKind | None = None
    active_ai_model: str | None = None
    providers: list[ProviderStatusOut]


class ProviderSettingUpsert(BaseModel):
    api_key: str | None = Field(default=None, max_length=512)
    extra_secret: str | None = Field(default=None, max_length=512)
    model: str | None = Field(default=None, max_length=120)
    is_default: bool | None = None
    is_enabled: bool | None = None
    clear_stored_key: bool = False


class ProviderTestRequest(BaseModel):
    model: str | None = Field(default=None, max_length=120)


class ProviderTestOut(BaseModel):
    provider: ProviderKind
    ok: bool
    detail: str
    model: str | None = None


class ProviderModelsOut(BaseModel):
    provider: ProviderKind
    models: list[str] = Field(default_factory=list)
    fetched_live: bool = False
    detail: str | None = None


class DuplicateProductCandidateOut(BaseModel):
    product_id: uuid.UUID
    name: str
    vintage: int | None = None
    abv: Decimal | None = None
    in_stock_count: int = 0


class IntakeExtractOut(BaseModel):
    provider: ProviderKind
    model: str
    name: str | None = None
    name_en: str | None = None
    producer_name: str | None = None
    category_hint: str | None = None
    country: str | None = None
    region: str | None = None
    abv: Decimal | None = None
    vintage: int | None = None
    age_years: int | None = None
    volume_ml: int | None = None
    vendor_name: str | None = None
    purchased_on: date | None = None
    unit_list_price: Decimal | None = None
    unit_paid_price: Decimal | None = None
    currency: str = "KRW"
    quantity: int = 1
    note: str | None = None
    confidence: Decimal | None = None
    duplicate_candidates: list[DuplicateProductCandidateOut] = Field(default_factory=list)


class SommelierRequest(BaseModel):
    mood: str = Field(default="", max_length=300, description="오늘 기분·원하는 스타일")
    pairing: str | None = Field(default=None, max_length=200, description="안주·식사 페어링")
    open_only: bool = False
    category_hint: str | None = Field(default=None, max_length=80)
    provider: ProviderKind | None = None


class SommelierPickOut(BaseModel):
    product_id: uuid.UUID
    bottle_id: uuid.UUID | None = None
    product_name: str
    category_label: str | None = None
    status: str | None = None
    remaining_ml: int | None = None
    reason: str
    serving_tip: str | None = None
    pairing_note: str | None = None


class SommelierResponseOut(BaseModel):
    provider: ProviderKind
    model: str
    greeting: str
    picks: list[SommelierPickOut]


class ProductLookupRequest(BaseModel):
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    query: str = Field(min_length=1, max_length=200)
    use_web_search: bool = True
    provider: ProviderKind | None = None


class LookupSourceOut(BaseModel):
    matched_price: bool = False
    title: str
    url: str
    domain: str


class ProductLookupOut(BaseModel):
    price_evidence: Literal["unavailable", "estimated", "matched"] = "unavailable"
    searched_at: datetime | None = None
    search_status: Literal["disabled", "unconfigured", "empty", "error", "partial", "ok"] = (
        "disabled"
    )
    provider: ProviderKind
    model: str
    query: str
    used_web_search: bool
    summary: str
    name_ko: str | None = None
    name_en: str | None = None
    producer: str | None = None
    category_hint: str | None = None
    country: str | None = None
    region: str | None = None
    abv: Decimal | None = None
    volume_ml: int | None = None
    market_price_min_krw: Decimal | None = None
    market_price_max_krw: Decimal | None = None
    market_price_note: str | None = None
    tasting_notes: str | None = None
    flavor_tags: list[str] = Field(default_factory=list)
    sources: list[LookupSourceOut] = Field(default_factory=list)


class FlavorSuggestRequest(BaseModel):
    note: str = Field(min_length=2, max_length=2000)
    category_path: list[str] = Field(default_factory=list)
    provider: ProviderKind | None = None


class FlavorSuggestOut(BaseModel):
    provider: ProviderKind
    model: str
    flavor_tags: list[str]
    sensory_profile: dict[str, int]
    summary: str | None = None
