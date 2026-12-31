"""통계·인사이트·향미 프로필 라우터 (v2.0)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from sooljang.api.deps import SessionDep, UserDep
from sooljang.api.errors import ValidationFailedError
from sooljang.api.schemas.stats import (
    CategoryStatOut,
    FlavorProfileOut,
    PeriodInsightsOut,
    PivotCellOut,
    PivotRequest,
    RankingEntryOut,
    RankingsOut,
    RebuyCandidateOut,
    StatsSummaryOut,
    StoryOut,
    TimeSeriesPointOut,
)
from sooljang.application.stats import (
    DEFAULT_RANKING_LIMIT,
    CategoryStat,
    PivotCell,
    PivotFilters,
    RankingEntry,
    Rankings,
    StatsSummary,
    TimeSeriesPoint,
    get_category_rollup,
    get_flavor_profile,
    get_period_insights,
    get_pivot,
    get_rankings,
    get_rebuy_candidates,
    get_summary,
    get_timeseries,
)
from sooljang.application.story import get_story

router = APIRouter(prefix="/stats", tags=["stats"])


def _validate_period(date_from: date | None, date_to: date | None) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ValidationFailedError("시작일은 종료일보다 늦을 수 없습니다")


def _entry_out(entry: RankingEntry) -> RankingEntryOut:
    return RankingEntryOut(
        product_id=entry.product_id, product_name=entry.product_name, value=entry.value
    )


def _rankings_out(rankings: Rankings) -> RankingsOut:
    return RankingsOut(
        by_bottle_price=[_entry_out(e) for e in rankings.by_bottle_price],
        by_total_spend=[_entry_out(e) for e in rankings.by_total_spend],
        by_price_per_100ml=[_entry_out(e) for e in rankings.by_price_per_100ml],
        by_personal_rating=[_entry_out(e) for e in rankings.by_personal_rating],
        by_value_for_money=[_entry_out(e) for e in rankings.by_value_for_money],
    )


def _category_out(stat: CategoryStat) -> CategoryStatOut:
    return CategoryStatOut.model_validate(stat, from_attributes=True)


def _summary_out(summary: StatsSummary) -> StatsSummaryOut:
    return StatsSummaryOut.model_validate(summary, from_attributes=True)


def _pivot_cell_out(cell: PivotCell) -> PivotCellOut:
    return PivotCellOut.model_validate(cell, from_attributes=True)


def _timeseries_point_out(point: TimeSeriesPoint) -> TimeSeriesPointOut:
    return TimeSeriesPointOut.model_validate(point, from_attributes=True)


@router.get("/rankings", response_model=RankingsOut, summary="랭킹 5종")
async def list_rankings(
    session: SessionDep,
    user_id: UserDep,
    limit: Annotated[int, Query(ge=1, le=50)] = DEFAULT_RANKING_LIMIT,
) -> RankingsOut:
    return _rankings_out(await get_rankings(session, user_id=user_id, limit=limit))


@router.get("/by-category", response_model=list[CategoryStatOut], summary="주종별 집계")
async def list_by_category(
    session: SessionDep,
    user_id: UserDep,
    include_children: bool = False,
    date_from: Annotated[date | None, Query(description="구매일 시작 (당일 포함)")] = None,
    date_to: Annotated[date | None, Query(description="구매일 종료 (당일 포함)")] = None,
) -> list[CategoryStatOut]:
    _validate_period(date_from, date_to)
    stats = await get_category_rollup(
        session,
        user_id=user_id,
        include_children=include_children,
        date_from=date_from,
        date_to=date_to,
    )
    return [_category_out(stat) for stat in stats]


@router.get("/summary", response_model=StatsSummaryOut, summary="전체 합계")
async def get_summary_route(session: SessionDep, user_id: UserDep) -> StatsSummaryOut:
    return _summary_out(await get_summary(session, user_id=user_id))


@router.post("/pivot", response_model=list[PivotCellOut], summary="커스텀 피벗")
async def pivot(payload: PivotRequest, session: SessionDep, user_id: UserDep) -> list[PivotCellOut]:
    _validate_period(payload.purchased_on_min, payload.purchased_on_max)
    cells = await get_pivot(
        session,
        user_id=user_id,
        row_dimension=payload.row_dimension,
        column_dimension=payload.column_dimension,
        metric=payload.metric,
        filters=PivotFilters(
            category_id=payload.category_id,
            vendor_id=payload.vendor_id,
            purchased_on_min=payload.purchased_on_min,
            purchased_on_max=payload.purchased_on_max,
        ),
    )
    return [_pivot_cell_out(cell) for cell in cells]


@router.get("/timeseries", response_model=list[TimeSeriesPointOut], summary="월별 지출·음용 추이")
async def timeseries(
    session: SessionDep,
    user_id: UserDep,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[TimeSeriesPointOut]:
    _validate_period(date_from, date_to)
    points = await get_timeseries(session, user_id=user_id, date_from=date_from, date_to=date_to)
    return [_timeseries_point_out(point) for point in points]


@router.get("/flavors", response_model=FlavorProfileOut, summary="내 취향 향미·감각 프로필")
async def flavor_profile(session: SessionDep, user_id: UserDep) -> FlavorProfileOut:
    data = await get_flavor_profile(session, user_id=user_id)
    return FlavorProfileOut(**data)


@router.get(
    "/story", response_model=StoryOut, summary="기록에서 고른 취향·돈값·지금 마실 술과 그 근거"
)
async def story(session: SessionDep, user_id: UserDep) -> StoryOut:
    return StoryOut.model_validate(await get_story(session, user_id=user_id))


@router.get("/insights", response_model=PeriodInsightsOut, summary="기간별 인사이트 대시보드")
async def period_insights(
    session: SessionDep,
    user_id: UserDep,
    date_from: date | None = None,
    date_to: date | None = None,
) -> PeriodInsightsOut:
    _validate_period(date_from, date_to)
    data = await get_period_insights(session, user_id=user_id, date_from=date_from, date_to=date_to)
    data["monthly_series"] = [_timeseries_point_out(p) for p in data["monthly_series"]]
    return PeriodInsightsOut(**data)


@router.get(
    "/rebuy-candidates",
    response_model=list[RebuyCandidateOut],
    summary="재구매 추천 후보 (평점 8점 이상 · 재고 0 · 다 마신 이력 있음)",
)
async def rebuy_candidates(
    session: SessionDep,
    user_id: UserDep,
    limit: Annotated[int, Query(ge=1, le=30)] = 8,
) -> list[RebuyCandidateOut]:
    rows = await get_rebuy_candidates(session, user_id=user_id, limit=limit)
    return [RebuyCandidateOut(**row) for row in rows]
