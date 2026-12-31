"""인사이트의 이야기에 쓸 기록을 모은다. 고르는 기준은 `domain/story` 에 있다."""

from __future__ import annotations

import asyncio
import datetime
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.products import category_path_map
from sooljang.application.tastings import tasting_conditions
from sooljang.clock import local_today
from sooljang.domain.story import Drink, StockBottle, Story, tell_story
from sooljang.domain.taste_words import (
    find_taste_words,
    merge_tastes,
    taste_labels,
    tastes_of_axes,
    tastes_of_tags,
)
from sooljang.infrastructure.database.metrics_sql import product_stats_rows_query
from sooljang.infrastructure.database.models import (
    IN_STOCK_STATUSES,
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
)
from sooljang.infrastructure.database.stats_sql import paid_prices_query


def _tastes(note: str | None, tastings: Iterable[Any]) -> Mapping[str, str] | None:
    """한 술의 메모와 시음 기록에 적은 맛. 아무것도 적지 않았으면 ``None``."""
    parts = [find_taste_words(note)] if note else []
    for tasting in tastings:
        texts = (tasting.note, tasting.nose, tasting.palate, tasting.finish)
        parts += [find_taste_words(text) for text in texts if text]
        if tasting.flavor_tags:
            parts.append(tastes_of_tags(tasting.flavor_tags))
        if tasting.sensory_profile:
            parts.append(tastes_of_axes(tasting.sensory_profile))
    return taste_labels(merge_tastes(parts)) if parts else None


def _bottle(row: Any) -> StockBottle:
    return StockBottle(
        id=row.id,
        is_open=row.status == BottleStatus.OPEN,
        opened_on=row.opened_on,
        remaining_ratio=None if row.remaining_ml is None else row.remaining_ml / row.volume_ml,
        purchased_on=row.purchased_on,
    )


def _by_product(rows: Iterable[Any]) -> Mapping[uuid.UUID, Sequence[Any]]:
    groups: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for row in rows:
        groups[row.product_id].append(row)
    return groups


def _tell(
    products: Sequence[Any],
    prices: Iterable[Any],
    tastings: Iterable[Any],
    bottles: Iterable[Any],
    paths: Mapping[uuid.UUID, Sequence[str]],
    today: datetime.date,
) -> Story:
    paid = {row.product_id: row for row in prices}
    tasted, stock = _by_product(tastings), _by_product(bottles)
    drinks = []
    for row in products:
        price = paid.get(row.product_id)
        drinks.append(
            Drink(
                id=row.product_id,
                name=row.product_name,
                path=tuple(paths.get(row.category_id, ())),
                cover_id=row.cover_attachment_id,
                abv=None if row.abv is None else float(row.abv),
                rating=None if row.personal_rating is None else float(row.personal_rating),
                unit_price=float(price.per_100ml) if price else None,
                bottle_price=float(price.per_bottle) if price and price.per_bottle else None,
                paid_total=row.paid_total or Decimal(0),
                left_value=row.inventory_value_at_cost,
                finished=int(row.finished or 0),
                tastes=_tastes(row.note, tasted.get(row.product_id, ())),
                bottles=tuple(map(_bottle, stock.get(row.product_id, ()))),
            )
        )
    categories = {tuple(path): category_id for category_id, path in paths.items()}
    return tell_story(drinks, categories=categories, today=today)


async def get_story(session: AsyncSession, *, user_id: uuid.UUID) -> Story:
    """저장해 둔 결과 없이 지금 기록으로 계산한다."""
    products = await session.execute(
        product_stats_rows_query(user_id).add_columns(Product.note, Product.cover_attachment_id)
    )
    prices = await session.execute(paid_prices_query(user_id))
    tastings = await session.execute(
        select(
            TastingSession.product_id,
            TastingSession.note,
            TastingSession.nose,
            TastingSession.palate,
            TastingSession.finish,
            TastingSession.flavor_tags,
            TastingSession.sensory_profile,
        ).where(*tasting_conditions(user_id))
    )
    bottles = await session.execute(
        select(
            Sku.product_id,
            Sku.volume_ml,
            Purchase.purchased_on,
            Bottle.id,
            Bottle.status,
            Bottle.opened_on,
            Bottle.remaining_ml,
        )
        .select_from(Bottle)
        .join(Purchase, Purchase.id == Bottle.purchase_id)
        .join(Sku, Sku.id == Purchase.sku_id)
        .where(
            Bottle.user_id == user_id,
            Bottle.deleted_at.is_(None),
            Bottle.status.in_(IN_STOCK_STATUSES),
            Purchase.user_id == user_id,
            Purchase.deleted_at.is_(None),
            Sku.user_id == user_id,
            Sku.deleted_at.is_(None),
        )
    )
    paths = await category_path_map(session, user_id)
    # 글을 읽고 견주는 계산이 다른 요청을 막지 않게 한다.
    return await asyncio.to_thread(
        _tell, products.all(), prices.all(), tastings.all(), bottles.all(), paths, local_today()
    )
