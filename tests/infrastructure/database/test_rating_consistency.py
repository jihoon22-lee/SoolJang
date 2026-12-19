"""0~10점 네 번 시음의 모든 중복 조합에 대해 대표 평점이 모든 화면에서 일치한다."""

import uuid
from datetime import date
from itertools import combinations_with_replacement

import pytest
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.collection_insights import similar_products
from sooljang.domain.metrics import compute_effective_rating
from sooljang.infrastructure.database.metrics_sql import product_tasting_rating_query
from sooljang.infrastructure.database.models import Product, TastingSession

pytestmark = pytest.mark.requires_db


async def test_rating_parity_over_all_1001_four_tasting_combinations(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    target = uuid.uuid4()
    cases = {uuid.uuid4(): rates for rates in combinations_with_replacement(range(11), 4)}
    rows = {**cases, target: (5, 5, 5, 5)}
    await session.execute(
        insert(Product),
        [
            {"user_id": user_id, "id": pid, "name": str(pid), "normalized_name": str(pid)}
            for pid in rows
        ],
    )
    await session.execute(
        insert(TastingSession),
        [
            {
                "user_id": user_id,
                "product_id": pid,
                "tasted_on": date(2026, 12, day),
                "rating": rating,
                "flavor_tags": ["합성 표본"],
            }
            for pid, rates in rows.items()
            for day, rating in enumerate(rates, 1)
        ],
    )

    expected = {pid: compute_effective_rating(None, ratings) for pid, ratings in cases.items()}
    product_ratings = {
        r.product_id: r.avg_tasting_rating
        for r in await session.execute(product_tasting_rating_query(user_id))
        if r.product_id != target
    }
    candidates = await similar_products(session, user_id, target, len(cases))
    assert len(expected) == len(candidates) == 1001
    assert all(record.rating_count == 4 for record in candidates)
    assert product_ratings == expected
    assert {r.product_id: r.effective_rating for r in candidates} == expected
