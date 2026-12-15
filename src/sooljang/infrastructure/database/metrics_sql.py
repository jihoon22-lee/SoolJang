"""파생 지표의 SQL 구현 (v2.0).

`domain/metrics.py` 와 동일한 v2.0 공식:
- `NULL` 가격은 미기록으로 평균·100ml당 가격 모수에서 제외, `0` 만 명시적 0원으로 포함
- 기본 `price_per_100ml` = 실구매가 기준, 보조 `price_per_100ml_list` = 정가 기준
- 제품 대표 평점(`effective_rating`) = `COALESCE(personal_rating, 시음 세션 평균)` (10점 만점)
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Numeric, Select, and_, case, cast, func, literal, select
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.expression import ColumnElement

from sooljang.domain.metrics import ML_PER_UNIT
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
)

_MONEY = Numeric(20, 4)


def _recorded_amount(unit_price: InstrumentedAttribute[Decimal | None]) -> ColumnElement[Any]:
    return case(
        (unit_price.is_not(None), cast(unit_price, _MONEY) * cast(Purchase.quantity, _MONEY)),
        else_=None,
    )


def _recorded_qty(unit_price: InstrumentedAttribute[Decimal | None]) -> ColumnElement[Any]:
    return case((unit_price.is_not(None), Purchase.quantity), else_=literal(0))


def _recorded_volume(unit_price: InstrumentedAttribute[Decimal | None]) -> ColumnElement[Any]:
    return case(
        (
            unit_price.is_not(None),
            cast(Sku.volume_ml, _MONEY) * cast(Purchase.quantity, _MONEY),
        ),
        else_=literal(0),
    )


def product_tasting_rating_query(user_id: uuid.UUID) -> Select[Any]:
    """제품별 시음 평점 평균·시음 건수 집계."""
    return (
        select(
            TastingSession.product_id.label("product_id"),
            func.count(TastingSession.id).label("tasting_count"),
            func.round(func.avg(cast(TastingSession.rating, Numeric(6, 2))), 1).label(
                "avg_tasting_rating"
            ),
        )
        .where(
            TastingSession.user_id == user_id,
            TastingSession.deleted_at.is_(None),
        )
        .group_by(TastingSession.product_id)
    )


def product_price_metrics_query(
    user_id: uuid.UUID, *, by_sku: bool = False, product_id: uuid.UUID | None = None
) -> Select[Any]:
    """제품/SKU 별 금액 파생 지표 (v2.0: NULL 제외, 실구매가 100ml 기본)."""
    list_amount = func.sum(_recorded_amount(Purchase.unit_list_price))
    paid_amount = func.sum(_recorded_amount(Purchase.unit_paid_price))
    list_quantity = func.sum(_recorded_qty(Purchase.unit_list_price))
    paid_quantity = func.sum(_recorded_qty(Purchase.unit_paid_price))
    list_volume = func.sum(_recorded_volume(Purchase.unit_list_price))
    paid_volume = func.sum(_recorded_volume(Purchase.unit_paid_price))

    both_valid = and_(
        Purchase.unit_list_price.is_not(None),
        Purchase.unit_list_price > 0,
        Purchase.unit_paid_price.is_not(None),
    )
    discount_list = func.sum(
        case((both_valid, _recorded_amount(Purchase.unit_list_price)), else_=literal(0))
    )
    discount_paid = func.sum(
        case((both_valid, _recorded_amount(Purchase.unit_paid_price)), else_=literal(0))
    )

    per_100ml_paid = paid_amount * literal(ML_PER_UNIT) / func.nullif(paid_volume, 0)
    per_100ml_list = list_amount * literal(ML_PER_UNIT) / func.nullif(list_volume, 0)

    filters = [Product.user_id == user_id, Product.deleted_at.is_(None)]
    if product_id is not None:
        filters.append(Product.id == product_id)

    return (
        select(
            Product.id.label("product_id"),
            *([Sku.id.label("sku_id")] if by_sku else []),
            func.coalesce(func.sum(Purchase.quantity), literal(0)).label("purchased_count"),
            func.coalesce(list_quantity, literal(0)).label("priced_quantity"),
            func.coalesce(paid_quantity, literal(0)).label("paid_quantity"),
            list_amount.label("list_total"),
            paid_amount.label("paid_total"),
            (list_amount / func.nullif(list_quantity, 0)).label("avg_list_price"),
            (paid_amount / func.nullif(paid_quantity, 0)).label("avg_paid_price"),
            per_100ml_paid.label("price_per_100ml"),
            per_100ml_paid.label("price_per_100ml_paid"),
            per_100ml_list.label("price_per_100ml_list"),
            (literal(1) - discount_paid / func.nullif(discount_list, 0)).label("discount_rate"),
            func.coalesce(
                func.sum(cast(Sku.volume_ml, _MONEY) * cast(Purchase.quantity, _MONEY)),
                literal(0),
            ).label("total_volume_ml"),
            func.coalesce(paid_volume, literal(0)).label("paid_volume"),
            func.coalesce(list_volume, literal(0)).label("list_volume"),
            discount_list.label("discount_list_total"),
            discount_paid.label("discount_paid_total"),
        )
        .select_from(Product)
        .join(
            Sku,
            and_(Sku.product_id == Product.id, Sku.user_id == user_id, Sku.deleted_at.is_(None)),
        )
        .join(
            Purchase,
            and_(
                Purchase.sku_id == Sku.id,
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
            ),
        )
        .where(*filters)
        .group_by(Product.id, *([Sku.id] if by_sku else []))
    )


def _status_count(status: BottleStatus) -> ColumnElement[Any]:
    return func.count(case((Bottle.status == status, literal(1))))


def product_bottle_tally_query(
    user_id: uuid.UUID, *, by_sku: bool = False, product_id: uuid.UUID | None = None
) -> Select[Any]:
    unopened = _status_count(BottleStatus.UNOPENED)
    open_count = _status_count(BottleStatus.OPEN)
    filters = [Product.user_id == user_id, Product.deleted_at.is_(None)]
    if product_id is not None:
        filters.append(Product.id == product_id)

    return (
        select(
            Product.id.label("product_id"),
            *([Sku.id.label("sku_id")] if by_sku else []),
            unopened.label("unopened"),
            open_count.label("open"),
            _status_count(BottleStatus.FINISHED).label("finished"),
            _status_count(BottleStatus.GIFTED).label("gifted"),
            _status_count(BottleStatus.SOLD).label("sold"),
            (unopened + open_count).label("in_stock"),
        )
        .select_from(Product)
        .join(
            Sku,
            and_(Sku.product_id == Product.id, Sku.user_id == user_id, Sku.deleted_at.is_(None)),
        )
        .join(
            Purchase,
            and_(
                Purchase.sku_id == Sku.id,
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
            ),
        )
        .join(
            Bottle,
            and_(
                Bottle.purchase_id == Purchase.id,
                Bottle.user_id == user_id,
                Bottle.deleted_at.is_(None),
            ),
        )
        .where(*filters)
        .group_by(Product.id, *([Sku.id] if by_sku else []))
    )


def sku_metrics_query(user_id: uuid.UUID, *, product_id: uuid.UUID | None = None) -> Select[Any]:
    prices = product_price_metrics_query(user_id, by_sku=True, product_id=product_id).subquery(
        "sku_prices"
    )
    tally = product_bottle_tally_query(user_id, by_sku=True, product_id=product_id).subquery(
        "sku_bottles"
    )
    in_stock = func.coalesce(tally.c.in_stock, literal(0))
    paid_qty = func.coalesce(prices.c.paid_quantity, literal(0))
    inventory_value = func.round(
        prices.c.paid_total * cast(in_stock, _MONEY) / func.nullif(prices.c.paid_quantity, 0), 2
    )
    valued_in_stock_value = case(
        (and_(in_stock > 0, paid_qty > 0), inventory_value),
        else_=None,
    )
    sku_filters = [Sku.user_id == user_id, Sku.deleted_at.is_(None)]
    if product_id is not None:
        sku_filters.append(Sku.product_id == product_id)
    return (
        select(
            Sku.product_id.label("product_id"),
            Sku.id.label("sku_id"),
            Sku.volume_ml,
            *[
                func.coalesce(prices.c[name], literal(0)).label(name)
                for name in (
                    "purchased_count",
                    "priced_quantity",
                    "paid_quantity",
                    "total_volume_ml",
                    "paid_volume",
                    "list_volume",
                )
            ],
            *[
                prices.c[name]
                for name in (
                    "list_total",
                    "paid_total",
                    "avg_list_price",
                    "avg_paid_price",
                    "price_per_100ml",
                    "price_per_100ml_paid",
                    "price_per_100ml_list",
                    "discount_rate",
                    "discount_list_total",
                    "discount_paid_total",
                )
            ],
            *[
                func.coalesce(tally.c[name], literal(0)).label(name)
                for name in ("unopened", "open", "finished", "gifted", "sold", "in_stock")
            ],
            inventory_value.label("inventory_value_at_cost"),
            valued_in_stock_value.label("valued_in_stock_value"),
        )
        .select_from(Sku)
        .join(
            Product,
            and_(
                Product.id == Sku.product_id,
                Product.user_id == user_id,
                Product.deleted_at.is_(None),
            ),
        )
        .outerjoin(prices, prices.c.sku_id == Sku.id)
        .outerjoin(tally, tally.c.sku_id == Sku.id)
        .where(*sku_filters)
    )


def product_metrics_query(
    user_id: uuid.UUID, *, product_id: uuid.UUID | None = None
) -> Select[Any]:
    skus = sku_metrics_query(user_id, product_id=product_id).subquery("sku_metrics")
    list_qty = func.sum(skus.c.priced_quantity)
    paid_qty = func.sum(skus.c.paid_quantity)
    list_vol = func.sum(skus.c.list_volume)
    paid_vol = func.sum(skus.c.paid_volume)
    list_amount = func.sum(skus.c.list_total)
    paid_amount = func.sum(skus.c.paid_total)
    discount_list = func.sum(skus.c.discount_list_total)
    discount_paid = func.sum(skus.c.discount_paid_total)
    total_in_stock = func.sum(skus.c.in_stock)
    valued_in_stock_sum = func.sum(skus.c.valued_in_stock_value)
    inventory_value = case(
        (valued_in_stock_sum.is_not(None), valued_in_stock_sum),
        (and_(total_in_stock == 0, paid_qty > 0), literal(Decimal("0.00"))),
        else_=None,
    )

    per_100ml_paid = paid_amount * literal(ML_PER_UNIT) / func.nullif(paid_vol, 0)
    per_100ml_list = list_amount * literal(ML_PER_UNIT) / func.nullif(list_vol, 0)

    return select(
        skus.c.product_id,
        *[
            func.sum(skus.c[name]).label(name)
            for name in (
                "purchased_count",
                "priced_quantity",
                "paid_quantity",
                "list_total",
                "paid_total",
                "total_volume_ml",
                "paid_volume",
                "list_volume",
                "discount_list_total",
                "discount_paid_total",
                "unopened",
                "open",
                "finished",
                "gifted",
                "sold",
                "in_stock",
            )
        ],
        inventory_value.label("inventory_value_at_cost"),
        (list_amount / func.nullif(list_qty, 0)).label("avg_list_price"),
        (paid_amount / func.nullif(paid_qty, 0)).label("avg_paid_price"),
        per_100ml_paid.label("price_per_100ml"),
        per_100ml_paid.label("price_per_100ml_paid"),
        per_100ml_list.label("price_per_100ml_list"),
        (literal(1) - discount_paid / func.nullif(discount_list, 0)).label("discount_rate"),
    ).group_by(skus.c.product_id)


def single_product_metrics_query(user_id: uuid.UUID, product_id: uuid.UUID) -> Select[Any]:
    return product_metrics_query(user_id, product_id=product_id)


def purchase_stats_rows_query(user_id: uuid.UUID) -> Select[Any]:
    list_amount = _recorded_amount(Purchase.unit_list_price)
    paid_amount = _recorded_amount(Purchase.unit_paid_price)
    paid_volume = _recorded_volume(Purchase.unit_paid_price)
    list_volume = _recorded_volume(Purchase.unit_list_price)
    tasting_ratings = product_tasting_rating_query(user_id).subquery("tasting_ratings")
    effective_rating = func.coalesce(
        cast(Product.personal_rating, Numeric(4, 1)),
        tasting_ratings.c.avg_tasting_rating,
    )
    both_valid = and_(
        Purchase.unit_list_price.is_not(None),
        Purchase.unit_list_price > 0,
        Purchase.unit_paid_price.is_not(None),
    )

    return (
        select(
            Purchase.id.label("purchase_id"),
            Product.category_id.label("category_id"),
            Purchase.vendor_id.label("vendor_id"),
            Product.country.label("country"),
            Product.vintage.label("vintage"),
            effective_rating.label("personal_rating"),
            Purchase.purchased_on.label("purchased_on"),
            Purchase.quantity.label("quantity"),
            list_amount.label("list_amount"),
            paid_amount.label("paid_amount"),
            paid_volume.label("paid_volume"),
            list_volume.label("list_volume"),
            case((both_valid, list_amount), else_=literal(0)).label("both_priced_list_amount"),
            case((both_valid, paid_amount), else_=literal(0)).label("both_priced_paid_amount"),
        )
        .select_from(Product)
        .join(
            Sku,
            and_(Sku.product_id == Product.id, Sku.user_id == user_id, Sku.deleted_at.is_(None)),
        )
        .join(
            Purchase,
            and_(
                Purchase.sku_id == Sku.id,
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
            ),
        )
        .outerjoin(tasting_ratings, tasting_ratings.c.product_id == Product.id)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
    )


def product_stats_rows_query(user_id: uuid.UUID) -> Select[Any]:
    metrics = product_metrics_query(user_id).subquery("stats_metrics")
    tasting_ratings = product_tasting_rating_query(user_id).subquery("tasting_ratings")
    effective_rating = func.coalesce(
        cast(Product.personal_rating, Numeric(4, 1)),
        tasting_ratings.c.avg_tasting_rating,
    )
    return (
        select(
            Product.id.label("product_id"),
            Product.name.label("product_name"),
            Product.category_id.label("category_id"),
            Product.abv.label("abv"),
            effective_rating.label("personal_rating"),
            tasting_ratings.c.avg_tasting_rating,
            func.coalesce(tasting_ratings.c.tasting_count, literal(0)).label("tasting_count"),
            metrics.c.purchased_count,
            metrics.c.priced_quantity,
            metrics.c.paid_quantity,
            metrics.c.list_total,
            metrics.c.paid_total,
            metrics.c.avg_list_price,
            metrics.c.avg_paid_price,
            metrics.c.price_per_100ml,
            metrics.c.price_per_100ml_paid,
            metrics.c.price_per_100ml_list,
            metrics.c.discount_rate,
            metrics.c.total_volume_ml,
            metrics.c.paid_volume,
            metrics.c.list_volume,
            metrics.c.discount_list_total,
            metrics.c.discount_paid_total,
            metrics.c.unopened,
            metrics.c.open,
            metrics.c.finished,
            metrics.c.gifted,
            metrics.c.sold,
            metrics.c.in_stock,
            metrics.c.inventory_value_at_cost,
        )
        .select_from(Product)
        .outerjoin(metrics, metrics.c.product_id == Product.id)
        .outerjoin(tasting_ratings, tasting_ratings.c.product_id == Product.id)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
    )
