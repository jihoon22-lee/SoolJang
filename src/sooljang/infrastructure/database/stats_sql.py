"""통계 응답에 필요한 집계와 상위 N건만 PostgreSQL에서 반환한다."""

from __future__ import annotations

import uuid
from collections.abc import Set
from datetime import date
from typing import Any

from sqlalchemy import Numeric, Select, and_, cast, desc, func, literal, select, union_all
from sqlalchemy.sql.selectable import CTE, CompoundSelect, Subquery

from sooljang.domain.metrics import ML_PER_UNIT
from sooljang.infrastructure.database.metrics_sql import (
    product_bottle_tally_query,
    product_price_metrics_query,
    product_stats_rows_query,
    product_tasting_rating_query,
    purchase_stats_rows_query,
)
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Category,
    Product,
    Purchase,
    TastingSession,
    Vendor,
)


def _category_groups(user_id: uuid.UUID, *, include_children: bool = False) -> CTE:
    """각 주종과 합계를 표시할 모든 조상을 한 번씩 연결한다. 기본은 최상위만."""
    active = and_(Category.user_id == user_id, Category.deleted_at.is_(None))
    roots = select(
        Category.id.label("leaf_id"),
        Category.id.label("category_id"),
        Category.name.label("category_name"),
        Category.parent_id.label("parent_id"),
    ).where(active)
    if not include_children:
        roots = roots.where(Category.parent_id.is_(None))
    groups = roots.cte("category_groups", recursive=True)
    children = select(
        Category.id, groups.c.category_id, groups.c.category_name, groups.c.parent_id
    ).where(active, Category.parent_id == groups.c.leaf_id)
    return groups.union(children)


