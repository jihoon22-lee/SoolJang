"""병 상태 전이와 시음 세션 서비스 (v2.0: 10점 평점, 비보유 시음, 향미·감각)."""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, selectinload

from sooljang.application.history import add_record, changes, log_event
from sooljang.clock import local_today
from sooljang.domain.metrics import quantize_rating
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
)

OPEN_STATUSES = frozenset({BottleStatus.OPEN})


class BottleTransitionError(Exception):
    """허용되지 않는 상태 전이."""


class BottleInputError(BottleTransitionError):
    """잘못된 입력(날짜 순서·잔량 범위)."""


class InsufficientRemainingError(Exception):
    """잔량보다 많이 따르려 했다."""

    def __init__(self, remaining_ml: int, requested_ml: int) -> None:
        super().__init__(
            f"잔량이 부족합니다. 남은 양 {remaining_ml}ml, 따르려는 양 {requested_ml}ml"
        )
        self.remaining_ml = remaining_ml
        self.requested_ml = requested_ml


class InvalidRatingError(ValueError):
    """평점이 척도(0~10 정수)를 벗어났다."""


def validate_rating(rating: int | None) -> int | None:
    if rating is None:
        return None
    if not isinstance(rating, int) or isinstance(rating, bool) or not 0 <= rating <= 10:
        raise InvalidRatingError("평점은 0 이상 10 이하의 정수여야 합니다")
    return rating


def _state(bottle: Bottle) -> dict[str, Any]:
    return {
        "status": bottle.status,
        "opened_on": bottle.opened_on,
        "finished_on": bottle.finished_on,
        "remaining_ml": bottle.remaining_ml,
        "storage_location_id": bottle.storage_location_id,
    }


def _log_transition(
    session: AsyncSession, bottle: Bottle, action: str, before: dict[str, Any], **extra: Any
) -> None:
    log_event(
        session,
        user_id=bottle.user_id,
        entity="bottle",
        entity_id=bottle.id,
        action=action,
        detail={**changes(before, _state(bottle)), **extra},
    )


