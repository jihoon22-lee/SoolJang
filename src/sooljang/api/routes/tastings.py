"""병 상태 전이·보관 위치·시음 노트 라우터 (v2.0)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status
from pydantic import AwareDatetime, ValidationError
from sqlalchemy import case, func, or_, select

from sooljang.api.deps import IdempotencyKey, SessionDep, UserDep
from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.api.pagination import Cursor
from sooljang.api.schemas.history import HistoryEventOut, RevertTastingRequest
from sooljang.api.schemas.tasting import (
    BottleLocationUpdate,
    BottleOut,
    DrinkableBottleOut,
    FinishBottleRequest,
    HandOverRequest,
    OpenBottleRequest,
    SetOpenedOnRequest,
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
from sooljang.application.history import (
    can_restore_tasting,
    changes,
    entity_history,
    log_event,
    previous_tasting_fields,
    set_deletion,
)
from sooljang.application.idempotency import Creation
from sooljang.application.products import category_path_map, load_product, matching_product_ids
from sooljang.application.skus import load_live_sku_for_write
from sooljang.application.tastings import (
    BottleInputError,
    BottleTransitionError,
    InsufficientRemainingError,
    InvalidRatingError,
    TastingInput,
    finish_bottle,
    hand_over_bottle,
    linked_tastings_query,
    list_tastings,
    live_bottles_query,
    load_bottle_for_write,
    open_bottle,
    record_tasting,
    reopen_bottle,
    set_opened_on,
    set_remaining,
    summarize_tastings,
    tasting_conditions,
    unopen_bottle,
)
from sooljang.application.write_locks import check_version, lock_user_writes
from sooljang.clock import local_today, utc_now
from sooljang.domain.flavor_taxonomy import (
    FLAVOR_TAXONOMY,
    SENSORY_AXES,
    SENSORY_SCALES,
    opened_shelf_life_advice,
)
from sooljang.domain.metrics import quantize_rating
from sooljang.domain.taste_words import tag_patterns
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
        updated_at=record.updated_at,
        purchase_id=record.purchase_id,
        sku_id=record.purchase.sku_id,
        volume_ml=record.purchase.sku.volume_ml,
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
        await lock_user_writes(session, user_id)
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
    open_bottles = await _drinkable_page(session, user_id, BottleStatus.OPEN, limit=None)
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
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    q: Annotated[str | None, Query(max_length=300)] = None,
    after_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> list[DrinkableBottleOut]:
    """열린 병은 마지막으로 열거나 마신 날이 최근인 순서, 미개봉은 구매일 오름차순이다.

    마지막 병 ID로 다음 페이지를 읽는다.
    """
    if status_filter not in {None, BottleStatus.OPEN, BottleStatus.UNOPENED}:
        raise ValidationFailedError("개봉 또는 미개봉 상태를 선택하세요")
    return await _drinkable_page(
        session,
        user_id,
        status_filter,
        limit=limit,
        q=q,
        after_id=after_id,
        bottle_id=bottle_id,
        product_id=product_id,
    )


async def _drinkable_page(
    session: SessionDep,
    user_id: uuid.UUID,
    status_filter: BottleStatus | None,
    *,
    limit: int | None,
    q: str | None = None,
    after_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
) -> list[DrinkableBottleOut]:
    # 배지 계산에 필요한 원천 값과 실제 응답 열만 읽는다.
    stmt = (
        select(
            Bottle.id,
            Bottle.updated_at,
            Bottle.purchase_id,
            Bottle.label_no,
            Bottle.status,
            Bottle.opened_on,
            Bottle.finished_on,
            Bottle.remaining_ml,
            Bottle.storage_location_id,
            Bottle.note,
            StorageLocation.name.label("storage_location_name"),
            Product.id.label("product_id"),
            Product.name.label("product_name"),
            Product.category_id,
            Product.cover_attachment_id,
            Product.vintage,
            Product.age_years,
            Product.abv,
            Sku.id.label("sku_id"),
            Sku.volume_ml,
            Purchase.purchased_on,
            Vendor.name.label("vendor_name"),
        )
        .select_from(Bottle)
        .join(Purchase, Purchase.id == Bottle.purchase_id)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .outerjoin(
            Vendor,
            (Vendor.id == Purchase.vendor_id)
            & (Vendor.user_id == user_id)
            & Vendor.deleted_at.is_(None),
        )
        .outerjoin(
            StorageLocation,
            (StorageLocation.id == Bottle.storage_location_id)
            & (StorageLocation.user_id == user_id)
            & StorageLocation.deleted_at.is_(None),
        )
        .where(
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.user_id == user_id,
            Sku.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
            Bottle.status.in_(
                [status_filter] if status_filter else [BottleStatus.OPEN, BottleStatus.UNOPENED]
            ),
        )
    )
    if bottle_id is not None:
        stmt = stmt.where(Bottle.id == bottle_id)
    if product_id is not None:
        stmt = stmt.where(Product.id == product_id)
    if q and q.strip():
        ids = await matching_product_ids(session, user_id, q)
        if not ids:
            return []
        stmt = stmt.where(Product.id.in_(ids))
    # 병마다 하위 쿼리를 돌리면 플래너가 비용을 크게 잡아 느린 계획을 고르므로 한 번에 묶는다.
    poured = (
        select(TastingSession.bottle_id, func.max(TastingSession.tasted_on).label("last_on"))
        .where(
            TastingSession.user_id == user_id,
            TastingSession.bottle_id.is_not(None),
            TastingSession.deleted_at.is_(None),
        )
        .group_by(TastingSession.bottle_id)
        .subquery()
    )
    stmt = stmt.outerjoin(poured, poured.c.bottle_id == Bottle.id)
    # 연 날을 모르는 병도 마신 날로 줄을 선다. greatest는 NULL을 빼고 비교한다.
    last_used = func.greatest(Bottle.opened_on, poured.c.last_on)
    order = [
        Bottle.status.asc(),
        case((Bottle.status == BottleStatus.OPEN, last_used)).desc().nulls_last(),
        case((Bottle.status == BottleStatus.UNOPENED, Purchase.purchased_on)).asc().nulls_last(),
        Product.name,
        Bottle.label_no,
        Bottle.id,
    ]
    if after_id is not None:
        # 같은 검색 조건의 순위에서만 이어 읽는다. 타 계정/필터 밖 기준점은 무효다.
        ranked = stmt.with_only_columns(
            Bottle.id, func.row_number().over(order_by=order).label("pos")
        ).cte()
        anchor = await session.scalar(select(ranked.c.pos).where(ranked.c.id == after_id))
        if anchor is None:
            raise ValidationFailedError("마지막 병이 변경되었습니다. 처음부터 다시 조회하세요")
        # 다음 쿼리에서 기준점의 순서까지 다시 비교해야 중간에 새 병이 추가돼도 반복되지 않는다.
        start = select(ranked.c.pos).where(ranked.c.id == after_id).scalar_subquery()
        stmt = stmt.where(Bottle.id.in_(select(ranked.c.id).where(ranked.c.pos > start)))
    stmt = stmt.order_by(*order)
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).mappings().all()
    if not rows:
        return []
    cat_paths = await category_path_map(session, user_id)
    today = local_today()
    items: list[DrinkableBottleOut] = []
    for row in rows:
        fields = dict(row)
        path = cat_paths.get(fields.pop("category_id"), [])
        days_open = None
        advice = None
        if row["status"] == BottleStatus.OPEN:
            if row["opened_on"] is not None:
                days_open = (today - row["opened_on"]).days
            advice = opened_shelf_life_advice(
                category_path=path,
                days_open=days_open,
                remaining_ratio=(
                    row["remaining_ml"] / row["volume_ml"]
                    if row["remaining_ml"] is not None and row["volume_ml"] > 0
                    else None
                ),
                abv=float(row["abv"]) if row["abv"] is not None else None,
            )
        items.append(
            DrinkableBottleOut(
                **fields,
                category_path=path,
                days_open=days_open,
                shelf_life_advice=ShelfLifeAdviceOut(
                    level=advice.level, label=advice.label, reference_days=advice.reference_days
                )
                if advice
                else None,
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
    check_version(record.updated_at, payload.if_unmodified_since)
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
    check_version(record.updated_at, payload.if_unmodified_since)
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
    check_version(record.updated_at, payload.if_unmodified_since)
    try:
        await hand_over_bottle(session, record, status=new_status, note=payload.note, on=payload.on)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:reopen", response_model=BottleOut, summary="상태 되돌리기")
async def reopen_bottle_endpoint(
    session: SessionDep,
    user_id: UserDep,
    bottle_id: uuid.UUID,
    if_unmodified_since: Annotated[AwareDatetime | None, Query()] = None,
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    check_version(record.updated_at, if_unmodified_since)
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
    check_version(record.updated_at, payload.if_unmodified_since)
    try:
        await set_remaining(session, record, remaining_ml=payload.remaining_ml, on=payload.on)
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post(
    "/{bottle_id}:opened-on", response_model=BottleOut, summary="개봉일 기록과 정정"
)
async def set_opened_on_endpoint(
    session: SessionDep, user_id: UserDep, bottle_id: uuid.UUID, payload: SetOpenedOnRequest
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    check_version(record.updated_at, payload.if_unmodified_since)
    try:
        await set_opened_on(session, record, opened_on=payload.opened_on)
    except BottleInputError as error:
        raise ValidationFailedError(str(error)) from error
    except BottleTransitionError as error:
        raise ConflictError(str(error)) from error
    await session.commit()
    session.expire(record)
    return _bottle_out(await _get_bottle(session, user_id, bottle_id))


@bottles_router.post("/{bottle_id}:unopen", response_model=BottleOut, summary="개봉 취소")
async def unopen_bottle_endpoint(
    session: SessionDep,
    user_id: UserDep,
    bottle_id: uuid.UUID,
    if_unmodified_since: Annotated[AwareDatetime | None, Query()] = None,
) -> BottleOut:
    record = await _get_bottle(session, user_id, bottle_id, for_update=True)
    check_version(record.updated_at, if_unmodified_since)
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
    check_version(record.updated_at, payload.if_unmodified_since)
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


@bottles_router.get(
    "/{bottle_id}/history",
    summary="병 변경 이력",
    response_model=list[HistoryEventOut],
    response_model_exclude_unset=True,
)
async def get_bottle_history(
    session: SessionDep,
    user_id: UserDep,
    bottle_id: uuid.UUID,
    response: Response,
    detailed: bool = False,
) -> list[dict[str, Any]]:
    bottle = await session.scalar(
        live_bottles_query(user_id, include_deleted=detailed).where(Bottle.id == bottle_id)
    )
    if bottle is None:
        raise NotFoundError("병을 찾을 수 없습니다")
    response.headers["Cache-Control"] = "private, no-store"
    return await entity_history(session, bottle, detailed=detailed)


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
        tag_patterns=tag_patterns(),
        sensory_axes=[
            {"key": key, "label": label, "low": low, "high": high}
            for key, label in SENSORY_AXES
            for low, high in [SENSORY_SCALES[key]]
        ],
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
async def list_deleted_tastings(
    session: SessionDep,
    user_id: UserDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TastingOut]:
    cutoff = utc_now() - datetime.timedelta(days=30)
    rows = list(
        await session.scalars(
            linked_tastings_query(user_id)
            .where(TastingSession.deleted_at >= cutoff)
            .order_by(TastingSession.deleted_at.desc(), TastingSession.id.desc())
            .offset(offset)
            .limit(limit)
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
    payload: TastingCreate,
    session: SessionDep,
    user_id: UserDep,
    idempotency_key: IdempotencyKey = None,
) -> TastingOut:
    await lock_user_writes(session, user_id)
    receipt = Creation(user_id, "tasting", idempotency_key, payload)
    if existing := await receipt.existing(session):
        stored = await session.scalar(
            select(TastingSession).where(
                TastingSession.id == existing, *tasting_conditions(user_id)
            )
        )
        if stored is None:
            raise NotFoundError("이전에 저장된 시음 기록이 삭제되었습니다")
        return (await _enrich_tastings(session, user_id, [stored]))[0]

    bottle: Bottle | None = None
    sku_id = payload.sku_id
    product_id = payload.product_id
    if payload.bottle_id is None and payload.bottle_remaining_ml is not None:
        raise ValidationFailedError("남은 양은 병을 고른 시음에만 적을 수 있습니다")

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
                bottle_remaining_ml=payload.bottle_remaining_ml,
            ),
        )
    except (BottleTransitionError, InsufficientRemainingError, InvalidRatingError) as error:
        raise ConflictError(str(error)) from error
    receipt.remember(session, record.id)
    await session.commit()
    enriched = await _enrich_tastings(session, user_id, [record])
    return enriched[0]


async def _tasting_for_edit(
    session: SessionDep,
    user_id: uuid.UUID,
    tasting_id: uuid.UUID,
    if_unmodified_since: datetime.datetime | None,
) -> TastingSession:
    await lock_user_writes(session, user_id)
    record = await session.scalar(
        linked_tastings_query(user_id)
        .where(TastingSession.id == tasting_id, TastingSession.deleted_at.is_(None))
        .with_for_update(of=TastingSession)
        .execution_options(populate_existing=True)
    )
    if record is None:
        raise NotFoundError("시음 기록을 찾을 수 없습니다")
    check_version(record.updated_at, if_unmodified_since)
    return record


async def _apply_tasting_edit(
    session: SessionDep,
    record: TastingSession,
    payload: TastingUpdate,
    *,
    action: str,
) -> TastingOut:
    """시음 정보만 정정한다. 현재 병 상태와 잔량, 첨부는 별도 동작에서만 바꾼다."""
    data = payload.model_dump(exclude_unset=True, exclude={"if_unmodified_since"})
    if "tasted_on" in data and data["tasted_on"] is None:
        raise ValidationFailedError("시음 날짜는 비울 수 없습니다")
    if record.bottle_id and data.keys() & {"tasted_on", "poured_ml"}:
        bottle = await _get_bottle(session, record.user_id, record.bottle_id, for_update=True)
        when = data.get("tasted_on", record.tasted_on)
        if when != record.tasted_on and (
            (bottle.opened_on is not None and when < bottle.opened_on)
            or (bottle.finished_on is not None and when > bottle.finished_on)
        ):
            raise ConflictError("시음일은 해당 병의 개봉일과 종료일 사이여야 합니다")
        poured = data.get("poured_ml")
        if (
            poured is not None
            and poured != record.poured_ml
            and poured > bottle.purchase.sku.volume_ml
        ):
            raise ValidationFailedError("따른 양이 해당 병의 용량보다 클 수 없습니다")
    if "flavor_tags" in data:
        data["flavor_tags"] = list(
            dict.fromkeys(t.strip() for t in data["flavor_tags"] or [] if t.strip())
        )[:20]
    diff = changes({key: getattr(record, key) for key in data}, data)
    for key, value in data.items():
        setattr(record, key, value)
    if diff:
        log_event(
            session,
            user_id=record.user_id,
            entity=record.__tablename__,
            entity_id=record.id,
            action=action,
            detail=diff,
        )
    await session.commit()
    await session.refresh(record)
    enriched = await _enrich_tastings(session, record.user_id, [record])
    return enriched[0]


@tastings_router.patch("/{tasting_id}", response_model=TastingOut, summary="시음 수정")
async def update_tasting(
    tasting_id: uuid.UUID, payload: TastingUpdate, session: SessionDep, user_id: UserDep
) -> TastingOut:
    record = await _tasting_for_edit(session, user_id, tasting_id, payload.if_unmodified_since)
    return await _apply_tasting_edit(session, record, payload, action="update")


@tastings_router.get(
    "/{tasting_id}/history",
    summary="시음 변경 이력",
    response_model=list[HistoryEventOut],
    response_model_exclude_unset=True,
)
async def get_tasting_history(
    tasting_id: uuid.UUID,
    session: SessionDep,
    user_id: UserDep,
    response: Response,
    detailed: bool = False,
) -> list[dict[str, Any]]:
    cutoff = utc_now() - datetime.timedelta(days=30)
    record = await session.scalar(
        linked_tastings_query(user_id).where(
            TastingSession.id == tasting_id,
            or_(TastingSession.deleted_at.is_(None), TastingSession.deleted_at >= cutoff),
        )
    )
    if record is None:
        raise NotFoundError("시음 기록을 찾을 수 없습니다")
    response.headers["Cache-Control"] = "private, no-store"
    return await entity_history(session, record, detailed=detailed)


@tastings_router.post(
    "/{tasting_id}/history/{event_id}/revert",
    response_model=TastingOut,
    summary="마지막 시음 정정 되돌리기",
)
async def revert_tasting_edit(
    tasting_id: uuid.UUID,
    event_id: uuid.UUID,
    payload: RevertTastingRequest,
    session: SessionDep,
    user_id: UserDep,
) -> TastingOut:
    record = await _tasting_for_edit(session, user_id, tasting_id, payload.if_unmodified_since)
    previous = await previous_tasting_fields(
        session,
        record,
        event_id,
        editable_fields=set(TastingUpdate.model_fields) - {"if_unmodified_since"},
    )
    try:
        edit = TastingUpdate.model_validate(previous)
    except ValidationError as error:
        raise ConflictError("이전 기록의 형식이 달라 자동으로 되돌릴 수 없습니다") from error
    return await _apply_tasting_edit(session, record, edit, action="revert")


@tastings_router.delete(
    "/{tasting_id}", status_code=status.HTTP_204_NO_CONTENT, summary="시음 삭제"
)
async def delete_tasting(
    tasting_id: uuid.UUID,
    session: SessionDep,
    user_id: UserDep,
    if_unmodified_since: Annotated[AwareDatetime | None, Query()] = None,
) -> None:
    record = await _tasting_for_edit(session, user_id, tasting_id, if_unmodified_since)
    set_deletion(session, record, utc_now())
    await session.commit()


@tastings_router.post("/{tasting_id}/restore", response_model=TastingOut, summary="삭제 시음 복구")
async def restore_tasting(
    tasting_id: uuid.UUID,
    session: SessionDep,
    user_id: UserDep,
    if_unmodified_since: Annotated[AwareDatetime | None, Query()] = None,
) -> TastingOut:
    await lock_user_writes(session, user_id)
    cutoff = utc_now() - datetime.timedelta(days=30)
    record = await session.scalar(
        linked_tastings_query(user_id)
        .where(TastingSession.id == tasting_id, TastingSession.deleted_at >= cutoff)
        .with_for_update(of=TastingSession)
    )
    if record is None:
        raise NotFoundError("복구할 수 있는 시음 기록을 찾을 수 없습니다")
    check_version(record.updated_at, if_unmodified_since)
    if record.bottle_id is not None:
        bottle = await _get_bottle(session, user_id, record.bottle_id, for_update=True)
        if not can_restore_tasting(record, bottle):
            raise ConflictError("삭제 이후 병 상태가 바뀌었습니다. 시음일과 병 상태를 확인하세요")
    set_deletion(session, record, None)
    await session.commit()
    await session.refresh(record)
    enriched = await _enrich_tastings(session, user_id, [record])
    return enriched[0]
