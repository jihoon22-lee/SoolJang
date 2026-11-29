"""위시리스트(사고 싶은 술) CRUD 및 원클릭 구매 전환 라우터."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import NotFoundError
from sooljang.application.products import ensure_category_exists, normalized_name_of
from sooljang.clock import local_today, utc_now
from sooljang.domain.search import matches_query
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    WishlistItem,
)

router = APIRouter(prefix="/wishlist", tags=["wishlist"])


class WishlistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    category_name: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100)
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0)
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    target_price: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="KRW", min_length=3, max_length=3)
    reference_urls: list[str] = Field(default_factory=list, max_length=10)
    note: str | None = None


class WishlistUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    name_en: str | None = Field(default=None, max_length=300)
    category_name: str | None = Field(default=None, max_length=120)
    abv: Decimal | None = Field(default=None, ge=0, le=100)
    vintage: int | None = Field(default=None, ge=1800, le=2200)
    age_years: Decimal | None = Field(default=None, ge=0)
    volume_ml: int | None = Field(default=None, gt=0, le=100_000)
    target_price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    reference_urls: list[str] | None = Field(default=None, max_length=10)
    note: str | None = None
    archived: bool | None = None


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
    volume_ml: int = Field(default=700, gt=0, le=100_000)
    quantity: int = Field(default=1, gt=0, le=100)
    vendor_id: uuid.UUID | None = None
    purchased_on: datetime.date | None = None
    unit_list_price: Decimal | None = Field(default=None, ge=0)
    unit_paid_price: Decimal | None = Field(default=None, ge=0)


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
        if k == "name" and v:
            item.name = v.strip()
        elif k == "currency" and v:
            item.currency = v.upper()
        else:
            setattr(item, k, v)
    await session.commit()
    await session.refresh(item)
    return WishlistOut.model_validate(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT, summary="위시리스트 삭제")
async def delete_wishlist_item(item_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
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
    item = await session.scalar(
        select(WishlistItem).where(
            WishlistItem.id == item_id,
            WishlistItem.user_id == user_id,
            WishlistItem.deleted_at.is_(None),
        )
    )
    if item is None:
        raise NotFoundError("위시리스트 항목을 찾을 수 없습니다")
    if payload.category_id is not None:
        await ensure_category_exists(session, user_id=user_id, category_id=payload.category_id)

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
    sku = await session.scalar(
        select(Sku).where(
            Sku.product_id == product.id, Sku.volume_ml == vol, Sku.deleted_at.is_(None)
        )
    )
    if sku is None:
        sku = Sku(user_id=user_id, product_id=product.id, volume_ml=vol)
        session.add(sku)
        await session.flush()

    purchase = Purchase(
        user_id=user_id,
        sku_id=sku.id,
        vendor_id=payload.vendor_id,
        purchased_on=payload.purchased_on or local_today(),
        quantity=payload.quantity,
        unit_list_price=payload.unit_list_price,
        unit_paid_price=(
            payload.unit_paid_price if payload.unit_paid_price is not None else item.target_price
        ),
        currency=item.currency,
    )
    session.add(purchase)
    await session.flush()
    for label_no in range(1, payload.quantity + 1):
        session.add(
            Bottle(
                user_id=user_id,
                purchase_id=purchase.id,
                label_no=label_no,
                status=BottleStatus.UNOPENED,
            )
        )
    item.converted_product_id = product.id
    item.converted_purchase_id = purchase.id
    item.archived_at = utc_now()
    await session.commit()
    return WishlistConvertResult(product_id=product.id, sku_id=sku.id, purchase_id=purchase.id)
