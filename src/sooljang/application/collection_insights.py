"""규격 단위 구매 근거와 시음에서 계산한 추천. 원본 기록으로부터 매번 파생한다."""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from decimal import Decimal
from statistics import median
from typing import Any, Literal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.api.errors import NotFoundError, ValidationFailedError
from sooljang.api.schemas.product import (
    PurchaseBasisOut,
    RecommendationFeedbackOut,
    SimilarProductOut,
)
from sooljang.application.products import category_path_map
from sooljang.application.tastings import tasting_conditions
from sooljang.application.write_locks import lock_user_writes
from sooljang.domain.flavor_taxonomy import SENSORY_AXES
from sooljang.domain.metrics import compute_effective_rating, quantize_money
from sooljang.domain.similarity import ProductTasteVector, rank_similar_products
from sooljang.infrastructure.database.models import (
    IN_STOCK_STATUSES,
    Bottle,
    Product,
    Purchase,
    RecommendationFeedback,
    Sku,
    TastingSession,
    Vendor,
)


def _live_ids(user_id: uuid.UUID) -> Any:
    return select(Product.id).where(Product.user_id == user_id, Product.deleted_at.is_(None))


async def purchase_basis(
    session: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID
) -> list[PurchaseBasisOut]:
    if not await session.scalar(_live_ids(user_id).where(Product.id == product_id)):
        raise NotFoundError("제품을 찾을 수 없습니다")
    rows = await session.execute(
        select(
            Sku.id.label("sku_id"),
            Sku.volume_ml,
            Purchase.id.label("purchase_id"),
            Purchase.unit_paid_price,
            Purchase.purchased_on,
            Vendor.name.label("vendor"),
        )
        .select_from(Sku)
        .outerjoin(
            Purchase,
            and_(
                Purchase.sku_id == Sku.id,
                Purchase.user_id == user_id,
                Purchase.deleted_at.is_(None),
            ),
        )
        .outerjoin(
            Vendor,
            and_(
                Vendor.id == Purchase.vendor_id,
                Vendor.user_id == user_id,
                Vendor.deleted_at.is_(None),
            ),
        )
        .where(Sku.product_id == product_id, Sku.user_id == user_id, Sku.deleted_at.is_(None))
        .order_by(
            Sku.volume_ml,
            Sku.id,
            Purchase.purchased_on.desc().nulls_last(),
            Purchase.created_at.desc(),
            Purchase.id.desc(),
        )
    )
    groups: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for row in rows:
        groups[row.sku_id].append(row)
    result = []
    for sid, group in groups.items():
        entries = [r for r in group if r.purchase_id is not None]
        paid = [r for r in entries if r.unit_paid_price is not None and r.unit_paid_price > 0]
        # 구매일 미상도 최저가·중앙값에는 포함한다. 최근 거래 날짜를 추정하지 않는다.
        last = next((r for r in paid if r.purchased_on is not None), None)
        lowest = min(paid, key=lambda r: r.unit_paid_price, default=None)
        result.append(
            PurchaseBasisOut(
                sku_id=sid,
                volume_ml=group[0].volume_ml,
                sample_count=len(paid),
                missing_count=sum(r.unit_paid_price is None for r in entries),
                free_count=sum(r.unit_paid_price == 0 for r in entries),
                median_price=quantize_money(median([r.unit_paid_price for r in paid]))
                if paid
                else None,
                min_price=lowest.unit_paid_price if lowest else None,
                min_date=lowest.purchased_on if lowest else None,
                min_vendor=lowest.vendor if lowest else None,
                recent_price=last.unit_paid_price if last else None,
                recent_date=last.purchased_on if last else None,
                recent_vendor=last.vendor if last else None,
            )
        )
    return result


