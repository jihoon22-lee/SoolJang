"""위시리스트(사고 싶은 술) CRUD 및 원클릭 구매 전환 라우터."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.application.history import add_record
from sooljang.application.products import ensure_category_exists, normalized_name_of
from sooljang.application.skus import create_sku
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import local_today, utc_now
from sooljang.domain.purchase_fx import (
    MAX_AMOUNT,
    MAX_FX_RATE,
    ForeignPriceError,
    reconcile_foreign_price,
)
from sooljang.domain.search import matches_query
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Vendor,
    WishlistItem,
)

router = APIRouter(prefix="/wishlist", tags=["wishlist"])


def _validate_http_url(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) > 2000:
        raise ValueError("URL은 2000자를 넘을 수 없습니다")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL은 http:// 또는 https:// 형식이어야 합니다")
    return cleaned


class WishlistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    category_name: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100)
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0, le=Decimal("999.9"))
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    target_price: Decimal | None = Field(default=None, ge=0, lt=MAX_AMOUNT)
    currency: str = Field(default="KRW", min_length=3, max_length=3)
    reference_urls: list[str] = Field(default_factory=list, max_length=10)
    note: str | None = None

    @field_validator("reference_urls")
    @classmethod
    def _check_urls(cls, values: list[str]) -> list[str]:
        return [_validate_http_url(u) for u in values if u and u.strip()]


class WishlistUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    category_name: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100)
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0, le=Decimal("999.9"))
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    target_price: Decimal | None = Field(default=None, ge=0, lt=MAX_AMOUNT)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    reference_urls: list[str] | None = Field(default=None, max_length=10)
    note: str | None = None
    archived: bool | None = None

    @field_validator("reference_urls")
    @classmethod
    def _check_urls(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return [_validate_http_url(u) for u in values if u and u.strip()]


class WishlistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    name_en: str | None = None
    category_name: str | None = None
    abv: Decimal | None = None
    vintage: int | None = None
    age_years: Decimal | None = None
    volume_ml: int | None = None
    target_price: Decimal | None = None
    currency: str = "KRW"
    reference_urls: list[str] = Field(default_factory=list)
    note: str | None = None
    archived_at: datetime.datetime | None = None
    converted_product_id: uuid.UUID | None = None
    converted_purchase_id: uuid.UUID | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class WishlistConvertRequest(BaseModel):
    category_id: uuid.UUID | None = None
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    quantity: int = Field(default=1, gt=0, le=100)
    vendor_id: uuid.UUID | None = None
    purchased_on: datetime.date | None = None
    unit_list_price: Decimal | None = Field(default=None, ge=0, lt=MAX_AMOUNT)
    unit_paid_price: Decimal | None = Field(default=None, ge=0, lt=MAX_AMOUNT)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    fx_rate: Decimal | None = Field(default=None, gt=0, lt=MAX_FX_RATE)
    foreign_unit_price: Decimal | None = Field(default=None, ge=0, lt=MAX_AMOUNT)


class WishlistConvertResult(BaseModel):
    product_id: uuid.UUID
    sku_id: uuid.UUID
    purchase_id: uuid.UUID


@router.get("", response_model=list[WishlistOut], summary="위시리스트 목록")
async def list_wishlist(
    session: SessionDep,
    user_id: UserDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
) -> list[WishlistOut]:
    stmt = select(WishlistItem).where(
        WishlistItem.user_id == user_id, WishlistItem.deleted_at.is_(None)
    )
    if not include_archived:
        stmt = stmt.where(WishlistItem.archived_at.is_(None))
    rows = list(await session.scalars(stmt.order_by(WishlistItem.updated_at.desc())))
    if q and q.strip():
        rows = [
            r
            for r in rows
            if any(matches_query(text, q) for text in (r.name, r.name_en, r.note) if text)
        ]
    return [WishlistOut.model_validate(r) for r in rows]


@router.post(
    "", response_model=WishlistOut, status_code=status.HTTP_201_CREATED, summary="위시리스트 추가"
)
async def create_wishlist_item(
    payload: WishlistCreate, session: SessionDep, user_id: UserDep
) -> WishlistOut:
    normalized_name_of(payload.name)
    item = WishlistItem(
        user_id=user_id,
        name=payload.name.strip(),
        name_en=payload.name_en.strip() if payload.name_en else None,
        category_name=payload.category_name,
        abv=payload.abv,
        vintage=payload.vintage,
        age_years=payload.age_years,
        volume_ml=payload.volume_ml,
        target_price=payload.target_price,
        currency=payload.currency.upper(),
        reference_urls=[u.strip() for u in payload.reference_urls if u.strip()],
        note=payload.note,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return WishlistOut.model_validate(item)


@router.patch("/{item_id}", response_model=WishlistOut, summary="위시리스트 수정")
async def update_wishlist_item(
    item_id: uuid.UUID, payload: WishlistUpdate, session: SessionDep, user_id: UserDep
) -> WishlistOut:
    await lock_user_writes(session, user_id)
    item = await session.scalar(
        select(WishlistItem).where(
            WishlistItem.id == item_id,
            WishlistItem.user_id == user_id,
            WishlistItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise NotFoundError("위시리스트 항목을 찾을 수 없습니다")
    data = payload.model_dump(exclude_unset=True)
    archived = data.pop("archived", None)
    if archived is True:
        item.archived_at = utc_now()
    elif archived is False:
        item.archived_at = None
    for k, v in data.items():
        if k == "name":
            normalized_name_of(v or "")
            item.name = v.strip()
        elif k == "currency":
            if not v:
                raise ValidationFailedError("통화를 비울 수 없습니다")
            item.currency = v.upper()
        elif k == "reference_urls" and v is None:
            item.reference_urls = []
        else:
            setattr(item, k, v)
    await session.commit()
    await session.refresh(item)
    return WishlistOut.model_validate(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, summary="위시리스트 삭제")
async def delete_wishlist_item(item_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    item = await session.scalar(
        select(WishlistItem).where(
            WishlistItem.id == item_id,
            WishlistItem.user_id == user_id,
            WishlistItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise NotFoundError("위시리스트 항목을 찾을 수 없습니다")
    item.deleted_at = utc_now()
    await session.commit()


@router.post(
    "/{item_id}/convert", response_model=WishlistConvertResult, summary="위시리스트 → 구매 전환"
)
async def convert_wishlist_to_purchase(
    item_id: uuid.UUID,
    payload: WishlistConvertRequest,
    session: SessionDep,
    user_id: UserDep,
) -> WishlistConvertResult:
    await lock_user_writes(session, user_id)
    item = await session.scalar(
        select(WishlistItem)
        .where(
            WishlistItem.id == item_id,
            WishlistItem.user_id == user_id,
            WishlistItem.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if item is None:
        raise NotFoundError("위시리스트 항목을 찾을 수 없습니다")
    if item.converted_purchase_id is not None:
        raise ConflictError("이미 구매로 전환된 위시리스트 항목입니다")
    if payload.category_id is not None:
        await ensure_category_exists(session, user_id=user_id, category_id=payload.category_id)
    if payload.vendor_id is not None:
        vendor_id = await session.scalar(
            select(Vendor.id).where(
                Vendor.id == payload.vendor_id,
                Vendor.user_id == user_id,
                Vendor.deleted_at.is_(None),
            )
        )
        if vendor_id is None:
            raise NotFoundError(f"구매처를 찾을 수 없습니다: {payload.vendor_id}")

    raw_currency = (payload.currency or item.currency or "KRW").strip().upper()
    if raw_currency == "KRW":
        if payload.fx_rate is not None or payload.foreign_unit_price is not None:
            raise ValidationFailedError("원화 구매에는 외화 단가와 환율을 넣을 수 없습니다")
    elif payload.fx_rate is None or payload.foreign_unit_price is None:
        raise ValidationFailedError(
            f"외화({raw_currency}) 단가와 환율을 모두 입력하거나 구매 통화를 KRW로 지정하세요"
        )
    try:
        resolved_paid = reconcile_foreign_price(
            currency=raw_currency,
            fx_rate=payload.fx_rate,
            foreign_unit_price=payload.foreign_unit_price,
            # 위시 목표가는 지출 사실이 아니다. 미기록과 무료(0원)를 구분한다.
            unit_paid_price=payload.unit_paid_price,
        )
    except ForeignPriceError as error:
        raise ValidationFailedError(str(error)) from error

    norm = normalized_name_of(item.name)
    product = await session.scalar(
        select(Product).where(
            Product.user_id == user_id,
            Product.normalized_name == norm,
            Product.vintage == item.vintage,
            Product.abv == item.abv,
            Product.deleted_at.is_(None),
        )
    )
    if product is None:
        product = Product(
            user_id=user_id,
            name=item.name,
            name_en=item.name_en,
            normalized_name=norm,
            category_id=payload.category_id,
            abv=item.abv,
            vintage=item.vintage,
            age_years=item.age_years,
            note=item.note,
        )
        session.add(product)
        await session.flush()

    vol = payload.volume_ml or item.volume_ml or 700
    sku = await create_sku(
        session,
        user_id=user_id,
        product_id=product.id,
        volume_ml=vol,
        restore_empty=True,
        reuse_active=True,
    )

    purchase = Purchase(
        user_id=user_id,
        sku_id=sku.id,
        vendor_id=payload.vendor_id,
        purchased_on=payload.purchased_on or local_today(),
        quantity=payload.quantity,
        unit_list_price=payload.unit_list_price,
        unit_paid_price=resolved_paid,
        currency=raw_currency,
        fx_rate=payload.fx_rate,
        foreign_unit_price=payload.foreign_unit_price,
    )
    add_record(session, purchase, source="wishlist")
    await session.flush()
    for label_no in range(1, payload.quantity + 1):
        add_record(
            session,
            Bottle(
                user_id=user_id,
                purchase_id=purchase.id,
                label_no=label_no,
                status=BottleStatus.UNOPENED,
            ),
            source="wishlist",
        )
    item.converted_product_id = product.id
    item.converted_purchase_id = purchase.id
    item.archived_at = utc_now()
    await session.commit()
    return WishlistConvertResult(product_id=product.id, sku_id=sku.id, purchase_id=purchase.id)