def live_bottles_query(
    user_id: uuid.UUID, *, include_deleted: bool = False
) -> Select[tuple[Bottle]]:
    stmt = (
        select(Bottle)
        .join(Purchase, Purchase.id == Bottle.purchase_id)
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .options(
            selectinload(Bottle.storage_location),
            # 기존 JOIN에서 실제 병의 규격을 함께 읽어 목록에서 규격별 추가 조회를 피한다.
            contains_eager(Bottle.purchase)
            .load_only(Purchase.id, Purchase.sku_id)
            .contains_eager(Purchase.sku)
            .load_only(Sku.id, Sku.product_id, Sku.volume_ml),
            contains_eager(Bottle.purchase).lazyload(Purchase.vendor),
        )
        .where(
            Bottle.user_id == user_id,
            Purchase.user_id == user_id,
            Sku.user_id == user_id,
            Sku.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if not include_deleted:
        stmt = stmt.where(Bottle.deleted_at.is_(None), Purchase.deleted_at.is_(None))
    return stmt


async def load_bottle_for_write(
    session: AsyncSession, *, user_id: uuid.UUID, bottle_id: uuid.UUID
) -> Bottle | None:
    return await session.scalar(
        live_bottles_query(user_id)
        .where(Bottle.id == bottle_id)
        .with_for_update(of=Bottle)
        .execution_options(populate_existing=True)
    )


async def _bottle_volume_ml(session: AsyncSession, bottle: Bottle) -> int:
    # 온라인 경로는 live_bottles_query에서 읽은 구매와 규격을 그대로 사용한다.
    purchase = await session.get(Purchase, bottle.purchase_id)
    sku = await session.get(Sku, purchase.sku_id) if purchase is not None else None
    if sku is None:
        raise BottleInputError("병의 구매 규격을 확인할 수 없습니다")
    return sku.volume_ml


async def _tasting_span(
    session: AsyncSession, bottle: Bottle
) -> tuple[datetime.date | None, datetime.date | None]:
    """이 병에 남아 있는 시음 기록의 첫날과 마지막 날."""
    first, latest = (
        await session.execute(
            select(func.min(TastingSession.tasted_on), func.max(TastingSession.tasted_on)).where(
                TastingSession.user_id == bottle.user_id,
                TastingSession.bottle_id == bottle.id,
                TastingSession.deleted_at.is_(None),
            )
        )
    ).one()
    return first, latest


async def _check_end_date(session: AsyncSession, bottle: Bottle, when: datetime.date) -> None:
    _, latest = await _tasting_span(session, bottle)
    if latest is not None and when < latest:
        raise BottleInputError("소진·증여·판매일이 마지막 시음일보다 앞설 수 없습니다")


async def open_bottle(
    session: AsyncSession,
    bottle: Bottle,
    *,
    opened_on: datetime.date | None = None,
    remaining_ml: int | None = None,
    log: bool = True,
) -> Bottle:
    if bottle.status != BottleStatus.UNOPENED:
        raise BottleTransitionError(f"미개봉 병만 개봉할 수 있습니다 (현재 상태: {bottle.status})")

    volume = await _bottle_volume_ml(session, bottle)
    if remaining_ml is not None:
        if remaining_ml <= 0:
            raise BottleInputError("개봉 잔량은 0보다 커야 합니다. 비었다면 소진으로 기록하세요")
        if remaining_ml > volume:
            raise BottleInputError(f"잔량이 병 용량({volume}ml)보다 클 수 없습니다")

    before = _state(bottle)
    bottle.status = BottleStatus.OPEN
    bottle.opened_on = opened_on or local_today()
    bottle.remaining_ml = remaining_ml if remaining_ml is not None else volume
    if log:
        _log_transition(session, bottle, "open", before)
    await session.flush()
    return bottle


async def finish_bottle(
    session: AsyncSession, bottle: Bottle, *, finished_on: datetime.date | None = None
) -> Bottle:
    if bottle.status in {BottleStatus.GIFTED, BottleStatus.SOLD}:
        raise BottleTransitionError(
            f"이미 내보낸 병은 소진할 수 없습니다 (현재 상태: {bottle.status})"
        )
    if bottle.status == BottleStatus.FINISHED:
        raise BottleTransitionError("이미 소진한 병입니다")

    before = _state(bottle)
    when = finished_on or local_today()
    if bottle.opened_on is not None and when < bottle.opened_on:
        raise BottleInputError("소진일이 개봉일보다 앞설 수 없습니다")
    await _check_end_date(session, bottle, when)
    if bottle.status == BottleStatus.UNOPENED:
        # 이미 열려 있던 병은 연 날을 모르는 채로 둔다. 비운 날로 채우면 하루 만에 비운 병이 된다.
        bottle.opened_on = when
    bottle.status = BottleStatus.FINISHED
    bottle.finished_on = when
    bottle.remaining_ml = 0
    _log_transition(session, bottle, "finish", before)
    await session.flush()
    return bottle


async def hand_over_bottle(
    session: AsyncSession,
    bottle: Bottle,
    *,
    status: BottleStatus,
    note: str | None = None,
    on: datetime.date | None = None,
) -> Bottle:
    if status not in {BottleStatus.GIFTED, BottleStatus.SOLD}:
        raise BottleTransitionError("증여 또는 판매 상태만 지정할 수 있습니다")
    if bottle.status == BottleStatus.FINISHED:
        raise BottleTransitionError("이미 소진한 병은 넘길 수 없습니다")
    if bottle.status in {BottleStatus.GIFTED, BottleStatus.SOLD}:
        raise BottleTransitionError("이미 내보낸 병입니다")

    when = on or local_today()
    if bottle.opened_on is not None and when < bottle.opened_on:
        raise BottleInputError("증여·판매일이 개봉일보다 앞설 수 없습니다")
    await _check_end_date(session, bottle, when)

    before = _state(bottle)
    bottle.status = status
    bottle.finished_on = when
    if note:
        bottle.note = f"{bottle.note}\n{note}" if bottle.note else note
    action = "gift" if status == BottleStatus.GIFTED else "sell"
    _log_transition(session, bottle, action, before, **({"note": note} if note else {}))
    await session.flush()
    return bottle


async def reopen_bottle(session: AsyncSession, bottle: Bottle) -> Bottle:
    if bottle.status == BottleStatus.UNOPENED:
        raise BottleTransitionError("미개봉 병은 되돌릴 상태가 없습니다")
    if bottle.status == BottleStatus.OPEN:
        raise BottleTransitionError("이미 개봉된 병입니다")

    before = _state(bottle)
    bottle.status = BottleStatus.OPEN
    bottle.finished_on = None
    if bottle.remaining_ml == 0:
        bottle.remaining_ml = None
    _log_transition(session, bottle, "reopen", before)
    await session.flush()
    return bottle


async def set_remaining(
    session: AsyncSession, bottle: Bottle, *, remaining_ml: int, on: datetime.date | None = None
) -> Bottle:
    if bottle.status != BottleStatus.OPEN:
        raise BottleTransitionError(
            f"개봉한 병만 잔량을 조정할 수 있습니다 (현재 상태: {bottle.status})"
        )
    if remaining_ml < 0:
        raise BottleInputError("잔량은 0 이상이어야 합니다")
    volume = await _bottle_volume_ml(session, bottle)
    if remaining_ml > volume:
        raise BottleInputError(f"잔량이 병 용량({volume}ml)보다 클 수 없습니다")
    if remaining_ml == 0:
        return await finish_bottle(session, bottle, finished_on=on)
    before = _state(bottle)
    bottle.remaining_ml = remaining_ml
    _log_transition(session, bottle, "set_remaining", before)
    await session.flush()
    return bottle


async def set_opened_on(
    session: AsyncSession, bottle: Bottle, *, opened_on: datetime.date | None
) -> Bottle:
    """열린 병의 연 날을 적거나 고친다. 모르면 비운다."""
    if bottle.status != BottleStatus.OPEN:
        raise BottleTransitionError(
            f"개봉한 병만 개봉일을 고칠 수 있습니다 (현재 상태: {bottle.status})"
        )
    if opened_on is not None:
        if opened_on > local_today():
            raise BottleInputError("개봉일은 오늘보다 늦을 수 없습니다")
        first, _ = await _tasting_span(session, bottle)
        if first is not None and opened_on > first:
            raise BottleInputError(
                f"{first.year}년 {first.month}월 {first.day}일에 마신 기록이 있습니다. "
                "개봉일은 그날이거나 그보다 앞서야 합니다"
            )
    before = _state(bottle)
    bottle.opened_on = opened_on
    if opened_on != before["opened_on"]:
        _log_transition(session, bottle, "update", before)
    await session.flush()
    return bottle


async def unopen_bottle(session: AsyncSession, bottle: Bottle) -> Bottle:
    if bottle.status != BottleStatus.OPEN:
        raise BottleTransitionError(
            f"개봉 상태만 미개봉으로 되돌릴 수 있습니다 (현재 상태: {bottle.status})"
        )
    before = _state(bottle)
    bottle.status = BottleStatus.UNOPENED
    bottle.opened_on = None
    bottle.remaining_ml = None
    _log_transition(session, bottle, "unopen", before)
    await session.flush()
    return bottle


@dataclass(frozen=True)
class TastingInput:
    tasted_on: datetime.date
    poured_ml: int | None = None
    rating: int | None = None
    nose: str | None = None
    palate: str | None = None
    finish: str | None = None
    note: str | None = None
    flavor_tags: list[str] = field(default_factory=list)
    sensory_profile: dict[str, int] | None = None
    place: str | None = None
    companions: str | None = None
    bottle_remaining_ml: int | None = None


async def _check_amounts(session: AsyncSession, bottle: Bottle, data: TastingInput) -> None:
    """마신 양과 남은 양이 병 용량, 이미 적힌 잔량과 맞는지 본다."""
    poured, left = data.poured_ml, data.bottle_remaining_ml
    if poured is None and not left:
        return
    # 소진 뒤 입력한 과거 시음도 실제 구매 규격의 한 병을 초과할 수 없다.
    capacity = await _bottle_volume_ml(session, bottle)
    if poured is not None and poured > capacity:
        raise BottleInputError(f"따른 양이 병 용량({capacity}ml)보다 클 수 없습니다")
    known = bottle.remaining_ml if bottle.status == BottleStatus.OPEN else None
    if left:
        # 잔량을 아는 병은 마신 만큼 빼면 된다. 두 값이 어긋나지 않게 모르던 병에만 적는다.
        if bottle.status != BottleStatus.OPEN or known is not None:
            raise BottleTransitionError("남은 양은 잔량을 모르는 개봉 병에만 적을 수 있습니다")
        if (poured or 0) + left > capacity:
            raise BottleInputError(f"마신 양과 남은 양의 합이 병 용량({capacity}ml)보다 많습니다")
    elif left is None and poured is not None and known is not None and poured > known:
        # 다 비웠다고 직접 적었다면 이전 잔량이 어림값이었던 것이므로 막지 않는다.
        raise InsufficientRemainingError(known, poured)


async def record_tasting(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    data: TastingInput,
    sku_id: uuid.UUID | None = None,
    bottle: Bottle | None = None,
    finish_if_empty: bool = True,
) -> TastingSession:
    """보유 병 또는 바/외식 비보유 제품에 시음을 기록한다."""
    validate_rating(data.rating)

    bottle_before = _state(bottle) if bottle is not None else None
    if bottle is not None:
        if bottle.status in {BottleStatus.GIFTED, BottleStatus.SOLD}:
            raise BottleTransitionError(
                f"내보낸 병은 시음을 기록할 수 없습니다 (현재 상태: {bottle.status})"
            )
        if bottle.finished_on is not None and data.tasted_on > bottle.finished_on:
            raise BottleInputError("시음일이 소진일보다 늦습니다. 병 상태를 먼저 확인하세요")
        await _check_amounts(session, bottle, data)
        if bottle.status == BottleStatus.UNOPENED:
            await open_bottle(session, bottle, opened_on=data.tasted_on, log=False)
        # 연 날을 모르는 병은 그대로 둔다. 시음일로 채우면 오래 열어 둔 병이 오늘 연 병이 된다.
        if bottle.opened_on is not None and data.tasted_on < bottle.opened_on:
            bottle.opened_on = data.tasted_on
        # 잔량이 미기록인 병이나 이미 소진된 병은 과거 시음 입력으로 잔량을 추정하지 않는다.
        left = data.bottle_remaining_ml
        if left is None and data.poured_ml is not None and bottle.remaining_ml is not None:
            left = bottle.remaining_ml - data.poured_ml
        if left is not None and bottle.status != BottleStatus.FINISHED:
            bottle.remaining_ml = left
            if left == 0 and (finish_if_empty or data.bottle_remaining_ml == 0):
                _, latest = await _tasting_span(session, bottle)
                bottle.status = BottleStatus.FINISHED
                bottle.finished_on = max(data.tasted_on, latest or data.tasted_on)

    clean_tags = list(dict.fromkeys(t.strip() for t in data.flavor_tags if t.strip()))[:20]
    record = TastingSession(
        user_id=user_id,
        product_id=product_id,
        sku_id=sku_id,
        bottle_id=bottle.id if bottle is not None else None,
        tasted_on=data.tasted_on,
        poured_ml=data.poured_ml,
        rating=data.rating,
        nose=data.nose,
        palate=data.palate,
        finish=data.finish,
        note=data.note,
        flavor_tags=clean_tags,
        sensory_profile=data.sensory_profile,
        place=data.place,
        companions=data.companions,
    )
    add_record(session, record)
    if bottle is not None and bottle_before is not None:
        _log_transition(
            session,
            bottle,
            "tasting",
            bottle_before,
            tasted_on=data.tasted_on,
            **({"poured_ml": data.poured_ml} if data.poured_ml is not None else {}),
        )
    await session.flush()
    return record


def linked_tastings_query(user_id: uuid.UUID) -> Select[tuple[TastingSession]]:
    """휴지통과 복구가 같은 생존 조건을 쓴다. 병 없는 바 시음과 규격만 있는 시음도 유효하다."""
    return (
        select(TastingSession)
        .join(Product, Product.id == TastingSession.product_id)
        .outerjoin(Sku, Sku.id == TastingSession.sku_id)
        .outerjoin(Bottle, Bottle.id == TastingSession.bottle_id)
        .outerjoin(Purchase, Purchase.id == Bottle.purchase_id)
        .where(
            TastingSession.user_id == user_id,
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
            or_(
                TastingSession.sku_id.is_(None),
                and_(
                    Sku.user_id == user_id,
                    Sku.product_id == Product.id,
                    Sku.deleted_at.is_(None),
                ),
            ),
            or_(
                TastingSession.bottle_id.is_(None),
                and_(
                    Bottle.user_id == user_id,
                    Bottle.deleted_at.is_(None),
                    Purchase.user_id == user_id,
                    Purchase.deleted_at.is_(None),
                    Purchase.sku_id == Sku.id,
                ),
            ),
        )
    )


@dataclass(frozen=True)
class TastingSummary:
    session_count: int
    rated_count: int
    average_rating: Decimal | None
    first_rating: int | None
    latest_rating: int | None
    total_poured_ml: int
    first_tasted_on: datetime.date | None
    latest_tasted_on: datetime.date | None

    @property
    def rating_change(self) -> int | None:
        if self.first_rating is None or self.latest_rating is None:
            return None
        return self.latest_rating - self.first_rating


def _live_tasting_conditions(user_id: uuid.UUID) -> list[Any]:
    live_products = select(Product.id).where(
        Product.user_id == user_id, Product.deleted_at.is_(None)
    )
    return [
        TastingSession.user_id == user_id,
        TastingSession.deleted_at.is_(None),
        TastingSession.product_id.in_(live_products),
    ]


def tasting_conditions(
    user_id: uuid.UUID,
    *,
    product_id: uuid.UUID | None = None,
    sku_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    tasted_on_min: datetime.date | None = None,
    tasted_on_max: datetime.date | None = None,
) -> list[Any]:
    from sooljang.api.errors import ValidationFailedError

    if tasted_on_min and tasted_on_max and tasted_on_min > tasted_on_max:
        raise ValidationFailedError("시음 시작일은 종료일보다 늦을 수 없습니다")
    filters = _live_tasting_conditions(user_id)
    if product_id is not None:
        filters.append(TastingSession.product_id == product_id)
    if sku_id is not None:
        filters.append(TastingSession.sku_id == sku_id)
    if bottle_id is not None:
        filters.append(TastingSession.bottle_id == bottle_id)
    if tasted_on_min is not None:
        filters.append(TastingSession.tasted_on >= tasted_on_min)
    if tasted_on_max is not None:
        filters.append(TastingSession.tasted_on <= tasted_on_max)
    return filters


async def summarize_tastings(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    sku_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    tasted_on_min: datetime.date | None = None,
    tasted_on_max: datetime.date | None = None,
) -> TastingSummary:
    filters = tasting_conditions(
        user_id,
        product_id=product_id,
        sku_id=sku_id,
        bottle_id=bottle_id,
        tasted_on_min=tasted_on_min,
        tasted_on_max=tasted_on_max,
    )
    aggregate = (
        await session.execute(
            select(
                func.count(TastingSession.id),
                func.count(TastingSession.rating),
                func.avg(TastingSession.rating),
                func.coalesce(func.sum(TastingSession.poured_ml), 0),
                func.min(TastingSession.tasted_on),
                func.max(TastingSession.tasted_on),
            ).where(*filters)
        )
    ).one()

    session_count, rated_count, average, total_poured, first_on, latest_on = aggregate
    rated_filters = [*filters, TastingSession.rating.is_not(None)]
    first_rating = await session.scalar(
        select(TastingSession.rating)
        .where(*rated_filters)
        .order_by(TastingSession.tasted_on.asc(), TastingSession.id.asc())
        .limit(1)
    )
    latest_rating = await session.scalar(
        select(TastingSession.rating)
        .where(*rated_filters)
        .order_by(TastingSession.tasted_on.desc(), TastingSession.id.desc())
        .limit(1)
    )

    return TastingSummary(
        session_count=int(session_count or 0),
        rated_count=int(rated_count or 0),
        average_rating=(quantize_rating(Decimal(str(average))) if average is not None else None),
        first_rating=first_rating,
        latest_rating=latest_rating,
        total_poured_ml=int(total_poured or 0),
        first_tasted_on=first_on,
        latest_tasted_on=latest_on,
    )


async def list_tastings(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    sku_id: uuid.UUID | None = None,
    bottle_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    tasted_on_min: datetime.date | None = None,
    tasted_on_max: datetime.date | None = None,
    limit: int = 50,
    before: tuple[datetime.date, uuid.UUID] | None = None,
) -> list[TastingSession]:
    filters = tasting_conditions(
        user_id,
        product_id=product_id,
        sku_id=sku_id,
        bottle_id=bottle_id,
        tasted_on_min=tasted_on_min,
        tasted_on_max=tasted_on_max,
    )
    if before is not None:
        tasted_on, tasting_id = before
        filters.append(
            or_(
                TastingSession.tasted_on < tasted_on,
                and_(TastingSession.tasted_on == tasted_on, TastingSession.id < tasting_id),
            )
        )
    result = await session.scalars(
        select(TastingSession)
        .where(*filters)
        .order_by(TastingSession.tasted_on.desc(), TastingSession.id.desc())
        .limit(limit)
    )
    return list(result)