async def similar_products(
    session: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID, limit: int
) -> list[SimilarProductOut]:
    live = (Product.user_id == user_id, Product.deleted_at.is_(None))
    current = (
        await session.execute(
            select(Product.id, Product.name, Product.category_id, Product.personal_rating).where(
                *live, Product.id == product_id
            )
        )
    ).one_or_none()
    if current is None:
        raise NotFoundError("제품을 찾을 수 없습니다")
    tastings = await session.stream(
        select(
            TastingSession.product_id,
            TastingSession.flavor_tags,
            TastingSession.sensory_profile,
            TastingSession.rating,
        )
        .where(*tasting_conditions(user_id))
        .execution_options(yield_per=128)
    )
    ratings: dict[uuid.UUID, list[int]] = defaultdict(list)
    tags: dict[uuid.UUID, set[str]] = defaultdict(set)
    sensory: dict[uuid.UUID, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    observations: Counter[uuid.UUID] = Counter()
    async for pid, flavors, axes, rating in tastings:
        if rating is not None:
            ratings[pid].append(rating)
        labels = [v.strip() for v in flavors or [] if isinstance(v, str) and v.strip()]
        tags[pid].update(labels)
        measured = False
        for axis, _ in SENSORY_AXES:
            value = axes.get(axis) if isinstance(axes, dict) else None
            if type(value) is int and 1 <= value <= 5:
                sensory[pid][axis].append(value)
                measured = True
        if labels or measured:
            observations[pid] += 1
    # 주종이 다르고 비교할 향미·감각이 없으면 점수는 항상 0이다.
    # 주종이 다르더라도 시음 기록이 있는 제품은 향미 비교 전에 잘라 내지 않는다.
    eligible = []
    if current.category_id is not None:
        eligible.append(Product.category_id == current.category_id)
    if observations[product_id]:
        eligible.append(
            Product.id.in_(
                select(TastingSession.product_id).where(
                    TastingSession.user_id == user_id, TastingSession.deleted_at.is_(None)
                )
            )
        )
    if not eligible:
        return []
    products = await session.stream(
        select(Product.id, Product.name, Product.category_id, Product.personal_rating)
        .where(*live, Product.id != product_id, or_(*eligible))
        .order_by(Product.id)
        .execution_options(yield_per=128)
    )

    def vector(
        pid: uuid.UUID, name: str, category: uuid.UUID | None, personal: int | None
    ) -> ProductTasteVector:
        effective = compute_effective_rating(personal, ratings.get(pid, []))
        return ProductTasteVector(
            product_id=pid,
            product_name=name,
            category_id=category,
            flavor_tags=frozenset(tags.get(pid, ())),
            sensory={axis: sum(vals) / len(vals) for axis, vals in sensory.get(pid, {}).items()},
            in_stock_count=0,
            effective_rating=float(effective) if effective is not None else None,
            sample_count=observations[pid],
        )

    target = vector(*current)
    vectors = {row.id: vector(*row) async for row in products}
    matches = rank_similar_products(target, vectors.values(), limit=limit)
    if not matches:
        return []
    ids = [m.product_id for m in matches]
    # 재고량과 대표 이미지는 매칭을 마친 후보에만 필요하다. 전체 가격 지표 집계를 피한다.
    stocks = dict(
        (
            await session.execute(
                select(Sku.product_id, func.count(Bottle.id))
                .select_from(Sku)
                .join(Purchase, Purchase.sku_id == Sku.id)
                .join(Bottle, Bottle.purchase_id == Purchase.id)
                .where(
                    Sku.product_id.in_(ids),
                    Sku.user_id == user_id,
                    Sku.deleted_at.is_(None),
                    Purchase.user_id == user_id,
                    Purchase.deleted_at.is_(None),
                    Bottle.user_id == user_id,
                    Bottle.deleted_at.is_(None),
                    Bottle.status.in_(IN_STOCK_STATUSES),
                )
                .group_by(Sku.product_id)
            )
        )
        .tuples()
        .all()
    )
    covers = dict(
        (
            await session.execute(
                select(Product.id, Product.cover_attachment_id).where(Product.id.in_(ids))
            )
        )
        .tuples()
        .all()
    )
    categories = await category_path_map(session, user_id)
    feedback = dict(
        (
            await session.execute(
                select(RecommendationFeedback.candidate_id, RecommendationFeedback.feedback).where(
                    RecommendationFeedback.user_id == user_id,
                    RecommendationFeedback.product_id == product_id,
                    RecommendationFeedback.candidate_id.in_(ids),
                )
            )
        )
        .tuples()
        .all()
    )
    result = []
    for match in matches:
        pid = match.product_id
        axes = vectors[pid].sensory
        category_id = vectors[pid].category_id
        result.append(
            SimilarProductOut(
                product_id=pid,
                product_name=match.product_name,
                category_path=categories.get(category_id, []) if category_id else [],
                cover_attachment_id=covers.get(pid),
                score=match.score,
                in_stock_count=int(stocks.get(pid, 0)),
                shared_flavors=list(match.shared_flavors),
                axis_differences={
                    k: round(axes[k] - v, 2) for k, v in target.sensory.items() if k in axes
                },
                effective_rating=Decimal(str(match.effective_rating))
                if match.effective_rating is not None
                else None,
                rating_count=len(ratings.get(pid, [])),
                feedback="helpful"
                if feedback.get(pid) == "helpful"
                else ("irrelevant" if feedback.get(pid) == "irrelevant" else None),
            )
        )
    return result


async def rate_recommendation(
    session: AsyncSession,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    candidate_id: uuid.UUID,
    feedback: Literal["helpful", "irrelevant"] | None,
) -> RecommendationFeedbackOut:
    if product_id == candidate_id:
        raise ValidationFailedError("같은 제품은 추천으로 평가할 수 없습니다")
    await lock_user_writes(session, user_id)
    active = _live_ids(user_id)
    owned = await session.scalars(active.where(Product.id.in_([product_id, candidate_id])))
    if len(owned.all()) != 2:
        raise NotFoundError("제품을 찾을 수 없습니다")
    row = await session.get(RecommendationFeedback, (user_id, product_id, candidate_id))
    if row is not None and feedback is None:
        await session.delete(row)
    elif row is not None and feedback is not None:
        row.feedback = feedback
    elif feedback is not None:
        session.add(
            RecommendationFeedback(
                user_id=user_id,
                product_id=product_id,
                candidate_id=candidate_id,
                feedback=feedback,
            )
        )
    await session.flush()
    counts = dict(
        (
            await session.execute(
                select(RecommendationFeedback.feedback, func.count())
                .where(
                    RecommendationFeedback.user_id == user_id,
                    RecommendationFeedback.product_id == product_id,
                    RecommendationFeedback.candidate_id.in_(active),
                )
                .group_by(RecommendationFeedback.feedback)
            )
        )
        .tuples()
        .all()
    )
    return RecommendationFeedbackOut(
        feedback=feedback, helpful=counts.get("helpful", 0), irrelevant=counts.get("irrelevant", 0)
    )