def totals_query(
    user_id: uuid.UUID,
    *,
    by_category: bool = False,
    include_children: bool = False,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Select[Any]:
    """제품별 평점과 규격별로 반올림한 재고 원가를 중복 없이 합산한다."""
    products = product_stats_rows_query(
        user_id, purchased_on_from=date_from, purchased_on_to=date_to
    ).subquery("products")
    totals = select(
        *[
            func.sum(products.c[key]).label(key)
            for key in (
                "purchased_count",
                "unopened",
                "open",
                "finished",
                "in_stock",
                "gifted",
                "sold",
                "paid_total",
                "paid_volume",
                "discount_list_total",
                "discount_paid_total",
                "inventory_value_at_cost",
            )
        ],
        func.avg(products.c.personal_rating).label("avg_rating"),
    ).select_from(products)
    if by_category:
        groups = _category_groups(user_id, include_children=include_children)
        keys = (groups.c.category_id, groups.c.category_name, groups.c.parent_id)
        return (
            totals.outerjoin(groups, groups.c.leaf_id == products.c.category_id)
            .add_columns(
                *keys,
                func.count().label("product_count"),
                func.avg(products.c.abv).label("avg_abv"),
            )
            .group_by(*keys)
        )
    purchases = purchase_stats_rows_query(user_id, include_rating=False).subquery("vendors")
    vendors = select(func.count(func.distinct(purchases.c.vendor_id))).scalar_subquery()
    return totals.add_columns(
        *[
            func.sum(products.c[key]).label(key)
            for key in ("list_total", "total_volume_ml", "priced_quantity", "paid_quantity")
        ],
        vendors.label("vendor_count"),
    )


def paid_prices_query(user_id: uuid.UUID) -> Select[Any]:
    """돈을 치른 구매만으로 낸 제품의 100ml 값과 한 병 값. 선물(0원)과 미기록은 섞지 않는다."""
    paid = (
        purchase_stats_rows_query(user_id, include_rating=False)
        .where(Purchase.unit_paid_price > 0)
        .subquery("paid")
    )
    amount = func.sum(paid.c.paid_amount)
    return select(
        paid.c.product_id,
        (amount * ML_PER_UNIT / func.sum(paid.c.paid_volume)).label("per_100ml"),
        (amount / func.sum(paid.c.quantity)).label("per_bottle"),
    ).group_by(paid.c.product_id)


def _ranking_inputs(user_id: uuid.UUID) -> Select[Any]:
    """가격 순위에는 병별 상태·SKU별 재고 원가가 필요하지 않다."""
    prices = product_price_metrics_query(user_id).subquery("prices")
    tasting = product_tasting_rating_query(user_id).subquery("ratings")
    rating = func.coalesce(
        cast(Product.personal_rating, Numeric(4, 1)), tasting.c.avg_tasting_rating
    )
    # 제품 상세의 compute_value_for_money와 같은 100ml 표시 단가로 계산한다.
    unit_price = func.round(prices.c.price_per_100ml, 2)
    score = func.round(rating * 10_000 / func.nullif(unit_price, 0), 4)
    return (
        select(
            Product.id.label("product_id"),
            Product.name.label("product_name"),
            prices.c.avg_paid_price,
            prices.c.paid_total,
            prices.c.price_per_100ml,
            rating.label("personal_rating"),
            score.label("value_for_money"),
        )
        .select_from(Product)
        .outerjoin(prices, prices.c.product_id == Product.id)
        .outerjoin(tasting, tasting.c.product_id == Product.id)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
    )


def rankings_query(user_id: uuid.UUID, *, limit: int) -> CompoundSelect[Any]:
    rows = _ranking_inputs(user_id).cte("rankings").prefix_with("MATERIALIZED")

    def top(key: str, *, positive: bool = True) -> Select[Any]:
        value = rows.c[key]
        return (
            select(
                literal(key).label("kind"),
                rows.c.product_id,
                rows.c.product_name,
                value.label("value"),
            )
            .where(value > 0 if positive else value.is_not(None))
            .order_by(value.desc(), rows.c.product_id)
            .limit(limit)
        )

    return union_all(
        top("avg_paid_price"),
        top("paid_total"),
        top("price_per_100ml"),
        top("personal_rating", positive=False),
        top("value_for_money", positive=False),
    ).order_by("kind", desc("value"), "product_id")


def rebuy_query(user_id: uuid.UUID, *, limit: int) -> Select[Any]:
    rows = _ranking_inputs(user_id).subquery("candidates")
    tally = product_bottle_tally_query(user_id).subquery("stock")
    return (
        select(rows, tally.c.finished)
        .join(tally, tally.c.product_id == rows.c.product_id)
        .where(rows.c.personal_rating >= 8, tally.c.in_stock == 0, tally.c.finished > 0)
        .order_by(
            rows.c.personal_rating.desc(),
            func.coalesce(rows.c.value_for_money, 0).desc(),
            tally.c.finished.desc(),
            rows.c.product_id,
        )
        .limit(limit)
    )


def pivot_totals_query(
    user_id: uuid.UUID,
    purchases: Subquery,
    *,
    dimensions: Set[str],
    metric: str,
) -> Select[Any]:
    """피벗 셀별 병수와 계산 모수를 집계한다. 0원은 모수에 포함하고 미기록은 뺀다."""
    p = purchases.c
    stmt = select(func.sum(p.quantity).label("quantity")).select_from(purchases)
    keys = []
    if "category" in dimensions:
        groups = _category_groups(user_id)
        stmt = stmt.outerjoin(groups, groups.c.leaf_id == p.category_id)
        keys.extend([groups.c.category_id, groups.c.category_name])
    if "vendor" in dimensions:
        stmt = stmt.outerjoin(
            Vendor,
            and_(Vendor.id == p.vendor_id, Vendor.user_id == user_id, Vendor.deleted_at.is_(None)),
        )
        keys.extend([p.vendor_id, Vendor.name.label("vendor_name")])
    if "country" in dimensions:
        keys.append(func.nullif(p.country, "").label("country"))
    if "vintage_decade" in dimensions:
        keys.append((p.vintage - p.vintage % 10).label("vintage_decade"))
    stmt = stmt.add_columns(*keys).group_by(*keys)

    if metric in ("avg_rating", "value_for_money"):
        rated = p.personal_rating.is_not(None)
        if metric == "value_for_money":
            rated = and_(rated, p.paid_amount.is_not(None))
        stmt = stmt.add_columns(
            func.sum(p.personal_rating * p.quantity).filter(rated).label("rating_sum"),
            func.sum(p.quantity).filter(rated).label("rating_count"),
        )
    if metric == "value_for_money":
        # 가격과 평점을 서로 다른 제품에서 가져와 가상의 가성비를 만들지 않는다.
        matched = and_(p.personal_rating.is_not(None), p.paid_amount.is_not(None))
        stmt = stmt.add_columns(
            func.sum(p.paid_amount).filter(matched).label("paid_total"),
            func.sum(p.paid_volume).filter(matched).label("paid_volume"),
        )
    elif metric in ("paid_total", "avg_price_per_100ml"):
        stmt = stmt.add_columns(
            func.sum(p.paid_amount).label("paid_total"),
            func.sum(p.paid_volume).label("paid_volume"),
        )
    elif metric == "list_total":
        stmt = stmt.add_columns(func.sum(p.list_amount).label("list_total"))
    elif metric == "discount_rate":
        stmt = stmt.add_columns(
            func.sum(p.both_priced_list_amount).label("discount_list_total"),
            func.sum(p.both_priced_paid_amount).label("discount_paid_total"),
        )
    return stmt


def monthly_query(
    user_id: uuid.UUID, *, date_from: date | None, date_to: date | None
) -> Select[Any]:
    """월별 구매와 시음을 각각 집계한 뒤 결합한다. 날짜 미상 구매도 전체 합계에는 남긴다."""
    purchases = purchase_stats_rows_query(user_id, include_rating=False)
    tastings = (
        select(
            func.to_char(TastingSession.tasted_on, "YYYY-MM").label("month"),
            func.count().label("tasting_count"),
            func.sum(TastingSession.poured_ml).label("poured_ml"),
            func.count(TastingSession.rating).label("rated_count"),
            func.sum(TastingSession.rating).label("rating_sum"),
        )
        .join(Product, Product.id == TastingSession.product_id)
        .where(
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
        .group_by("month")
    )
    if date_from is not None:
        purchases = purchases.where(Purchase.purchased_on >= date_from)
        tastings = tastings.where(TastingSession.tasted_on >= date_from)
    if date_to is not None:
        purchases = purchases.where(Purchase.purchased_on <= date_to)
        tastings = tastings.where(TastingSession.tasted_on <= date_to)
    p = purchases.subquery("purchases")
    bought = (
        select(
            func.to_char(p.c.purchased_on, "YYYY-MM").label("month"),
            func.count().label("purchases_count"),
            func.sum(p.c.quantity).label("bottle_count"),
            func.sum(p.c.paid_amount).label("paid_total"),
        )
        .group_by("month")
        .subquery("bought")
    )
    tasted = tastings.subquery("tasted")
    return (
        select(
            func.coalesce(bought.c.month, tasted.c.month).label("month"),
            bought.c.purchases_count,
            bought.c.bottle_count,
            bought.c.paid_total,
            tasted.c.tasting_count,
            tasted.c.poured_ml,
            tasted.c.rated_count,
            tasted.c.rating_sum,
        )
        .select_from(bought)
        .join(tasted, tasted.c.month == bought.c.month, full=True)
        .order_by("month")
    )


def missing_records_query(user_id: uuid.UUID) -> Select[Any]:
    """전체 컬렉션의 미평가 보유 제품 수와 가격 미기록 구매 건수."""
    purchases = purchase_stats_rows_query(user_id).subquery("purchases")
    p = purchases.c
    return (
        select(
            func.count(func.distinct(p.product_id))
            .filter(p.personal_rating.is_(None), Bottle.id.is_not(None))
            .label("unrated_in_stock"),
            func.count(func.distinct(p.purchase_id))
            .filter(p.paid_amount.is_(None))
            .label("missing_price"),
        )
        .select_from(purchases)
        .outerjoin(
            Bottle,
            and_(
                Bottle.purchase_id == p.purchase_id,
                Bottle.user_id == user_id,
                Bottle.deleted_at.is_(None),
                Bottle.status.in_((BottleStatus.UNOPENED, BottleStatus.OPEN)),
            ),
        )
    )
