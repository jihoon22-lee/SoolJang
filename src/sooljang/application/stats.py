"""통계·인사이트·향미 프로필 집계 서비스 (v2.0)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.categories import descendant_ids_query
from sooljang.domain.flavor_taxonomy import SENSORY_AXES
from sooljang.domain.metrics import (
    ML_PER_UNIT,
    compute_value_for_money,
    quantize_money,
    quantize_rating,
    quantize_ratio,
)
from sooljang.infrastructure.database.metrics_sql import purchase_stats_rows_query
from sooljang.infrastructure.database.models import Product, Purchase, TastingSession
from sooljang.infrastructure.database.stats_sql import (
    missing_records_query,
    monthly_query,
    pivot_totals_query,
    rankings_query,
    rebuy_query,
    totals_query,
)

DEFAULT_RANKING_LIMIT = 10
UNCATEGORIZED_LABEL = "주종 미지정"
UNKNOWN_LABEL = "미상"

GroupDimension = Literal["category", "vendor", "country", "vintage_decade"]
PivotMetric = Literal[
    "bottle_count",
    "list_total",
    "paid_total",
    "avg_price_per_100ml",
    "avg_rating",
    "discount_rate",
    "value_for_money",
]


@dataclass(frozen=True, slots=True)
class RankingEntry:
    product_id: uuid.UUID
    product_name: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class Rankings:
    by_bottle_price: list[RankingEntry]
    by_total_spend: list[RankingEntry]
    by_price_per_100ml: list[RankingEntry]
    by_personal_rating: list[RankingEntry]
    by_value_for_money: list[RankingEntry]


@dataclass(frozen=True, slots=True)
class CategoryStat:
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


@dataclass(frozen=True, slots=True)
class StatsSummary:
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


@dataclass(frozen=True, slots=True)
class PivotCell:
    row_key: str | None
    row_label: str
    column_key: str | None
    column_label: str
    value: Decimal | None
    bottle_count: int


@dataclass(frozen=True, slots=True)
class PivotFilters:
    category_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    purchased_on_min: date | None = None
    purchased_on_max: date | None = None


@dataclass(frozen=True, slots=True)
class TimeSeriesPoint:
    month: str
    bottle_count: int
    paid_total: Decimal | None
    tasting_count: int = 0
    poured_ml: int = 0


def _money(value: Any) -> Decimal | None:
    return None if value is None else quantize_money(Decimal(str(value)))


def _sum_decimal(values: Iterable[Any]) -> Decimal | None:
    total = Decimal(0)
    found = False
    for value in values:
        if value is None:
            continue
        found = True
        total += Decimal(str(value))
    return total if found else None


def _ratio(value: Decimal | None) -> Decimal | None:
    return None if value is None else quantize_ratio(value)


def _price_per_100ml(row: Any) -> Decimal | None:
    if row.paid_total is None or not row.paid_volume:
        return None
    return quantize_money(row.paid_total * ML_PER_UNIT / row.paid_volume)


def _discount(row: Any) -> Decimal | None:
    if not row.discount_list_total or row.discount_paid_total is None:
        return None
    return quantize_ratio(Decimal(1) - row.discount_paid_total / row.discount_list_total)


async def get_rankings(
    session: AsyncSession, *, user_id: uuid.UUID, limit: int = DEFAULT_RANKING_LIMIT
) -> Rankings:
    groups: dict[str, list[RankingEntry]] = defaultdict(list)
    for row in await session.execute(rankings_query(user_id, limit=limit)):
        if row.kind == "personal_rating":
            value = quantize_rating(row.value)
        elif row.kind == "value_for_money":
            value = quantize_ratio(row.value)
        else:
            value = quantize_money(row.value)
        groups[row.kind].append(RankingEntry(row.product_id, row.product_name, value))
    return Rankings(
        by_bottle_price=groups["avg_paid_price"],
        by_total_spend=groups["paid_total"],
        by_price_per_100ml=groups["price_per_100ml"],
        by_personal_rating=groups["personal_rating"],
        by_value_for_money=groups["value_for_money"],
    )


async def get_category_rollup(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    include_children: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[CategoryStat]:
    """기간 필터가 있으면 그 기간에 구매한 병만 현재 상태와 원가 집계에 반영한다."""
    stmt = totals_query(
        user_id,
        by_category=True,
        include_children=include_children,
        date_from=date_from,
        date_to=date_to,
    )
    stats = [
        CategoryStat(
            category_id=row.category_id,
            name=row.category_name or UNCATEGORIZED_LABEL,
            product_count=row.product_count,
            in_stock_count=int(row.in_stock or 0),
            unopened_count=int(row.unopened or 0),
            opened_count=int(row.open or 0),
            consumed_count=int(row.finished or 0),
            gifted_count=int(row.gifted or 0),
            sold_count=int(row.sold or 0),
            parent_category_id=row.parent_id,
            inventory_value_at_cost=_money(row.inventory_value_at_cost),
            bottle_count=int(row.purchased_count or 0),
            total_spend=_money(row.paid_total),
            avg_abv=_ratio(row.avg_abv),
            avg_rating=_ratio(row.avg_rating),
            avg_price_per_100ml=_price_per_100ml(row),
            discount_rate=_discount(row),
        )
        for row in await session.execute(stmt)
    ]
    stats.sort(key=lambda stat: (-stat.in_stock_count, stat.name, str(stat.category_id)))
    return stats


async def get_summary(session: AsyncSession, *, user_id: uuid.UUID) -> StatsSummary:
    row = (await session.execute(totals_query(user_id))).one()
    return StatsSummary(
        purchased_count=int(row.purchased_count or 0),
        consumed_count=int(row.finished or 0),
        in_stock_count=int(row.in_stock or 0),
        unopened_count=int(row.unopened or 0),
        opened_count=int(row.open or 0),
        total_volume_ml=int(row.total_volume_ml or 0),
        list_total=_money(row.list_total),
        paid_total=_money(row.paid_total),
        avg_list_price=_money(row.list_total / row.priced_quantity)
        if row.priced_quantity
        else None,
        avg_paid_price=_money(row.paid_total / row.paid_quantity) if row.paid_quantity else None,
        avg_price_per_100ml=_price_per_100ml(row),
        discount_rate=_discount(row),
        avg_personal_rating=_ratio(row.avg_rating),
        vendor_count=row.vendor_count,
        inventory_value_at_cost=_money(row.inventory_value_at_cost),
    )


def _dimension(row: Any, dimension: GroupDimension | None) -> tuple[str | None, str]:
    if dimension is None:
        return None, ""
    if dimension == "category":
        if row.category_id is None:
            return None, UNCATEGORIZED_LABEL
        return str(row.category_id), row.category_name
    if dimension == "vendor":
        if row.vendor_id is None:
            return None, UNKNOWN_LABEL
        return str(row.vendor_id), row.vendor_name or UNKNOWN_LABEL
    if dimension == "country":
        return row.country, row.country or UNKNOWN_LABEL
    if row.vintage_decade is None:
        return None, UNKNOWN_LABEL
    return str(row.vintage_decade), f"{row.vintage_decade}년대"


def _compute_pivot_metric(metric: PivotMetric, row: Any) -> Decimal | None:
    if metric == "bottle_count":
        return Decimal(row.quantity)
    if metric == "list_total":
        return _money(row.list_total)
    if metric == "paid_total":
        return _money(row.paid_total)
    if metric == "avg_price_per_100ml":
        return _price_per_100ml(row)
    if metric == "discount_rate":
        return _discount(row)
    rating = quantize_rating(row.rating_sum / row.rating_count) if row.rating_count else None
    if metric == "avg_rating":
        return rating
    return compute_value_for_money(rating, _price_per_100ml(row))


async def get_pivot(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    row_dimension: GroupDimension,
    column_dimension: GroupDimension | None,
    metric: PivotMetric,
    filters: PivotFilters | None = None,
) -> list[PivotCell]:
    filters = filters or PivotFilters()
    purchases = purchase_stats_rows_query(
        user_id, include_rating=metric in ("avg_rating", "value_for_money")
    )
    if filters.category_id is not None:
        purchases = purchases.where(
            Product.category_id.in_(descendant_ids_query(filters.category_id))
        )
    if filters.vendor_id is not None:
        purchases = purchases.where(Purchase.vendor_id == filters.vendor_id)
    if filters.purchased_on_min is not None:
        purchases = purchases.where(Purchase.purchased_on >= filters.purchased_on_min)
    if filters.purchased_on_max is not None:
        purchases = purchases.where(Purchase.purchased_on <= filters.purchased_on_max)
    dimensions = {d for d in (row_dimension, column_dimension) if d is not None}
    stmt = pivot_totals_query(
        user_id, purchases.subquery("purchases"), dimensions=dimensions, metric=metric
    )
    cells = []
    for row in await session.execute(stmt):
        row_key, row_label = _dimension(row, row_dimension)
        column_key, column_label = _dimension(row, column_dimension)
        cells.append(
            PivotCell(
                row_key=row_key,
                row_label=row_label,
                column_key=column_key,
                column_label=column_label,
                value=_compute_pivot_metric(metric, row),
                bottle_count=int(row.quantity),
            )
        )
    cells.sort(key=lambda c: (c.row_label, c.column_label, c.row_key or "", c.column_key or ""))
    return cells


def _series(rows: Iterable[Any]) -> list[TimeSeriesPoint]:
    return [
        TimeSeriesPoint(
            month=row.month,
            bottle_count=int(row.bottle_count or 0),
            paid_total=_money(row.paid_total),
            tasting_count=int(row.tasting_count or 0),
            poured_ml=int(row.poured_ml or 0),
        )
        for row in rows
        if row.month is not None
    ]


async def get_timeseries(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[TimeSeriesPoint]:
    stmt = monthly_query(user_id, date_from=date_from, date_to=date_to)
    return _series(await session.execute(stmt))


async def get_flavor_profile(session: AsyncSession, *, user_id: uuid.UUID) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(
                TastingSession.flavor_tags,
                TastingSession.sensory_profile,
                TastingSession.rating,
            )
            .join(Product, Product.id == TastingSession.product_id)
            .where(
                TastingSession.user_id == user_id,
                TastingSession.deleted_at.is_(None),
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
            )
        )
    ).all()

    tag_counts: dict[str, int] = defaultdict(int)
    tag_ratings: dict[str, list[int]] = defaultdict(list)
    axis_values: dict[str, list[int]] = defaultdict(list)

    for tags, sensory, rating in rows:
        for tag in tags or []:
            tag_counts[tag] += 1
            if rating is not None:
                tag_ratings[tag].append(int(rating))
        if isinstance(sensory, dict):
            for key, _ in SENSORY_AXES:
                val = sensory.get(key)
                if isinstance(val, int | float) and 1 <= val <= 5:
                    axis_values[key].append(int(val))

    top_flavors = sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:15]
    return {
        "top_flavors": [
            {
                "tag": tag,
                "count": cnt,
                "avg_rating": (
                    quantize_rating(Decimal(sum(tag_ratings[tag])) / Decimal(len(tag_ratings[tag])))
                    if tag_ratings[tag]
                    else None
                ),
            }
            for tag, cnt in top_flavors
        ],
        "sensory_averages": [
            {
                "axis": key,
                "label": label,
                "average": (
                    quantize_rating(Decimal(sum(axis_values[key])) / Decimal(len(axis_values[key])))
                    if axis_values[key]
                    else None
                ),
                "sample_count": len(axis_values[key]),
            }
            for key, label in SENSORY_AXES
        ],
        "total_tastings": len(rows),
    }


async def get_period_insights(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    stmt = monthly_query(user_id, date_from=date_from, date_to=date_to)
    months = (await session.execute(stmt)).all()
    missing = (await session.execute(missing_records_query(user_id))).one()
    rating_sum = sum(int(m.rating_sum or 0) for m in months)
    rated_count = sum(int(m.rated_count or 0) for m in months)
    return {
        "date_from": date_from,
        "date_to": date_to,
        "purchases_count": sum(int(m.purchases_count or 0) for m in months),
        "bottles_bought": sum(int(m.bottle_count or 0) for m in months),
        "spend_total": _money(_sum_decimal(m.paid_total for m in months)),
        "tastings_count": sum(int(m.tasting_count or 0) for m in months),
        "poured_ml_total": sum(int(m.poured_ml or 0) for m in months),
        "avg_tasting_rating": (
            quantize_rating(Decimal(rating_sum) / rated_count) if rated_count else None
        ),
        "monthly_series": _series(months),
        "unrated_in_stock_count": missing.unrated_in_stock,
        "missing_price_purchases_count": missing.missing_price,
    }


async def get_rebuy_candidates(
    session: AsyncSession, *, user_id: uuid.UUID, limit: int = 10
) -> list[dict[str, Any]]:
    """다 마신 이력이 있고 현재 재고가 없으며 대표 평점이 8점 이상인 제품."""
    return [
        {
            "product_id": row.product_id,
            "product_name": row.product_name,
            "effective_rating": quantize_rating(row.personal_rating),
            "avg_paid_price": _money(row.avg_paid_price),
            "price_per_100ml": _money(row.price_per_100ml),
            "value_for_money": _ratio(row.value_for_money),
            "consumed_count": int(row.finished),
        }
        for row in await session.execute(rebuy_query(user_id, limit=limit))
    ]
