"""제품 조회·필터·검색 서비스 (v2.0: 통합 10점 평점, 태그·보관위치 필터)."""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Numeric, Select, cast, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload, selectinload

from sooljang.api.errors import ConflictError, NotFoundError, ValidationFailedError
from sooljang.application.categories import descendant_ids_query, load_tree
from sooljang.application.history import set_deletion
from sooljang.application.parties import find_producer_for_write
from sooljang.application.skus import load_live_sku_for_write
from sooljang.domain.metrics import (
    compute_value_for_money,
    quantize_money,
    quantize_rating,
    quantize_ratio,
)
from sooljang.domain.search import search_rank
from sooljang.infrastructure.database.metrics_sql import (
    product_metrics_query,
    product_tasting_rating_query,
    sku_metrics_query,
)
from sooljang.infrastructure.database.models import (
    IN_STOCK_STATUSES,
    Bottle,
    Category,
    Producer,
    Product,
    ProductTag,
    ProductVariety,
    Purchase,
    Sku,
    Tag,
    TastingSession,
    Variety,
)
from sooljang.infrastructure.database.purchase_filter_sql import (
    PRICE_FIELDS,
    PurchaseScope,
    matching_price_metrics_query,
)
from sooljang.infrastructure.legacy.normalize import (
    normalize_name_for_matching,
    product_name_key_error,
)
from sooljang.infrastructure.legacy.varieties import normalize_varieties

SortKey = Literal[
    "name",
    "created_at",
    "updated_at",
    "abv",
    "vintage",
    "personal_rating",
    "avg_list_price",
    "avg_paid_price",
    "price_per_100ml",
    "paid_total",
    "in_stock_count",
    "purchased_count",
]

_PRODUCT_SORT_COLUMNS = {
    "name": Product.name,
    "created_at": Product.created_at,
    "updated_at": Product.updated_at,
    "abv": Product.abv,
    "vintage": Product.vintage,
}

_METRIC_SORT_KEYS = {
    "avg_list_price": "avg_list_price",
    "avg_paid_price": "avg_paid_price",
    "price_per_100ml": "price_per_100ml",
    "paid_total": "paid_total",
    "in_stock_count": "in_stock",
    "purchased_count": "purchased_count",
}


@dataclass(frozen=True, slots=True)
class ProductFilters:
    q: str | None = None
    category_id: uuid.UUID | None = None
    include_descendants: bool = True
    country: str | None = None
    abv_min: Decimal | None = None
    abv_max: Decimal | None = None
    vintage_min: int | None = None
    vintage_max: int | None = None
    rating_min: Decimal | None = None
    in_stock: bool | None = None
    vendor_id: uuid.UUID | None = None
    volume_ml: int | None = None
    variety: str | None = None
    tag_id: uuid.UUID | None = None
    storage_location_id: uuid.UUID | None = None
    price_per_100ml_min: Decimal | None = None
    price_per_100ml_max: Decimal | None = None
    purchased_on_min: date | None = None
    purchased_on_max: date | None = None

    @property
    def purchase_scope(self) -> PurchaseScope:
        return PurchaseScope(
            volume_ml=self.volume_ml,
            vendor_id=self.vendor_id,
            purchased_on_min=self.purchased_on_min,
            purchased_on_max=self.purchased_on_max,
            in_stock=self.in_stock,
        )


async def _category_scope(
    session: AsyncSession, category_id: uuid.UUID, include_descendants: bool
) -> list[uuid.UUID]:
    if not include_descendants:
        return [category_id]
    rows = await session.execute(descendant_ids_query(category_id))
    ids = list(rows.scalars().all())
    return ids or [category_id]


async def matching_product_ids(
    session: AsyncSession, user_id: uuid.UUID, query: str
) -> list[uuid.UUID]:
    # UUID·별칭 배열을 전부 펼쳐 보관하면 큰 컬렉션에서 GC가 검색을 오래 멈춘다.
    # 조회 범위는 유지하고 페이지 후보를 만드는 동안 한 묶음만 메모리에 둔다.
    names = await session.stream(
        select(Product.id, Product.name, Product.name_en, Product.search_aliases)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
        .execution_options(yield_per=128)
    )
    ordered: list[tuple[int, str, uuid.UUID]] = []
    async for batch in names.partitions():
        for pid, name, name_en, aliases in batch:
            alternatives = tuple(aliases or ())
            if name_en:
                alternatives += (name_en,)
            rank = search_rank(name, alternatives, query)
            if rank is not None:
                ordered.append((rank, name.casefold(), pid))
    return [row[2] for row in sorted(ordered)]


