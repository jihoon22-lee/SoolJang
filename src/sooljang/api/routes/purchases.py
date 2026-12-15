"""구매처·구매 건 라우터 (v2.0: NULL 미기록 보존, 직접 병합, 외화 정합성)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.api.schemas.product import (
    BottleOut,
    PurchaseCreate,
    PurchaseOut,
    PurchaseSplit,
    PurchaseUpdate,
    VendorCreate,
    VendorMerge,
    VendorOut,
    VendorUpdate,
)
from sooljang.application.history import changes, entity_history, log_event
from sooljang.application.skus import load_live_sku_for_write
from sooljang.application.write_locks import lock_user_writes
from sooljang.domain.purchase_fx import ForeignPrice, ForeignPriceError, reconcile_update
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
    Vendor,
)

vendors_router = APIRouter(prefix="/vendors", tags=["vendors"])
purchases_router = APIRouter(prefix="/purchases", tags=["purchases"])


# --- 구매처 -----------------------------------------------------------------


@vendors_router.get("", response_model=list[VendorOut], summary="구매처 목록")
async def list_vendors(session: SessionDep, user_id: UserDep) -> list[VendorOut]:
    counts = {
        row[0]: row[1]
        for row in await session.execute(
            select(Purchase.vendor_id, func.count())
            .where(Purchase.user_id == user_id, Purchase.deleted_at.is_(None))
            .group_by(Purchase.vendor_id)
        )
    }
    vendors = await session.scalars(
        select(Vendor)
        .where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        .order_by(Vendor.name)
    )
    return [
        VendorOut(
            id=vendor.id,
            name=vendor.name,
            kind=vendor.kind,
            url=vendor.url,
            note=vendor.note,
            purchase_count=counts.get(vendor.id, 0),
        )
        for vendor in vendors
    ]


@vendors_router.post(
    "", response_model=VendorOut, status_code=status.HTTP_201_CREATED, summary="구매처 등록"
)
async def create_vendor(payload: VendorCreate, session: SessionDep, user_id: UserDep) -> VendorOut:
    name = payload.name.strip()
    existing = await session.scalar(
        select(Vendor).where(
            Vendor.user_id == user_id, Vendor.name == name, Vendor.deleted_at.is_(None)
        )
    )
    if existing is not None:
        raise ConflictError(f"같은 이름의 구매처가 이미 있습니다: {name}")
    vendor = Vendor(
        user_id=user_id,
        name=name,
        kind=payload.kind,
        url=payload.url,
        note=payload.note,
    )
    session.add(vendor)
    await session.commit()
    return VendorOut.model_validate(vendor)


@vendors_router.patch("/{vendor_id}", response_model=VendorOut, summary="구매처 수정")
async def update_vendor(
    vendor_id: uuid.UUID, payload: VendorUpdate, session: SessionDep, user_id: UserDep
) -> VendorOut:
    vendor = await _owned_vendor(session, user_id, vendor_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(vendor, key, value.strip() if key == "name" and value else value)
    await session.commit()
    return VendorOut.model_validate(vendor)


@vendors_router.delete(
    "/{vendor_id}", status_code=status.HTTP_204_NO_CONTENT, summary="구매처 삭제"
)
async def delete_vendor(vendor_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    vendor = await _owned_vendor(session, user_id, vendor_id)
    in_use = await session.scalar(
        select(func.count())
        .select_from(Purchase)
        .where(Purchase.vendor_id == vendor_id, Purchase.deleted_at.is_(None))
    )
    if in_use:
        raise ConflictError(f"구매 건 {in_use}개가 이 구매처를 참조합니다")
    vendor.deleted_at = datetime.datetime.now(datetime.UTC)
    await session.commit()


async def _owned_vendor(session: SessionDep, user_id: uuid.UUID, vendor_id: uuid.UUID) -> Vendor:
    vendor = await session.scalar(
        select(Vendor)
        .where(Vendor.id == vendor_id, Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
        .with_for_update()
    )
    if vendor is None:
        raise NotFoundError(f"구매처를 찾을 수 없습니다: {vendor_id}")
    return vendor


@vendors_router.post("/{vendor_id}/merge", status_code=status.HTTP_200_OK, summary="구매처 병합")
async def merge_vendor(
    vendor_id: uuid.UUID, payload: VendorMerge, session: SessionDep, user_id: UserDep
) -> dict[str, int]:
    """원본 구매처의 모든 구매 건을 대상 구매처로 옮기고 원본을 삭제한다."""
    if payload.target_id == vendor_id:
        raise ConflictError("자기 자신과 병합할 수 없습니다")
    await lock_user_writes(session, user_id)
    source = await _owned_vendor(session, user_id, vendor_id)
    target = await _owned_vendor(session, user_id, payload.target_id)
    purchases = list(
        await session.scalars(
            select(Purchase).where(
                Purchase.user_id == user_id,
                Purchase.vendor_id == source.id,
                Purchase.deleted_at.is_(None),
            )
        )
    )
    for purchase in purchases:
        purchase.vendor_id = target.id
    source.deleted_at = datetime.datetime.now(datetime.UTC)
    await session.commit()
    return {"moved_purchases": len(purchases)}


# --- 구매 건 ----------------------------------------------------------------


def _purchase_out(
    purchase: Purchase, *, volume_ml: int | None, vendor_name: str | None, bottle_count: int
) -> PurchaseOut:
    """NULL 가격은 None 그대로, 0원은 0.00 그대로 반환한다 (v2.0)."""
    qty = Decimal(purchase.quantity)
    list_total = purchase.unit_list_price * qty if purchase.unit_list_price is not None else None
    paid_total = purchase.unit_paid_price * qty if purchase.unit_paid_price is not None else None
    return PurchaseOut(
        id=purchase.id,
        created_at=purchase.created_at,
        sku_id=purchase.sku_id,
        volume_ml=volume_ml,
        vendor_id=purchase.vendor_id,
        vendor_name=vendor_name,
        purchased_on=purchase.purchased_on,
        quantity=purchase.quantity,
        unit_list_price=purchase.unit_list_price,
        unit_paid_price=purchase.unit_paid_price,
        list_total=list_total,
        paid_total=paid_total,
        currency=purchase.currency,
        fx_rate=purchase.fx_rate,
        foreign_unit_price=purchase.foreign_unit_price,
        discount_note=purchase.discount_note,
        import_note=purchase.import_note,
        bottle_count=bottle_count,
    )


async def _to_purchase_out(session: SessionDep, purchase: Purchase) -> PurchaseOut:
    await session.refresh(purchase)
    sku = await session.get(Sku, purchase.sku_id)
    vendor = (
        await session.scalar(
            select(Vendor).where(
                Vendor.id == purchase.vendor_id,
                Vendor.user_id == purchase.user_id,
                Vendor.deleted_at.is_(None),
            )
        )
        if purchase.vendor_id
        else None
    )
    bottle_count = await session.scalar(
        select(func.count())
        .select_from(Bottle)
        .where(Bottle.purchase_id == purchase.id, Bottle.deleted_at.is_(None))
    )
    return _purchase_out(
        purchase,
        volume_ml=sku.volume_ml if sku else None,
        vendor_name=vendor.name if vendor else None,
        bottle_count=int(bottle_count or 0),
    )


def _bottle_out(bottle: Bottle) -> BottleOut:
    loc = bottle.storage_location
    return BottleOut(
        id=bottle.id,
        purchase_id=bottle.purchase_id,
        label_no=bottle.label_no,
        status=bottle.status,
        opened_on=bottle.opened_on,
        finished_on=bottle.finished_on,
        remaining_ml=bottle.remaining_ml,
        storage_location_id=bottle.storage_location_id,
        storage_location_name=loc.name if loc and loc.deleted_at is None else None,
        note=bottle.note,
    )


@purchases_router.get("", response_model=list[PurchaseOut], summary="구매 건 목록")
async def list_purchases(
    session: SessionDep,
    user_id: UserDep,
    product_id: Annotated[uuid.UUID | None, Query()] = None,
    sku_id: Annotated[uuid.UUID | None, Query()] = None,
    vendor_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PurchaseOut]:
    stmt = (
        select(Purchase)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.deleted_at.is_(None),
            Product.deleted_at.is_(None),
        )
    )
    if product_id is not None:
        stmt = stmt.where(Sku.product_id == product_id)
    if sku_id is not None:
        stmt = stmt.where(Purchase.sku_id == sku_id)
    if vendor_id is not None:
        stmt = stmt.where(Purchase.vendor_id == vendor_id)
    rows = list(
        await session.scalars(
            stmt.order_by(Purchase.purchased_on.desc().nulls_last(), Purchase.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    if not rows:
        return []
    counts = {
        pid: cnt
        for pid, cnt in await session.execute(
            select(Bottle.purchase_id, func.count())
            .where(Bottle.purchase_id.in_([p.id for p in rows]), Bottle.deleted_at.is_(None))
            .group_by(Bottle.purchase_id)
        )
    }
    return [
        _purchase_out(
            p,
            volume_ml=p.sku.volume_ml if p.sku else None,
            vendor_name=(
                p.vendor.name
                if p.vendor and p.vendor.user_id == user_id and p.vendor.deleted_at is None
                else None
            ),
            bottle_count=int(counts.get(p.id, 0)),
        )
        for p in rows
    ]


@purchases_router.post(
    "", response_model=PurchaseOut, status_code=status.HTTP_201_CREATED, summary="구매 건 등록"
)
async def create_purchase(
    payload: PurchaseCreate, session: SessionDep, user_id: UserDep
) -> PurchaseOut:
    await lock_user_writes(session, user_id)
    sku = await load_live_sku_for_write(session, user_id=user_id, sku_id=payload.sku_id)
    if payload.vendor_id is not None:
        await _owned_vendor(session, user_id, payload.vendor_id)

    purchase = Purchase(
        user_id=user_id,
        sku_id=sku.id,
        vendor_id=payload.vendor_id,
        purchased_on=payload.purchased_on,
        quantity=payload.quantity,
        unit_list_price=payload.unit_list_price,
        unit_paid_price=payload.unit_paid_price,
        currency=payload.currency.upper(),
        fx_rate=payload.fx_rate,
        foreign_unit_price=payload.foreign_unit_price,
        discount_note=payload.discount_note,
    )
    session.add(purchase)
    await session.flush()

    if payload.create_bottles:
        for label_no in range(1, payload.quantity + 1):
            session.add(
                Bottle(
                    user_id=user_id,
                    purchase_id=purchase.id,
                    label_no=label_no,
                    status=BottleStatus.UNOPENED,
                )
            )
    await session.commit()
    return await _to_purchase_out(session, purchase)


async def _load_purchase_for_write(
    session: SessionDep, user_id: uuid.UUID, purchase_id: uuid.UUID
) -> Purchase:
    purchase = await session.scalar(
        select(Purchase)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Purchase.id == purchase_id,
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.deleted_at.is_(None),
            Product.deleted_at.is_(None),
        )
        .with_for_update(of=Purchase)
    )
    if purchase is None:
        raise NotFoundError(f"구매 건을 찾을 수 없습니다: {purchase_id}")
    return purchase


@purchases_router.patch("/{purchase_id}", response_model=PurchaseOut, summary="구매 건 수정")
async def update_purchase(
    purchase_id: uuid.UUID, payload: PurchaseUpdate, session: SessionDep, user_id: UserDep
) -> PurchaseOut:
    await lock_user_writes(session, user_id)
    purchase = await _load_purchase_for_write(session, user_id, purchase_id)
    data = payload.model_dump(exclude_unset=True)

    if "vendor_id" in data and data["vendor_id"] is not None:
        await _owned_vendor(session, user_id, data["vendor_id"])

    before: dict[str, Any] = {
        "vendor_id": purchase.vendor_id,
        "quantity": purchase.quantity,
        "purchased_on": purchase.purchased_on,
        "unit_list_price": purchase.unit_list_price,
        "unit_paid_price": purchase.unit_paid_price,
        "currency": purchase.currency,
        "fx_rate": purchase.fx_rate,
        "foreign_unit_price": purchase.foreign_unit_price,
        "discount_note": purchase.discount_note,
    }

    if any(k in data for k in ("currency", "fx_rate", "foreign_unit_price", "unit_paid_price")):
        if "currency" in data and data["currency"] is None:
            raise ValidationFailedError("통화는 비울 수 없습니다")
        current_fx = ForeignPrice(
            currency=purchase.currency,
            fx_rate=purchase.fx_rate,
            foreign_unit_price=purchase.foreign_unit_price,
            unit_paid_price=purchase.unit_paid_price,
        )
        try:
            data = reconcile_update(current_fx, data)
        except ForeignPriceError as error:
            raise ValidationFailedError(str(error)) from error
        for fx_key in ("currency", "fx_rate", "foreign_unit_price", "unit_paid_price"):
            if fx_key in data:
                val = data[fx_key]
                if fx_key == "currency" and isinstance(val, str):
                    val = val.strip().upper()
                setattr(purchase, fx_key, val)

    new_qty = data.pop("quantity", None)
    for k in ("vendor_id", "purchased_on", "unit_list_price", "discount_note"):
        if k in data:
            setattr(purchase, k, data[k])

    if new_qty is not None and new_qty != purchase.quantity:
        bottles = list(
            await session.scalars(
                select(Bottle)
                .where(Bottle.purchase_id == purchase.id, Bottle.deleted_at.is_(None))
                .order_by(Bottle.label_no.asc())
            )
        )
        if new_qty > purchase.quantity:
            max_no = (
                await session.scalar(
                    select(func.coalesce(func.max(Bottle.label_no), 0)).where(
                        Bottle.purchase_id == purchase.id
                    )
                )
                or 0
            )
            for idx in range(1, new_qty - purchase.quantity + 1):
                session.add(
                    Bottle(
                        user_id=user_id,
                        purchase_id=purchase.id,
                        label_no=max_no + idx,
                        status=BottleStatus.UNOPENED,
                    )
                )
        else:
            drop_count = purchase.quantity - new_qty
            tasted_ids = set(
                await session.scalars(
                    select(TastingSession.bottle_id).where(
                        TastingSession.bottle_id.in_([b.id for b in bottles]),
                        TastingSession.deleted_at.is_(None),
                    )
                )
            )
            removable = [
                b
                for b in reversed(bottles)
                if b.status == BottleStatus.UNOPENED and b.id not in tasted_ids
            ]
            if len(removable) < drop_count:
                raise ConflictError("시음이 없는 미개봉 병이 부족해 구매 병수를 줄일 수 없습니다")
            now = datetime.datetime.now(datetime.UTC)
            for b in removable[:drop_count]:
                b.deleted_at = now
        purchase.quantity = new_qty

    after = {k: getattr(purchase, k) for k in before}
    diff = changes(before, after)
    if diff:
        log_event(
            session,
            user_id=user_id,
            entity="purchase",
            entity_id=purchase.id,
            action="update",
            detail=diff,
        )
    await session.commit()
    return await _to_purchase_out(session, purchase)


@purchases_router.delete(
    "/{purchase_id}", status_code=status.HTTP_204_NO_CONTENT, summary="구매 건 삭제"
)
async def delete_purchase(purchase_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    purchase = await _load_purchase_for_write(session, user_id, purchase_id)
    bottles = list(
        await session.scalars(
            select(Bottle).where(Bottle.purchase_id == purchase.id, Bottle.deleted_at.is_(None))
        )
    )
    if bottles:
        tasted_bottle_count = await session.scalar(
            select(func.count(func.distinct(TastingSession.bottle_id))).where(
                TastingSession.bottle_id.in_([b.id for b in bottles]),
                TastingSession.deleted_at.is_(None),
            )
        )
        if tasted_bottle_count:
            raise ConflictError(
                f"시음 기록이 있는 병 {tasted_bottle_count}개가 있어 "
                "이 구매 건을 삭제할 수 없습니다"
            )
    now = datetime.datetime.now(datetime.UTC)
    purchase.deleted_at = now
    for b in bottles:
        b.deleted_at = now
    await session.commit()


@purchases_router.post(
    "/{purchase_id}:split", response_model=list[PurchaseOut], summary="구매 건 분할"
)
async def split_purchase(
    purchase_id: uuid.UUID, payload: PurchaseSplit, session: SessionDep, user_id: UserDep
) -> list[PurchaseOut]:
    await lock_user_writes(session, user_id)
    original = await _load_purchase_for_write(session, user_id, purchase_id)
    if sum(part.quantity for part in payload.parts) != original.quantity:
        raise ValidationFailedError("분할 병수 합계가 원래 구매 병수와 같아야 합니다")

    # 모든 조각의 구매처(명시 또는 상속) 소유권·생존 여부를 먼저 검증한다.
    resolved_vendor_ids: list[uuid.UUID | None] = []
    for part in payload.parts:
        target_vid = part.vendor_id if part.vendor_id is not None else original.vendor_id
        if target_vid is not None:
            await _owned_vendor(session, user_id, target_vid)
        resolved_vendor_ids.append(target_vid)

    bottles = list(
        await session.scalars(
            select(Bottle)
            .where(Bottle.purchase_id == original.id, Bottle.deleted_at.is_(None))
            .order_by(Bottle.label_no.asc())
        )
    )
    created: list[Purchase] = []
    offset = 0
    for part, target_vid in zip(payload.parts, resolved_vendor_ids, strict=True):
        fields_set = part.model_fields_set
        part_paid = (
            part.unit_paid_price if "unit_paid_price" in fields_set else original.unit_paid_price
        )
        part_currency = original.currency
        part_fx_rate = original.fx_rate
        part_foreign_price = original.foreign_unit_price
        if (
            "unit_paid_price" in fields_set
            and part_paid != original.unit_paid_price
            and original.foreign_unit_price is not None
        ):
            # 분할 건의 원화 실구매가를 개별 조정하면 원 구매 외화 단가와 어긋나 원화로 분리한다.
            part_currency = "KRW"
            part_fx_rate = None
            part_foreign_price = None
        child = Purchase(
            user_id=user_id,
            sku_id=original.sku_id,
            vendor_id=target_vid,
            purchased_on=(
                part.purchased_on if "purchased_on" in fields_set else original.purchased_on
            ),
            quantity=part.quantity,
            unit_list_price=(
                part.unit_list_price
                if "unit_list_price" in fields_set
                else original.unit_list_price
            ),
            unit_paid_price=part_paid,
            currency=part_currency,
            fx_rate=part_fx_rate,
            foreign_unit_price=part_foreign_price,
            discount_note=original.discount_note,
        )
        session.add(child)
        await session.flush()
        moved = bottles[offset : offset + part.quantity]
        for idx, bottle in enumerate(moved, start=1):
            bottle.purchase_id = child.id
            bottle.label_no = idx
        for idx in range(len(moved) + 1, part.quantity + 1):
            session.add(
                Bottle(
                    user_id=user_id,
                    purchase_id=child.id,
                    label_no=idx,
                    status=BottleStatus.UNOPENED,
                )
            )
        offset += len(moved)
        created.append(child)

    original.deleted_at = datetime.datetime.now(datetime.UTC)
    await session.commit()
    return [await _to_purchase_out(session, p) for p in created]


async def _load_purchase_readonly(
    session: SessionDep, user_id: uuid.UUID, purchase_id: uuid.UUID
) -> Purchase:
    purchase = await session.scalar(
        select(Purchase)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Purchase.id == purchase_id,
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.deleted_at.is_(None),
            Product.deleted_at.is_(None),
        )
    )
    if purchase is None:
        raise NotFoundError(f"구매 건을 찾을 수 없습니다: {purchase_id}")
    return purchase


@purchases_router.get(
    "/{purchase_id}/bottles", response_model=list[BottleOut], summary="구매 병 목록"
)
async def list_purchase_bottles(
    purchase_id: uuid.UUID, session: SessionDep, user_id: UserDep
) -> list[BottleOut]:
    await _load_purchase_readonly(session, user_id, purchase_id)
    bottles = list(
        await session.scalars(
            select(Bottle)
            .where(
                Bottle.purchase_id == purchase_id,
                Bottle.user_id == user_id,
                Bottle.deleted_at.is_(None),
            )
            .options(selectinload(Bottle.storage_location))
            .order_by(Bottle.label_no.asc())
        )
    )
    return [_bottle_out(b) for b in bottles]


@purchases_router.get("/{purchase_id}/history", summary="구매 변경 이력")
async def purchase_history(
    purchase_id: uuid.UUID, session: SessionDep, user_id: UserDep
) -> list[dict[str, Any]]:
    await _load_purchase_readonly(session, user_id, purchase_id)
    return await entity_history(session, user_id=user_id, entity="purchase", entity_id=purchase_id)
