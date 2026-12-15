"""통계·인사이트·향미 프로필 집계 서비스 (v2.0)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.categories import CategoryNode, descendant_ids_query, load_tree
from sooljang.domain.flavor_taxonomy import SENSORY_AXES
from sooljang.domain.metrics import (
    compute_value_for_money,
    quantize_money,
    quantize_rating,
    quantize_ratio,
)
from sooljang.infrastructure.database.metrics_sql import (
    product_stats_rows_query,
    purchase_stats_rows_query,
)
from sooljang.infrastructure.database.models import (
    Product,
    Purchase,
    Sku,
    TastingSession,
    Vendor,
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


def _mean(values: Iterable[Any]) -> Decimal | None:
    items = [Decimal(str(v)) for v in values if v is not None]
    if not items:
        return None
    return quantize_ratio(sum(items) / Decimal(len(items)))


async def _rows(session: AsyncSession, user_id: uuid.UUID) -> list[Any]:
    result = await session.execute(product_stats_rows_query(user_id))
    return list(result.all())


def _top(rows: list[Any], *, key: str, limit: int, transform: Any) -> list[RankingEntry]:
    candidates = [
        row
        for row in rows
        if getattr(row, key) is not None and (key == "personal_rating" or getattr(row, key) > 0)
    ]
    candidates.sort(key=lambda row: (-getattr(row, key), str(row.product_id)))
    return [
        RankingEntry(
            product_id=row.product_id,
            product_name=row.product_name,
            value=transform(getattr(row, key)),
        )
        for row in candidates[:limit]
    ]


async def get_rankings(
    session: AsyncSession, *, user_id: uuid.UUID, limit: int = DEFAULT_RANKING_LIMIT
) -> Rankings:
    rows = await _rows(session, user_id)
    vfm_entries: list[RankingEntry] = []
    for row in rows:
        if row.personal_rating is None or row.price_per_100ml is None:
            continue
        score = compute_value_for_money(
            Decimal(str(row.personal_rating)), Decimal(str(row.price_per_100ml))
        )
        if score is not None:
            vfm_entries.append(
                RankingEntry(
                    product_id=row.product_id,
                    product_name=row.product_name,
                    value=score,
                )
            )
    vfm_entries.sort(key=lambda entry: (-entry.value, str(entry.product_id)))

    return Rankings(
        by_bottle_price=_top(rows, key="avg_paid_price", limit=limit, transform=_money),
        by_total_spend=_top(rows, key="paid_total", limit=limit, transform=_money),
        by_price_per_100ml=_top(rows, key="price_per_100ml", limit=limit, transform=_money),
        by_personal_rating=_top(
            rows,
            key="personal_rating",
            limit=limit,
            transform=lambda v: quantize_rating(Decimal(str(v))),
        ),
        by_value_for_money=vfm_entries[:limit],
    )


def _top_ancestor_map(nodes: list[CategoryNode]) -> dict[uuid.UUID, CategoryNode]:
    by_id = {node.id: node for node in nodes}
    mapping: dict[uuid.UUID, CategoryNode] = {}
    for node in nodes:
        top = node
        while top.parent_id is not None:
            top = by_id[top.parent_id]
        mapping[node.id] = top
    return mapping


def _aggregate_category(
    category_id: uuid.UUID | None, name: str, rows: list[Any], parent_id: uuid.UUID | None = None
) -> CategoryStat:
    bottle_count = sum(int(row.purchased_count or 0) for row in rows)
    paid_total = _sum_decimal(row.paid_total for row in rows)
    paid_volume = _sum_decimal(row.paid_volume for row in rows)
    discount_list = _sum_decimal(row.discount_list_total for row in rows)
    discount_paid = _sum_decimal(row.discount_paid_total for row in rows)

    avg_price_per_100ml = (
        quantize_money(paid_total * Decimal(100) / paid_volume)
        if paid_total is not None and paid_volume
        else None
    )
    discount_rate = (
        quantize_ratio(Decimal(1) - discount_paid / discount_list)
        if discount_list and discount_paid is not None
        else None
    )

    return CategoryStat(
        category_id=category_id,
        name=name,
        product_count=len(rows),
        in_stock_count=sum(int(row.unopened or 0) + int(row.open or 0) for row in rows),
        unopened_count=sum(int(row.unopened or 0) for row in rows),
        opened_count=sum(int(row.open or 0) for row in rows),
        consumed_count=sum(int(row.finished or 0) for row in rows),
        gifted_count=sum(int(row.gifted or 0) for row in rows),
        sold_count=sum(int(row.sold or 0) for row in rows),
        parent_category_id=parent_id,
        inventory_value_at_cost=_money(_sum_decimal(row.inventory_value_at_cost for row in rows)),
        bottle_count=bottle_count,
        total_spend=_money(paid_total),
        avg_abv=_mean(row.abv for row in rows),
        avg_rating=_mean(row.personal_rating for row in rows),
        avg_price_per_100ml=avg_price_per_100ml,
        discount_rate=discount_rate,
    )


async def get_category_rollup(
    session: AsyncSession, *, user_id: uuid.UUID, include_children: bool = False
) -> list[CategoryStat]:
    rows = await _rows(session, user_id)
    nodes = await load_tree(session, user_id)
    top_of = _top_ancestor_map(nodes)

    groups: dict[uuid.UUID | None, list[Any]] = {}
    names: dict[uuid.UUID | None, str] = {}
    for row in rows:
        top = top_of.get(row.category_id) if row.category_id is not None else None
        key = top.id if top is not None else None
        groups.setdefault(key, []).append(row)
        names[key] = top.name if top is not None else UNCATEGORIZED_LABEL

    stats = [
        _aggregate_category(category_id, names[category_id], group_rows)
        for category_id, group_rows in groups.items()
    ]
    if include_children:
        for node in nodes:
            if node.parent_id is None:
                continue
            scope = {node.id}
            while True:
                extended = scope | {item.id for item in nodes if item.parent_id in scope}
                if extended == scope:
                    break
                scope = extended
            matching = [row for row in rows if row.category_id in scope]
            if matching:
                stats.append(_aggregate_category(node.id, node.name, matching, node.parent_id))
    stats.sort(key=lambda stat: (-stat.in_stock_count, stat.name))
    return stats


async def _vendor_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    result = await session.execute(
        select(func.count(func.distinct(Purchase.vendor_id)))
        .select_from(Product)
        .join(Sku, and_(Sku.product_id == Product.id, Sku.deleted_at.is_(None)))
        .join(Purchase, and_(Purchase.sku_id == Sku.id, Purchase.deleted_at.is_(None)))
        .where(
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
            Purchase.vendor_id.is_not(None),
        )
    )
    return int(result.scalar_one() or 0)


async def get_summary(session: AsyncSession, *, user_id: uuid.UUID) -> StatsSummary:
    rows = await _rows(session, user_id)
    vendor_count = await _vendor_count(session, user_id)

    list_total = _sum_decimal(row.list_total for row in rows)
    paid_total = _sum_decimal(row.paid_total for row in rows)
    discount_list = _sum_decimal(row.discount_list_total for row in rows)
    discount_paid = _sum_decimal(row.discount_paid_total for row in rows)
    purchased_count = sum(int(row.purchased_count or 0) for row in rows)
    priced_qty = sum(int(row.priced_quantity or 0) for row in rows)
    paid_qty = sum(int(row.paid_quantity or 0) for row in rows)
    total_volume_ml = sum(int(row.total_volume_ml or 0) for row in rows)
    paid_volume = _sum_decimal(row.paid_volume for row in rows)

    avg_list_price = (
        quantize_money(list_total / Decimal(priced_qty))
        if list_total is not None and priced_qty
        else None
    )
    avg_paid_price = (
        quantize_money(paid_total / Decimal(paid_qty))
        if paid_total is not None and paid_qty
        else None
    )
    avg_price_per_100ml = (
        quantize_money(paid_total * Decimal(100) / paid_volume)
        if paid_total is not None and paid_volume
        else None
    )
    discount_rate = (
        quantize_ratio(Decimal(1) - discount_paid / discount_list)
        if discount_list and discount_paid is not None
        else None
    )

    return StatsSummary(
        purchased_count=purchased_count,
        consumed_count=sum(int(row.finished or 0) for row in rows),
        in_stock_count=sum(int(row.in_stock or 0) for row in rows),
        unopened_count=sum(int(row.unopened or 0) for row in rows),
        opened_count=sum(int(row.open or 0) for row in rows),
        total_volume_ml=total_volume_ml,
        list_total=_money(list_total),
        paid_total=_money(paid_total),
        avg_list_price=avg_list_price,
        avg_paid_price=avg_paid_price,
        avg_price_per_100ml=avg_price_per_100ml,
        discount_rate=discount_rate,
        avg_personal_rating=_mean(row.personal_rating for row in rows),
        vendor_count=vendor_count,
        inventory_value_at_cost=_money(_sum_decimal(row.inventory_value_at_cost for row in rows)),
    )


async def _purchase_rows(session: AsyncSession, user_id: uuid.UUID) -> list[Any]:
    result = await session.execute(purchase_stats_rows_query(user_id))
    return list(result.all())


async def _vendor_name_map(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, str]:
    rows = await session.execute(
        select(Vendor.id, Vendor.name).where(Vendor.user_id == user_id, Vendor.deleted_at.is_(None))
    )
    return {row[0]: row[1] for row in rows}


async def _dimension_resolver(
    session: AsyncSession, user_id: uuid.UUID, dimension: GroupDimension
) -> Callable[[Any], tuple[str | None, str]]:
    if dimension == "category":
        nodes = await load_tree(session, user_id)
        top_of = _top_ancestor_map(nodes)

        def resolve_category(row: Any) -> tuple[str | None, str]:
            top = top_of.get(row.category_id) if row.category_id is not None else None
            if top is None:
                return None, UNCATEGORIZED_LABEL
            return str(top.id), top.name

        return resolve_category

    if dimension == "vendor":
        vendor_names = await _vendor_name_map(session, user_id)

        def resolve_vendor(row: Any) -> tuple[str | None, str]:
            if row.vendor_id is None:
                return None, UNKNOWN_LABEL
            return str(row.vendor_id), vendor_names.get(row.vendor_id, UNKNOWN_LABEL)

        return resolve_vendor

    if dimension == "country":

        def resolve_country(row: Any) -> tuple[str | None, str]:
            if not row.country:
                return None, UNKNOWN_LABEL
            return row.country, row.country

        return resolve_country

    def resolve_vintage_decade(row: Any) -> tuple[str | None, str]:
        if row.vintage is None:
            return None, UNKNOWN_LABEL
        decade = (row.vintage // 10) * 10
        return str(decade), f"{decade}년대"

    return resolve_vintage_decade


def _weighted_price_per_100ml(rows: list[Any]) -> Decimal | None:
    paid_total = _sum_decimal(row.paid_amount for row in rows)
    paid_volume = _sum_decimal(row.paid_volume for row in rows)
    if paid_total is None or not paid_volume:
        return None
    return quantize_money(paid_total * Decimal(100) / paid_volume)


def _weighted_avg_rating(rows: list[Any]) -> Decimal | None:
    total = Decimal(0)
    count = 0
    for row in rows:
        if row.personal_rating is None:
            continue
        total += Decimal(str(row.personal_rating)) * int(row.quantity)
        count += int(row.quantity)
    if count == 0:
        return None
    return quantize_rating(total / Decimal(count))


def _compute_pivot_metric(metric: PivotMetric, rows: list[Any]) -> Decimal | None:
    if metric == "bottle_count":
        return Decimal(sum(int(row.quantity) for row in rows))
    if metric == "list_total":
        return _money(_sum_decimal(row.list_amount for row in rows))
    if metric == "paid_total":
        return _money(_sum_decimal(row.paid_amount for row in rows))
    if metric in ("avg_price_per_100ml", "value_for_money"):
        price = _weighted_price_per_100ml(rows)
        if metric == "avg_price_per_100ml":
            return price
        return compute_value_for_money(_weighted_avg_rating(rows), price)
    if metric == "avg_rating":
        return _weighted_avg_rating(rows)
    if metric == "discount_rate":
        discount_list = _sum_decimal(row.both_priced_list_amount for row in rows)
        discount_paid = _sum_decimal(row.both_priced_paid_amount for row in rows)
        if not discount_list or discount_paid is None:
            return None
        return quantize_ratio(Decimal(1) - discount_paid / discount_list)
    raise ValueError(f"지원하지 않는 지표입니다: {metric}")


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
    rows = await _purchase_rows(session, user_id)

    if filters.category_id is not None:
        scope = set((await session.execute(descendant_ids_query(filters.category_id))).scalars())
        scope.add(filters.category_id)
        rows = [row for row in rows if row.category_id in scope]
    if filters.vendor_id is not None:
        rows = [row for row in rows if row.vendor_id == filters.vendor_id]
    if filters.purchased_on_min is not None:
        rows = [
            row
            for row in rows
            if row.purchased_on is not None and row.purchased_on >= filters.purchased_on_min
        ]
    if filters.purchased_on_max is not None:
        rows = [
            row
            for row in rows
            if row.purchased_on is not None and row.purchased_on <= filters.purchased_on_max
        ]

    resolve_row = await _dimension_resolver(session, user_id, row_dimension)
    resolve_column = (
        await _dimension_resolver(session, user_id, column_dimension)
        if column_dimension is not None
        else None
    )

    groups: dict[tuple[str | None, str | None], list[Any]] = {}
    labels: dict[tuple[str | None, str | None], tuple[str, str]] = {}
    for row in rows:
        row_key, row_label = resolve_row(row)
        column_key, column_label = resolve_column(row) if resolve_column is not None else (None, "")
        key = (row_key, column_key)
        groups.setdefault(key, []).append(row)
        labels[key] = (row_label, column_label)

    cells = [
        PivotCell(
            row_key=key[0],
            row_label=labels[key][0],
            column_key=key[1],
            column_label=labels[key][1],
            value=_compute_pivot_metric(metric, group_rows),
            bottle_count=sum(int(row.quantity) for row in group_rows),
        )
        for key, group_rows in groups.items()
    ]
    cells.sort(key=lambda cell: (cell.row_label, cell.column_label))
    return cells


async def get_timeseries(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[TimeSeriesPoint]:
    p_rows = await _purchase_rows(session, user_id)
    p_groups: dict[str, list[Any]] = defaultdict(list)
    for row in p_rows:
        if row.purchased_on is None:
            continue
        if date_from and row.purchased_on < date_from:
            continue
        if date_to and row.purchased_on > date_to:
            continue
        p_groups[row.purchased_on.strftime("%Y-%m")].append(row)

    t_stmt = (
        select(TastingSession.tasted_on, TastingSession.poured_ml)
        .join(Product, Product.id == TastingSession.product_id)
        .where(
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if date_from:
        t_stmt = t_stmt.where(TastingSession.tasted_on >= date_from)
    if date_to:
        t_stmt = t_stmt.where(TastingSession.tasted_on <= date_to)
    t_groups: dict[str, list[int | None]] = defaultdict(list)
    for tasted_on, poured_ml in (await session.execute(t_stmt)).all():
        t_groups[tasted_on.strftime("%Y-%m")].append(poured_ml)

    months = sorted(set(p_groups) | set(t_groups))
    return [
        TimeSeriesPoint(
            month=month,
            bottle_count=sum(int(r.quantity) for r in p_groups.get(month, [])),
            paid_total=_money(_sum_decimal(r.paid_amount for r in p_groups.get(month, []))),
            tasting_count=len(t_groups.get(month, [])),
            poured_ml=sum(int(ml or 0) for ml in t_groups.get(month, [])),
        )
        for month in months
    ]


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
    p_rows = await _purchase_rows(session, user_id)
    filtered_p = [
        r
        for r in p_rows
        if (date_from is None or (r.purchased_on is not None and r.purchased_on >= date_from))
        and (date_to is None or (r.purchased_on is not None and r.purchased_on <= date_to))
    ]
    t_stmt = (
        select(TastingSession.tasted_on, TastingSession.rating, TastingSession.poured_ml)
        .join(Product, Product.id == TastingSession.product_id)
        .where(
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if date_from:
        t_stmt = t_stmt.where(TastingSession.tasted_on >= date_from)
    if date_to:
        t_stmt = t_stmt.where(TastingSession.tasted_on <= date_to)
    t_rows = (await session.execute(t_stmt)).all()
    rated = [int(r) for _, r, _ in t_rows if r is not None]

    # 이미 조회한 filtered_p 와 t_rows 로 월별 시계열을 단일 패스 집계한다(중복 DB 조회 제거).
    p_groups: dict[str, list[Any]] = defaultdict(list)
    for r in filtered_p:
        if r.purchased_on is not None:
            p_groups[r.purchased_on.strftime("%Y-%m")].append(r)
    t_groups: dict[str, list[int | None]] = defaultdict(list)
    for tasted_on, _, poured_ml in t_rows:
        t_groups[tasted_on.strftime("%Y-%m")].append(poured_ml)
    months = sorted(set(p_groups) | set(t_groups))
    series = [
        TimeSeriesPoint(
            month=month,
            bottle_count=sum(int(r.quantity) for r in p_groups.get(month, [])),
            paid_total=_money(_sum_decimal(r.paid_amount for r in p_groups.get(month, []))),
            tasting_count=len(t_groups.get(month, [])),
            poured_ml=sum(int(ml or 0) for ml in t_groups.get(month, [])),
        )
        for month in months
    ]

    prod_rows = await _rows(session, user_id)
    unrated_in_stock = sum(
        1 for r in prod_rows if int(r.in_stock or 0) > 0 and r.personal_rating is None
    )
    missing_price = await session.scalar(
        select(func.count(Purchase.id))
        .join(Sku, Sku.id == Purchase.sku_id)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.deleted_at.is_(None),
            Product.deleted_at.is_(None),
            Purchase.unit_paid_price.is_(None),
        )
    )

    return {
        "date_from": date_from,
        "date_to": date_to,
        "purchases_count": len(filtered_p),
        "bottles_bought": sum(int(r.quantity) for r in filtered_p),
        "spend_total": _money(_sum_decimal(r.paid_amount for r in filtered_p)),
        "tastings_count": len(t_rows),
        "poured_ml_total": sum(int(ml or 0) for _, _, ml in t_rows),
        "avg_tasting_rating": (
            quantize_rating(Decimal(sum(rated)) / Decimal(len(rated))) if rated else None
        ),
        "monthly_series": series,
        "unrated_in_stock_count": unrated_in_stock,
        "missing_price_purchases_count": int(missing_price or 0),
    }


async def get_rebuy_candidates(
    session: AsyncSession, *, user_id: uuid.UUID, limit: int = 10
) -> list[dict[str, Any]]:
    """재고가 0병이고 평점이 높은(>=7) 재구매 추천 후보를 평점·가성비 순으로 반환한다."""
    rows = await _rows(session, user_id)
    candidates: list[dict[str, Any]] = []
    for row in rows:
        in_stock = int(row.in_stock or 0)
        consumed = int(row.finished or 0)
        if in_stock > 0 or row.personal_rating is None:
            continue
        rating = quantize_rating(Decimal(str(row.personal_rating)))
        if rating < Decimal("7.0"):
            continue
        p100 = _money(row.price_per_100ml)
        vfm = compute_value_for_money(rating, p100) if p100 is not None else None
        candidates.append(
            {
                "product_id": row.product_id,
                "product_name": row.product_name,
                "effective_rating": rating,
                "avg_paid_price": _money(row.avg_paid_price),
                "price_per_100ml": p100,
                "value_for_money": vfm,
                "consumed_count": consumed,
            }
        )
    candidates.sort(
        key=lambda c: (
            -c["effective_rating"],
            -(c["value_for_money"] or Decimal(0)),
            -c["consumed_count"],
            str(c["product_id"]),
        )
    )
    return candidates[:limit]