async def build_product_query(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    filters: ProductFilters,
    product_ids: Sequence[uuid.UUID] | None = None,
) -> tuple[Select[Any], Any, Any, Any]:
    metrics = (
        product_metrics_query(user_id, product_ids=product_ids)
        .cte("metrics")
        .prefix_with("MATERIALIZED")
    )
    ratings_query = product_tasting_rating_query(user_id)
    if product_ids is not None:
        ratings_query = ratings_query.where(TastingSession.product_id.in_(product_ids))
    tasting_ratings = ratings_query.subquery("tasting_ratings")
    effective_rating = func.coalesce(
        cast(Product.personal_rating, Numeric(4, 1)),
        tasting_ratings.c.avg_tasting_rating,
    )

    statement = (
        select(
            Product,
            metrics,
            effective_rating.label("effective_rating"),
            tasting_ratings.c.avg_tasting_rating.label("avg_tasting_rating"),
            func.coalesce(tasting_ratings.c.tasting_count, literal(0)).label("tasting_count"),
        )
        .outerjoin(metrics, metrics.c.product_id == Product.id)
        .outerjoin(tasting_ratings, tasting_ratings.c.product_id == Product.id)
        .where(Product.user_id == user_id, Product.deleted_at.is_(None))
    )

    scope = filters.purchase_scope
    if (
        scope.purchased_on_min is not None
        and scope.purchased_on_max is not None
        and scope.purchased_on_min > scope.purchased_on_max
    ):
        raise ValidationFailedError("구매일 하한은 상한보다 늦을 수 없습니다")
    price_metrics = metrics
    if scope.active:
        price_metrics = (
            matching_price_metrics_query(user_id, scope)
            .cte("matching_prices")
            .prefix_with("MATERIALIZED")
        )
        statement = statement.outerjoin(price_metrics, price_metrics.c.product_id == Product.id)
        statement = statement.add_columns(
            *[price_metrics.c[name].label(f"filtered_{name}") for name in PRICE_FIELDS],
            func.coalesce(price_metrics.c.in_stock, literal(0)).label("filtered_stock_count"),
        )
        if scope.requires_purchase or scope.volume_ml is not None:
            statement = statement.where(price_metrics.c.product_id.is_not(None))

    if product_ids is not None:
        statement = statement.where(Product.id.in_(product_ids))
    elif filters.q:
        matching_ids = await matching_product_ids(session, user_id, filters.q)
        statement = statement.where(Product.id.in_(matching_ids))

    if filters.category_id is not None:
        cat_scope = await _category_scope(session, filters.category_id, filters.include_descendants)
        statement = statement.where(Product.category_id.in_(cat_scope))

    if filters.country:
        statement = statement.where(Product.country == filters.country)
    if filters.abv_min is not None:
        statement = statement.where(Product.abv >= filters.abv_min)
    if filters.abv_max is not None:
        statement = statement.where(Product.abv <= filters.abv_max)
    if filters.vintage_min is not None:
        statement = statement.where(Product.vintage >= filters.vintage_min)
    if filters.vintage_max is not None:
        statement = statement.where(Product.vintage <= filters.vintage_max)
    if filters.rating_min is not None:
        statement = statement.where(effective_rating >= filters.rating_min)

    if filters.in_stock is True:
        statement = statement.where(func.coalesce(price_metrics.c.in_stock, 0) > 0)
    elif filters.in_stock is False and filters.storage_location_id is None:
        statement = statement.where(func.coalesce(price_metrics.c.in_stock, 0) == 0)

    if filters.price_per_100ml_min is not None:
        statement = statement.where(price_metrics.c.price_per_100ml >= filters.price_per_100ml_min)
    if filters.price_per_100ml_max is not None:
        statement = statement.where(price_metrics.c.price_per_100ml <= filters.price_per_100ml_max)

    if filters.variety:
        statement = statement.where(
            Product.id.in_(
                select(ProductVariety.product_id)
                .join(Variety, Variety.id == ProductVariety.variety_id)
                .where(
                    ProductVariety.user_id == user_id,
                    ProductVariety.deleted_at.is_(None),
                    Variety.user_id == user_id,
                    Variety.deleted_at.is_(None),
                    Variety.name.ilike(f"%{filters.variety.strip()}%"),
                )
            )
        )

    if filters.tag_id is not None:
        statement = statement.where(
            Product.id.in_(
                select(ProductTag.product_id).where(
                    ProductTag.tag_id == filters.tag_id,
                    ProductTag.user_id == user_id,
                    ProductTag.deleted_at.is_(None),
                )
            )
        )

    if filters.storage_location_id is not None:
        # 위치·구매 조건·재고는 같은 병에서 만족해야 한다.
        located = (
            select(Sku.product_id)
            .join(Purchase, Purchase.sku_id == Sku.id)
            .join(Bottle, Bottle.purchase_id == Purchase.id)
            .where(
                Bottle.user_id == user_id,
                Bottle.deleted_at.is_(None),
                Bottle.storage_location_id == filters.storage_location_id,
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
                Sku.user_id == user_id,
                Sku.deleted_at.is_(None),
            )
        )
        if filters.in_stock is not None:
            located = located.where(
                Bottle.status.in_(IN_STOCK_STATUSES)
                if filters.in_stock
                else Bottle.status.not_in(IN_STOCK_STATUSES)
            )
        if scope.volume_ml is not None:
            located = located.where(Sku.volume_ml == scope.volume_ml)
        if scope.vendor_id is not None:
            located = located.where(Purchase.vendor_id == scope.vendor_id)
        if scope.purchased_on_min is not None:
            located = located.where(Purchase.purchased_on >= scope.purchased_on_min)
        if scope.purchased_on_max is not None:
            located = located.where(Purchase.purchased_on <= scope.purchased_on_max)
        statement = statement.where(Product.id.in_(located))

    statement = statement.options(
        lazyload(Product.category),
        lazyload(Product.producer),
        selectinload(Product.skus),
        selectinload(Product.varieties).selectinload(ProductVariety.variety),
        selectinload(Product.product_tags).selectinload(ProductTag.tag),
    )
    return statement, metrics, price_metrics, effective_rating


