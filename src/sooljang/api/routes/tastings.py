"""병 상태 전이·보관 위치·시음 노트 라우터 (v2.0)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.api.pagination import Cursor
from sooljang.api.schemas.tasting import (
    BottleLocationUpdate,
    BottleOut,
    DrinkableBottleOut,
    FinishBottleRequest,
    HandOverRequest,
    OpenBottleRequest,
    SetRemainingRequest,
    ShelfLifeAdviceOut,
    TastingCalendarDay,
    TastingCreate,
    TastingOut,
    TastingPageOut,
    TastingSummaryOut,
    TastingUpdate,
    TaxonomyOut,
)
from sooljang.application.history import bottle_history, log_event
from sooljang.application.products import category_path_map, load_product
from sooljang.application.skus import load_live_sku_for_write
from sooljang.application.tastings import (
    BottleTransitionError,
    InsufficientRemainingError,
    InvalidRatingError,
    TastingInput,
    finish_bottle,
    hand_over_bottle,
    list_tastings,
    live_bottles_query,
    load_bottle_for_write,
    open_bottle,
    record_tasting,
    reopen_bottle,
    set_remaining,
    summarize_tastings,
    unopen_bottle,
)
from sooljang.application.write_locks import lock_user_writes
from sooljang.clock import local_today, utc_now
from sooljang.domain.flavor_taxonomy import (
    FLAVOR_TAXONOMY,
    SENSORY_AXES,
    opened_shelf_life_advice,
)
from sooljang.domain.metrics import quantize_rating
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    StorageLocation,
    TastingSession,
    Vendor,
)

bottles_router = APIRouter(prefix="/bottles", tags=["bottles"])
tastings_router = APIRouter(prefix="/tastings", tags=["tastings"])


def _bottle_out(record: Bottle) -> BottleOut:
    loc = record.storage_location
    return BottleOut(
        id=record.id,
        purchase_id=record.purchase_id,
        label_no=record.label_no,
        status=record.status,
        opened_on=record.opened_on,
        finished_on=record.finished_on,
        remaining_ml=record.remaining_ml,
        storage_location_id=record.storage_location_id,
        storage_location_name=loc.name if loc and loc.deleted_at is None else None,
        note=record.note,
    )


async def _get_bottle(
    session: SessionDep, user_id: uuid.UUID, bottle_id: uuid.UUID, *, for_update: bool = False
) -> Bottle:
    if for_update:
        record = await load_bottle_for_write(session, user_id=user_id, bottle_id=bottle_id)
    else:
        record = await session.scalar(live_bottles_query(user_id).where(Bottle.id == bottle_id))
    if record is None:
        raise NotFoundError("병을 찾을 수 없습니다")
    return record


@bottles_router.get(
    "/drink-soon",
    response_model=list[DrinkableBottleOut],
    summary="먼저 마시면 좋은 개봉 병 우선 추천",
)
async def list_drink_soon_bottles(
    session: SessionDep,
    user_id: UserDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[DrinkableBottleOut]:
    """개봉 경과일·주종별 음용 참고 배지·잔량 비율을 합산해 우선 음용 병을 정렬한다."""
    open_bottles = await list_drinkable_bottles(
        session=session, user_id=user_id, status_filter=BottleStatus.OPEN
    )
    level_weight = {"drink_soon": 3, "watch": 2, "fresh": 1}

    def _priority(item: DrinkableBottleOut) -> tuple[int, float, int]:
        lvl = level_weight.get(item.shelf_life_advice.level, 0) if item.shelf_life_advice else 0
        ratio = (
            item.remaining_ml / item.volume_ml
            if item.remaining_ml is not None and item.volume_ml > 0
            else 1.0
        )
        days = item.days_open or 0
        return (-lvl, ratio, -days)

    open_bottles.sort(key=_priority)
    return open_bottles[:limit]


@bottles_router.get(
    "/drinkable", response_model=list[DrinkableBottleOut], summary="마실 수 있는 병 목록"
)
async def list_drinkable_bottles(
    session: SessionDep,
    user_id: UserDep,
    status_filter: Annotated[BottleStatus | None, Query(alias="status")] = None,
) -> list[DrinkableBottleOut]:
    """홈 열린 병 · 빠른 시음 · AI 소믈리에용 보유 병 목록(사진·잔량·음용 참고 배지 포함)."""
    stmt = (
        select(Bottle, Purchase, Sku, Product, Vendor, StorageLocation)
        .join(Purchase, Purchase.id == Bottle.purchase_id)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .outerjoin(
            Vendor,
            (Vendor.id == Purchase.vendor_id)
            & (Vendor.user_id == user_id)
            & (Vendor.deleted_at.is_(None)),
        )
        .outerjoin(
            StorageLocation,
            (StorageLocation.id == Bottle.storage_location_id)
            & (StorageLocation.user_id == user_id)
            & (StorageLocation.deleted_at.is_(None)),
        )
        .where(
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
            Purchase.deleted_at.is_(None),
            Sku.deleted_at.is_(None),
            Product.deleted_at.is_(None),
            Bottle.status.in_(
                [status_filter] if status_filter else [BottleStatus.OPEN, BottleStatus.UNOPENED]
            ),
        )
    )
    rows = (await session.execute(stmt)).all()
    cat_paths = await category_path_map(session, user_id)
    today = local_today()
    items: list[DrinkableBottleOut] = []
    for bottle, purchase, sku, product, vendor, loc in rows:
        path = cat_paths.get(product.category_id, []) if product.category_id else []
        days_open = (
            (today - bottle.opened_on).days
            if bottle.status == BottleStatus.OPEN and bottle.opened_on is not None
            else None
        )
        ratio = (
            bottle.remaining_ml / sku.volume_ml
            if bottle.remaining_ml is not None and sku.volume_ml > 0
            else None
        )
        advice = (
            opened_shelf_life_advice(
                category_path=path,
                days_open=days_open,
                remaining_ratio=ratio,
                abv=float(product.abv) if product.abv is not None else None,
            )
            if bottle.status == BottleStatus.OPEN
            else None
        )
        items.append(
            DrinkableBottleOut(
                id=bottle.id,
                purchase_id=bottle.purchase_id,
                label_no=bottle.label_no,
                status=bottle.status,
                opened_on=bottle.opened_on,
                finished_on=bottle.finished_on,
                remaining_ml=bottle.remaining_ml,
                storage_location_id=bottle.storage_location_id,
                storage_location_name=loc.name if loc else None,
                note=bottle.note,
                product_id=product.id,
                product_name=product.name,
                sku_id=sku.id,
                volume_ml=sku.volume_ml,
                category_path=path,
                cover_attachment_id=product.cover_attachment_id,
                vintage=product.vintage,
                age_years=product.age_years,
                abv=product.abv,
                purchased_on=purchase.purchased_on,
                vendor_name=vendor.name if vendor else None,
                days_open=days_open,
                shelf_life_advice=(
                    ShelfLifeAdviceOut(
                        level=advice.level,
                        label=advice.label,
                        reference_days=advice.reference_days,
                    )
                    if advice
                    else None
                ),
            )
        )
    # 열린 병(최근 개봉순) → 미개봉(오래된 구매순)
    items.sort(
        key=lambda item: (
            0 if item.status == BottleStatus.OPEN else 1,
            -(item.opened_on.toordinal() if item.opened_on else 0)
            if item.status == BottleStatus.OPEN
            else (item.purchased_on.toordinal() if item.purchased_on else 9_999_999),
            item.product_name,
            item.label_no,
        )
    )
    return items


@bottles_router.get("", response_model=list[BottleOut], summary="병 목록")
async def list_bottles(
    session: SessionDep,
    user_id: UserDep,
    bottle_status: Annotated[BottleStatus | None, Query(alias="status")] = None,
    in_stock: Annotated[bool | None, Query()] = None,
    product_id: Annotated[uuid.UUID | None, Query()] = None,
    storage_location_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[BottleOut]:
    stmt = live_bottles_query(user_id)
    if bottle_status is not None:
        stmt = stmt.where(Bottle.status == bottle_status)
    if in_stock is True:
        stmt = stmt.where(Bottle.status.in_([BottleStatus.UNOPENED, BottleStatus.OPEN]))
    elif in_stock is False:
        stmt = stmt.where(Bottle.status.not_in([BottleStatus.UNOPENED, BottleStatus.OPEN]))
    if product_id is not None:
        stmt = stmt.where(Product.id == product_id)
    if storage_location_id is not None:
        stmt = stmt.where(Bottle.storage_location_id == storage_location_id)
    records = await session.scalars(
        stmt.order_by(Bottle.created_at.desc(), Bottle.id.desc()).offset(offset).limit(limit)
    )
    return [_bottle_out(record) for record in records]


@bottles_router.get("/{bottle_id}", response_model=BottleOut, summary="병 조회")
async def get_bottle(session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID) -> BottleOut:
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:open", response_model=BottleOut, summary="개봉")
async def open_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: OpenBottleRequest
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    try:
        await open_bottle(
            session, record, opened_on=payload.opened_on, remaining_ml=payload.remaining_ml
        )
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:finish", response_model=BottleOut, summary="소진")
async def finish_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: FinishBottleRequest
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    try:
        await finish_bottle(session, record, finished_on=payload.finished_on)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:gift", response_model=BottleOut, summary="증여")
async def gift_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: HandOverRequest
) -> BottleOut:
    return await _hand_over(session, user_id, bottle_id, payload, BottleStatus.GIFTED)


@bottles_router.post("/{bottle_id}:sell", response_model=BottleOut, summary="판매")
async def sell_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: HandOverRequest
) -> BottleOut:
    return await _hand_over(session, user_id, bottle_id, payload, BottleStatus.SOLD)


async def _hand_over(
    session: SessionDep,
    user_id: uuid.UUID,
    bottle_id: uuid.UUID,
    payload: HandOverRequest,
    new_status: BottleStatus,
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    try:
        await hand_over_bottle(session, record, status=new_status, note=payload.note, on=payload.on)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:reopen", response_model=BottleOut, summary="상태 되돌리기")
async def reopen_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    try:
        await reopen_bottle(session, record)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:remaining", response_model=BottleOut, summary="잔량 조정")
async def set_remaining_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: SetRemainingRequest
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    try:
        await set_remaining(session, record, remaining_ml=payload.remaining_ml, on=payload.on)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:unopen", response_model=BottleOut, summary="개봉 취소")
async def unopen_bottle_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    has_tasting = await session.scalar(
        select(TastingSession.id)
        .where(TastingSession.bottle_id == bottle_id, TastingSession.deleted_at.is_(None))
        .limit(1)
    )
    if has_tasting is not None:
        raise ConflictError("시음 기록이 있는 병은 미개봉으로 되돌릴 수 없습니다")
    try:
        await unopen_bottle(session, record)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.patch(
    "/{bottle_id}/location", response_model=BottleOut, summary="병 보관 위치 이동"
)
async def move_bottle_location(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: BottleLocationUpdate
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    if payload.storage_location_id is not None:
        loc = await session.scalar(
            select(StorageLocation).where(
                StorageLocation.id == payload.storage_location_id,
                StorageLocation.user_id == user_id,
                StorageLocation.deleted_at.is_(None),
            )
        )
        if loc is None:
            raise NotFoundError("보관 위치를 찾을 수 없습니다")
    old_loc = record.storage_location_id
    record.storage_location_id = payload.storage_location_id
    if old_loc != payload.storage_location_id:
        log_event(
            session,
            user_id=user_id,
            entity="bottle",
            entity_id=record.id,
            action="move",
            detail={
                "from_location_id": old_loc,
                "to_location_id": payload.storage_location_id,
            },
        )
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.get(
    "/{bottle_id}/tastings", response_model=list[TastingOut], summary="병별 시음 타임라인"
)
async def list_bottle_tastings(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID
) -> list[TastingOut]:
    await _get_bottle(session, user_id, bottle_id)
    rows = await list_tastings(session, user_id=user_id, bottle_id=bottle_id, limit=200)
    return await _enrich_tastings(session, user_id, rows)


@bottles_router.get("/{bottle_id}/history", summary="병 변경 이력")
async def get_bottle_history(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID
) -> list[dict[str, Any]]:
    await _get_bottle(session, user_id, bottle_id)
    return await bottle_history(session, user_id=user_id, bottle_id=bottle_id)


# --- 시음 세션 ---------------------------------------------------------------


async def _enrich_tastings(
    session: SessionDep, user_id: uuid.UUID, rows: list[TastingSession]
) -> list[TastingOut]:
    if not rows:
        return []
    product_ids = {r.product_id for r in rows}
    sku_ids = {r.sku_id for r in rows if r.sku_id is not None}
    bottle_ids = {r.bottle_id for r in rows if r.bottle_id is not None}

    products = {
        p.id: p for p in await session.scalars(select(Product).where(Product.id.in_(product_ids)))
    }
    skus = (
        {s.id: s for s in await session.scalars(select(Sku).where(Sku.id.in_(sku_ids)))}
        if sku_ids
        else {}
    )
    bottles = (
        {b.id: b for b in await session.scalars(select(Bottle).where(Bottle.id.in_(bottle_ids)))}
        if bottle_ids
        else {}
    )
    cat_paths = await category_path_map(session, user_id)

    result: list[TastingOut] = []
    for r in rows:
        prod = products.get(r.product_id)
        sku = skus.get(r.sku_id) if r.sku_id else None
        bottle = bottles.get(r.bottle_id) if r.bottle_id else None
        result.append(
            TastingOut(
                id=r.id,
                product_id=r.product_id,
                product_name=prod.name if prod else "",
                category_path=(
                    cat_paths.get(prod.category_id, []) if prod and prod.category_id else []
                ),
                cover_attachment_id=prod.cover_attachment_id if prod else None,
                bottle_id=r.bottle_id,
                bottle_label_no=bottle.label_no if bottle else None,
                sku_id=r.sku_id,
                volume_ml=sku.volume_ml if sku else None,
                tasted_on=r.tasted_on,
                poured_ml=r.poured_ml,
                rating=r.rating,
                nose=r.nose,
                palate=r.palate,
                finish=r.finish,
                note=r.note,
                flavor_tags=list(r.flavor_tags or []),
                sensory_profile=r.sensory_profile,
                photo_attachment_id=r.photo_attachment_id,
                place=r.place,
                companions=r.companions,
                deleted_at=r.deleted_at,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return result


@tastings_router.get("/taxonomy", response_model=TaxonomyOut, summary="주종별 향미·감각 기준")
async def get_tasting_taxonomy() -> TaxonomyOut:
    return TaxonomyOut(
        flavors={k: list(v) for k, v in FLAVOR_TAXONOMY.items()},
        sensory_axes=[{"key": k, "label": label} for k, label in SENSORY_AXES],
    )


@tastings_router.get(
    "/calendar", response_model=list[TastingCalendarDay], summary="월별 음주 캘린더"
)
async def get_tasting_calendar(
    session: SessionDep,
    user_id: UserDep,
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")],
) -> list[TastingCalendarDay]:
    year, mon = int(month[:4]), int(month[5:7])
    start = datetime.date(year, mon, 1)
    end = (
        datetime.date(year + 1, 1, 1) if mon == 12 else datetime.date(year, mon + 1, 1)
    ) - datetime.timedelta(days=1)
    rows = (
        await session.execute(
            select(
                TastingSession.tasted_on,
                func.count(TastingSession.id),
                func.coalesce(func.sum(TastingSession.poured_ml), 0),
                func.avg(TastingSession.rating),
            )
            .join(Product, Product.id == TastingSession.product_id)
            .where(
                TastingSession.user_id == user_id,
                TastingSession.deleted_at.is_(None),
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
                TastingSession.tasted_on >= start,
                TastingSession.tasted_on <= end,
            )
            .group_by(TastingSession.tasted_on)
            .order_by(TastingSession.tasted_on.asc())
        )
    ).all()
    return [
        TastingCalendarDay(
            date=d,
            count=int(cnt),
            total_poured_ml=int(poured),
            avg_rating=quantize_rating(Decimal(str(avg))) if avg is not None else None,
        )
        for d, cnt, poured, avg in rows
    ]


@tastings_router.get("/summary", response_model=TastingSummaryOut, summary="시음 요약")
async def tasting_summary(
    session: SessionDep,
    user_id: UserDep,
    product_id: uuid.UUID | None = None,
    sku_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    tasted_on_min: datetime.date | None = None,
    tasted_on_max: datetime.date | None = None,
) -> TastingSummaryOut:
    summary = await summarize_tastings(
        session,
        user_id=user_id,
        product_id=product_id,
        sku_id=sku_id,
        bottle_id=bottle_id,
        tasted_on_min=tasted_on_min,
        tasted_on_max=tasted_on_max,
    )
    return TastingSummaryOut(
        session_count=summary.session_count,
        rated_count=summary.rated_count,
        average_rating=summary.average_rating,
        first_rating=summary.first_rating,
        latest_rating=summary.latest_rating,
        rating_change=summary.rating_change,
        total_poured_ml=summary.total_poured_ml,
        first_tasted_on=summary.first_tasted_on,
        latest_tasted_on=summary.latest_tasted_on,
    )


@tastings_router.get(
    "/deleted", response_model=list[TastingOut], summary="최근 30일 삭제 시음 휴지통"
)
async def list_deleted_tastings(session: SessionDep, user_id: UserDep) -> list[TastingOut]:
    cutoff = utc_now() - datetime.timedelta(days=30)
    rows = list(
        await session.scalars(
            select(TastingSession)
            .join(Product, Product.id == TastingSession.product_id)
            .where(
                TastingSession.user_id == user_id,
                TastingSession.deleted_at.is_not(None),
                TastingSession.deleted_at >= cutoff,
                Product.deleted_at.is_(None),
            )
            .order_by(TastingSession.deleted_at.desc())
            .limit(100)
        )
    )
    return await _enrich_tastings(session, user_id, rows)


@tastings_router.get("", response_model=TastingPageOut, summary="시음 타임라인 목록")
async def get_tastings(
    session: SessionDep,
    user_id: UserDep,
    product_id: uuid.UUID | None = None,
    sku_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    tasted_on_min: datetime.date | None = None,
    tasted_on_max: datetime.date | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: str | None = None,
) -> TastingPageOut:
    before: tuple[datetime.date, uuid.UUID] | None = None
    if cursor:
        decoded = Cursor.decode(cursor)
        if not isinstance(decoded.sort_value, str):
            raise ValidationFailedError("cursor 값이 올바르지 않습니다")
        try:
            before = (datetime.date.fromisoformat(decoded.sort_value), decoded.id)
        except ValueError as error:
            raise ValidationFailedError("cursor 날짜 형식이 올바르지 않습니다") from error
    rows = await list_tastings(
        session,
        user_id=user_id,
        product_id=product_id,
        sku_id=sku_id,
        bottle_id=bottle_id,
        tasted_on_min=tasted_on_min,
        tasted_on_max=tasted_on_max,
        limit=limit + 1,
        before=before,
    )
    has_more = len(rows) > limit
    visible = rows[:limit]
    items = await _enrich_tastings(session, user_id, visible)
    next_cursor = (
        Cursor(sort_value=visible[-1].tasted_on.isoformat(), id=visible[-1].id).encode()
        if has_more
        else None
    )
    return TastingPageOut(items=items, next_cursor=next_cursor)


@tastings_router.post(
    "", response_model=TastingOut, status_code=status.HTTP_201_CREATED, summary="시음 기록"
)
async def create_tasting(
    payload: TastingCreate, session: SessionDep, user_id: UserDep
) -> TastingOut:
    await lock_user_writes(session, user_id)
    bottle: Bottle | None = None
    sku_id = payload.sku_id
    product_id = payload.product_id

    if payload.bottle_id is not None:
        bottle = await _get_bottle(session, user_id, payload.bottle_id, for_update=True)
        purchase = await session.get(Purchase, bottle.purchase_id)
        if purchase is None:
            raise NotFoundError("병의 구매 정보를 찾을 수 없습니다")
        sku_id = purchase.sku_id
        sku = await session.get(Sku, sku_id)
        if sku is None:
            raise NotFoundError("병의 규격 정보를 찾을 수 없습니다")
        product_id = sku.product_id
    elif sku_id is not None:
        sku = await load_live_sku_for_write(session, user_id=user_id, sku_id=sku_id)
        product_id = sku.product_id
    elif product_id is not None:
        await load_product(session, user_id=user_id, product_id=product_id)
    else:
        raise ValidationFailedError("product_id, sku_id 또는 bottle_id 중 하나가 필요합니다")

    assert product_id is not None
    try:
        record = await record_tasting(
            session,
            user_id=user_id,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=TastingInput(
                tasted_on=payload.tasted_on,
                poured_ml=payload.poured_ml,
                rating=payload.rating,
                nose=payload.nose,
                palate=payload.palate,
                finish=payload.finish,
                note=payload.note,
                flavor_tags=payload.flavor_tags,
                sensory_profile=payload.sensory_profile,
                place=payload.place,
                companions=payload.companions,
            ),
        )
    except (BottleTransitionError, InsufficientRemainingError, InvalidRatingError) as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    enriched = await _enrich_tastings(session, user_id, [record])
    return enriched[0]


@tastings_router.patch("/{tasting_id}", response_model=TastingOut, summary="시음 수정")
async def update_tasting(
    tasting_id: uuid.UUID, payload: TastingUpdate, session: SessionDep, user_id: UserDep
) -> TastingOut:
    await lock_user_writes(session, user_id)
    record = await session.scalar(
        select(TastingSession)
        .join(Product, Product.id == TastingSession.product_id)
        .where(
            TastingSession.id == tasting_id,
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if record is None:
        raise NotFoundError("시음 기록을 찾을 수 없습니다")
    data = payload.model_dump(exclude_unset=True)
    if "tasted_on" in data and data["tasted_on"] is None:
        raise ValidationFailedError("시음 날짜는 비울 수 없습니다")
    if "flavor_tags" in data and data["flavor_tags"] is not None:
        data["flavor_tags"] = list(
            dict.fromkeys(t.strip() for t in data["flavor_tags"] if t.strip())
        )[:20]
    for key, value in data.items():
        setattr(record, key, value)
    await session.commit()
    await session.refresh(record)
    enriched = await _enrich_tastings(session, user_id, [record])
    return enriched[0]


@tastings_router.delete(
    "/{tasting_id}", status_code=status.HTTP_204_NO_CONTENT, summary="시음 삭제"
)
async def delete_tasting(tasting_id: uuid.UUID, session: SessionDep, user_id: UserDep) -> None:
    await lock_user_writes(session, user_id)
    record = await session.scalar(
        select(TastingSession).where(
            TastingSession.id == tasting_id,
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
        )
    )
    if record is None:
        raise NotFoundError("시음 기록을 찾을 수 없습니다")
    record.deleted_at = utc_now()
    await session.commit()


@tastings_router.post("/{tasting_id}/restore", response_model=TastingOut, summary="삭제 시음 복구")
async def restore_tasting(
    tasting_id: uuid.UUID, session: SessionDep, user_id: UserDep
) -> TastingOut:
    await lock_user_writes(session, user_id)
    cutoff = utc_now() - datetime.timedelta(days=30)
    record = await session.scalar(
        select(TastingSession)
        .join(Product, Product.id == TastingSession.product_id)
        .where(
            TastingSession.id == tasting_id,
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_not(None),
            TastingSession.deleted_at >= cutoff,
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if record is None:
        raise NotFoundError("복구할 수 있는 시음 기록을 찾을 수 없습니다")
    record.deleted_at = None
    await session.commit()
    await session.refresh(record)
    enriched = await _enrich_tastings(session, user_id, [record])
    return enriched[0]
