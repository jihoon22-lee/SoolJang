"""검색 가격의 구매 모집단 M (v2.0: NULL 제외, 실구매가 100ml 기준)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Select, and_, func, literal, select

from sooljang.domain.metrics import ML_PER_UNIT
from sooljang.infrastructure.database.metrics_sql import (
    product_bottle_tally_query,
    product_price_metrics_query,
)
from sooljang.infrastructure.database.models import Product, Purchase, Sku

PRICE_FIELDS = (
    "purchased_count",
    "total_volume_ml",
    "list_total",
    "paid_total",
    "avg_list_price",
    "avg_paid_price",
    "price_per_100ml",
    "price_per_100ml_paid",
    "price_per_100ml_list",
    "discount_rate",
)


@dataclass(frozen=True, slots=True)
class PurchaseScope:
    volume_ml: int | None = None
    vendor_id: uuid.UUID | None = None
    purchased_on_min: date | None = None
    purchased_on_max: date | None = None
    in_stock: bool | None = None

    @property
    def requires_purchase(self) -> bool:
        return any(
            value is not None
            for value in (self.vendor_id, self.purchased_on_min, self.purchased_on_max)
        )

    @property
    def active(self) -> bool:
        return self.requires_purchase or self.volume_ml is not None or self.in_stock is not None


def matching_price_metrics_query(user_id: uuid.UUID, scope: PurchaseScope) -> Select[Any]:
    conditions = []
    if scope.volume_ml is not None:
        conditions.append(Sku.volume_ml == scope.volume_ml)
    if scope.vendor_id is not None:
        conditions.append(Purchase.vendor_id == scope.vendor_id)
    if scope.purchased_on_min is not None:
        conditions.append(Purchase.purchased_on >= scope.purchased_on_min)
    if scope.purchased_on_max is not None:
        conditions.append(Purchase.purchased_on <= scope.purchased_on_max)

    prices = (
        product_price_metrics_query(user_id, by_sku=True)
        .where(*conditions)
        .cte("matching_sku_prices")
        .prefix_with("MATERIALIZED")
    )
    stock = (
        product_bottle_tally_query(user_id, by_sku=True)
        .where(*conditions)
        .cte("matching_sku_stock")
        .prefix_with("MATERIALIZED")
    )
    eligible = (
        select(
            Sku.product_id.label("product_id"),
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
                    "discount_list_total",
                    "discount_paid_total",
                )
            ],
            func.coalesce(stock.c.in_stock, literal(0)).label("in_stock"),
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
        .outerjoin(stock, stock.c.sku_id == Sku.id)
        .where(Sku.user_id == user_id, Sku.deleted_at.is_(None))
    )
    if scope.volume_ml is not None:
        eligible = eligible.where(Sku.volume_ml == scope.volume_ml)
    if scope.requires_purchase:
        eligible = eligible.where(prices.c.purchased_count > 0)
    if scope.in_stock is True:
        eligible = eligible.where(stock.c.in_stock > 0)

    skus = eligible.subquery("matching_skus")
    list_qty = func.sum(skus.c.priced_quantity)
    paid_qty = func.sum(skus.c.paid_quantity)
    list_vol = func.sum(skus.c.list_volume)
    paid_vol = func.sum(skus.c.paid_volume)
    list_total = func.sum(skus.c.list_total)
    paid_total = func.sum(skus.c.paid_total)
    per_100ml_paid = paid_total * literal(ML_PER_UNIT) / func.nullif(paid_vol, 0)
    per_100ml_list = list_total * literal(ML_PER_UNIT) / func.nullif(list_vol, 0)

    return select(
        skus.c.product_id,
        func.sum(skus.c.purchased_count).label("purchased_count"),
        func.sum(skus.c.total_volume_ml).label("total_volume_ml"),
        list_total.label("list_total"),
        paid_total.label("paid_total"),
        (list_total / func.nullif(list_qty, 0)).label("avg_list_price"),
        (paid_total / func.nullif(paid_qty, 0)).label("avg_paid_price"),
        per_100ml_paid.label("price_per_100ml"),
        per_100ml_paid.label("price_per_100ml_paid"),
        per_100ml_list.label("price_per_100ml_list"),
        (
            literal(1)
            - func.sum(skus.c.discount_paid_total)
            / func.nullif(func.sum(skus.c.discount_list_total), 0)
        ).label("discount_rate"),
        func.sum(skus.c.in_stock).label("in_stock"),
    ).group_by(skus.c.product_id)