def sort_column_for(key: SortKey, metrics: Any, effective_rating: Any) -> Any:
    if key == "personal_rating":
        return effective_rating
    if key in _PRODUCT_SORT_COLUMNS:
        return _PRODUCT_SORT_COLUMNS[key]
    column = metrics.c[_METRIC_SORT_KEYS[key]]
    if key in {"purchased_count", "in_stock_count"}:
        return func.coalesce(column, literal(0))
    return column


async def load_product(
    session: AsyncSession, *, user_id: uuid.UUID, product_id: uuid.UUID, for_update: bool = False
) -> Product:
    query = (
        select(Product)
        .where(
            Product.id == product_id,
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
        .options(
            selectinload(Product.skus),
            selectinload(Product.varieties).selectinload(ProductVariety.variety),
            selectinload(Product.product_tags).selectinload(ProductTag.tag),
        )
    )
    if for_update:
        query = query.with_for_update(key_share=True).execution_options(populate_existing=True)
    product = await session.scalar(query)
    if product is None:
        raise NotFoundError(f"제품을 찾을 수 없습니다: {product_id}")
    return product


async def load_sku(
    session: AsyncSession, *, user_id: uuid.UUID, sku_id: uuid.UUID, for_update: bool = False
) -> Sku:
    if for_update:
        return await load_live_sku_for_write(session, user_id=user_id, sku_id=sku_id)
    sku = await session.scalar(
        select(Sku)
        .join(Product, Product.id == Sku.product_id)
        .where(
            Sku.id == sku_id,
            Sku.user_id == user_id,
            Sku.deleted_at.is_(None),
            Product.user_id == user_id,
            Product.deleted_at.is_(None),
        )
    )
    if sku is None:
        raise NotFoundError(f"규격을 찾을 수 없습니다: {sku_id}")
    return sku


async def category_path_map(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[uuid.UUID, list[str]]:
    nodes = await load_tree(session, user_id)
    return {node.id: list(node.path) for node in nodes}


async def producer_name_map(session: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, str]:
    rows = await session.execute(
        select(Producer.id, Producer.name).where(
            Producer.user_id == user_id, Producer.deleted_at.is_(None)
        )
    )
    return {row[0]: row[1] for row in rows}


async def resolve_variety_ids(
    session: AsyncSession, *, user_id: uuid.UUID, names: list[str]
) -> list[uuid.UUID]:
    resolved: list[uuid.UUID] = []
    for item in normalize_varieties(names):
        existing = await session.scalar(
            select(Variety).where(
                Variety.user_id == user_id,
                Variety.name == item.name,
                Variety.deleted_at.is_(None),
            )
        )
        if existing is None:
            existing = Variety(user_id=user_id, name=item.name)
            session.add(existing)
            await session.flush()
        resolved.append(existing.id)
    return resolved


async def resolve_tag_ids(
    session: AsyncSession, *, user_id: uuid.UUID, names: list[str]
) -> list[uuid.UUID]:
    seen: set[str] = set()
    resolved: list[uuid.UUID] = []
    for raw in names:
        clean = raw.strip().lstrip("#").strip()
        if not clean or clean.lower() in seen:
            continue
        seen.add(clean.lower())
        existing = await session.scalar(
            select(Tag).where(
                Tag.user_id == user_id,
                func.lower(Tag.name) == clean.lower(),
                Tag.deleted_at.is_(None),
            )
        )
        if existing is None:
            existing = Tag(user_id=user_id, name=clean[:80])
            session.add(existing)
            await session.flush()
        resolved.append(existing.id)
    return resolved


async def resolve_producer_id(session: AsyncSession, *, user_id: uuid.UUID, name: str) -> uuid.UUID:
    normalized = name.strip()
    existing = await find_producer_for_write(session, user_id, normalized)
    if existing is not None:
        existing.deleted_at = None
        return existing.id
    producer = Producer(user_id=user_id, name=normalized)
    session.add(producer)
    await session.flush()
    return producer.id


async def ensure_producer_exists(
    session: AsyncSession, *, user_id: uuid.UUID, producer_id: uuid.UUID | None
) -> None:
    if producer_id is None:
        return
    found = await session.scalar(
        select(Producer.id).where(
            Producer.id == producer_id,
            Producer.user_id == user_id,
            Producer.deleted_at.is_(None),
        )
    )
    if found is None:
        raise NotFoundError(f"생산자를 찾을 수 없습니다: {producer_id}")


async def soft_delete_product(session: AsyncSession, product: Product) -> None:
    if product.deleted_at is not None:
        return
    now = datetime.datetime.now(datetime.UTC)
    product.deleted_at = now
    skus = list(
        await session.scalars(
            select(Sku).where(
                Sku.user_id == product.user_id,
                Sku.product_id == product.id,
                Sku.deleted_at.is_(None),
            )
        )
    )
    sku_ids = [sku.id for sku in skus]
    for sku in skus:
        sku.deleted_at = now
    if sku_ids:
        purchases = list(
            await session.scalars(
                select(Purchase).where(
                    Purchase.user_id == product.user_id,
                    Purchase.sku_id.in_(sku_ids),
                    Purchase.deleted_at.is_(None),
                )
            )
        )
        purchase_ids = [purchase.id for purchase in purchases]
        for purchase in purchases:
            set_deletion(session, purchase, now, source="product")
        if purchase_ids:
            bottles = await session.scalars(
                select(Bottle).where(
                    Bottle.user_id == product.user_id,
                    Bottle.purchase_id.in_(purchase_ids),
                    Bottle.deleted_at.is_(None),
                )
            )
            for bottle in bottles:
                set_deletion(session, bottle, now, source="product")
    # 제품 삭제 시 연관 시음·태그·품종 링크도 함께 soft delete 해 통계·캘린더·태그 오염을 막는다.
    from sooljang.infrastructure.database.models import TastingSession

    tastings = await session.scalars(
        select(TastingSession).where(
            TastingSession.user_id == product.user_id,
            TastingSession.product_id == product.id,
            TastingSession.deleted_at.is_(None),
        )
    )
    for tasting in tastings:
        set_deletion(session, tasting, now, source="product")
    tag_links = await session.scalars(
        select(ProductTag).where(
            ProductTag.product_id == product.id, ProductTag.deleted_at.is_(None)
        )
    )
    for tag_link in tag_links:
        tag_link.deleted_at = now
    variety_links = await session.scalars(
        select(ProductVariety).where(
            ProductVariety.product_id == product.id, ProductVariety.deleted_at.is_(None)
        )
    )
    for variety_link in variety_links:
        variety_link.deleted_at = now
    await session.flush()


async def ensure_category_exists(
    session: AsyncSession, *, user_id: uuid.UUID, category_id: uuid.UUID | None
) -> None:
    if category_id is None:
        return
    found = await session.scalar(
        select(Category.id).where(
            Category.id == category_id,
            Category.user_id == user_id,
            Category.deleted_at.is_(None),
        )
    )
    if found is None:
        raise NotFoundError(f"카테고리를 찾을 수 없습니다: {category_id}")


async def sku_summaries_for_products(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    products: Sequence[Product],
    effective_ratings: dict[uuid.UUID, Decimal | None] | None = None,
) -> dict[uuid.UUID, list[dict[str, Any]]]:
    if not products:
        return {}
    ratings = effective_ratings or {
        p.id: (Decimal(p.personal_rating) if p.personal_rating is not None else None)
        for p in products
    }
    metrics = sku_metrics_query(user_id, product_ids=list(ratings)).subquery("visible_sku_metrics")
    rows = await session.execute(
        select(metrics)
        .where(metrics.c.product_id.in_(ratings))
        .order_by(
            metrics.c.product_id,
            (metrics.c.in_stock > 0).desc(),
            metrics.c.volume_ml,
            metrics.c.sku_id,
        )
    )
    summaries: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for row in rows:
        summaries.setdefault(row.product_id, []).append(
            {
                "sku_id": row.sku_id,
                "volume_ml": row.volume_ml,
                "metrics": metrics_from_row(row, effective_rating=ratings[row.product_id]),
            }
        )
    return summaries


def filtered_prices_from_row(row: Any) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in PRICE_FIELDS:
        value = getattr(row, f"filtered_{name}", None)
        if name in {"purchased_count", "total_volume_ml"}:
            result[name] = int(value or 0)
        elif name == "discount_rate":
            result[name] = _ratio(value)
        else:
            result[name] = _money(value)
    return result


def metrics_from_row(row: Any, *, effective_rating: Decimal | None = None) -> dict[str, Any]:
    if row is None or getattr(row, "product_id", None) is None:
        return {}
    price_per_100ml = _money(row.price_per_100ml)
    return {
        "purchased_count": int(row.purchased_count or 0),
        "consumed_count": int(row.finished or 0),
        "in_stock_count": int(row.in_stock or 0),
        "unopened_count": int(row.unopened or 0),
        "opened_count": int(row.open or 0),
        "gifted_count": int(row.gifted or 0),
        "sold_count": int(row.sold or 0),
        "avg_list_price": _money(row.avg_list_price),
        "avg_paid_price": _money(row.avg_paid_price),
        "price_per_100ml": price_per_100ml,
        "price_per_100ml_paid": _money(row.price_per_100ml_paid),
        "price_per_100ml_list": _money(getattr(row, "price_per_100ml_list", None)),
        "list_total": _money(row.list_total),
        "paid_total": _money(row.paid_total),
        "discount_rate": _ratio(row.discount_rate),
        "total_volume_ml": int(row.total_volume_ml or 0),
        "inventory_value_at_cost": _money(row.inventory_value_at_cost),
        "value_for_money": compute_value_for_money(effective_rating, price_per_100ml),
    }


def _money(value: Any) -> Decimal | None:
    return None if value is None else quantize_money(Decimal(str(value)))


def _ratio(value: Any) -> Decimal | None:
    return None if value is None else quantize_ratio(Decimal(str(value)))


def _rating(value: Any) -> Decimal | None:
    return None if value is None else quantize_rating(Decimal(str(value)))


def normalized_name_of(name: str) -> str:
    normalized = normalize_name_for_matching(name)
    if error := product_name_key_error(normalized):
        raise ValidationFailedError(error)
    return normalized


async def ensure_unique_product_name(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    name: str,
    vintage: int | None,
    abv: Decimal | None,
    excluding: uuid.UUID | None = None,
) -> str:
    """수정 시에는 변경되지 않은 값도 포함해 등록과 같은 제품 판정 키를 검사한다."""
    key = normalized_name_of(name)
    stmt = select(Product.id).where(
        Product.user_id == user_id,
        Product.deleted_at.is_(None),
        Product.normalized_name == key,
        Product.vintage == vintage,
        Product.abv == abv,
    )
    if excluding is not None:
        stmt = stmt.where(Product.id != excluding)
    if await session.scalar(stmt) is not None:
        raise ConflictError("같은 이름·빈티지·도수의 제품이 이미 있습니다")
    return key
