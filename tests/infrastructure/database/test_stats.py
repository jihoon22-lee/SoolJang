"""통계 대시보드 집계 검증 (`application/stats.py`).

DB 를 직접 쓰는 함수라 `tests/application/` 이 아니라 `tests/infrastructure/database/` 의
`session`/`user_id` fixture 를 쓴다(`test_categories.py`·`test_metrics_parity.py` 와 같은
배치 관례).
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import event, update
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.categories import create_category
from sooljang.application.stats import (
    UNCATEGORIZED_LABEL,
    get_category_rollup,
    get_period_insights,
    get_pivot,
    get_rankings,
    get_rebuy_candidates,
    get_summary,
    get_timeseries,
)
from sooljang.clock import utc_now
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Product,
    Purchase,
    Sku,
    TastingSession,
    Vendor,
    VendorKind,
)
from sooljang.infrastructure.legacy.normalize import normalize_name_for_matching

pytestmark = pytest.mark.requires_db


async def _add_product(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    name: str,
    category_id: uuid.UUID | None = None,
    abv: str | None = None,
    personal_rating: int | str | None = None,
    volume_ml: int = 700,
    quantity: int = 1,
    unit_list_price: str | None = None,
    unit_paid_price: str | None = None,
    vendor_id: uuid.UUID | None = None,
    bottle_statuses: list[BottleStatus] | None = None,
) -> uuid.UUID:
    product = Product(
        user_id=user_id,
        name=name,
        normalized_name=normalize_name_for_matching(name),
        category_id=category_id,
        abv=Decimal(abv) if abv is not None else None,
        personal_rating=Decimal(personal_rating) if personal_rating is not None else None,
    )
    session.add(product)
    await session.flush()

    sku = Sku(user_id=user_id, product_id=product.id, volume_ml=volume_ml)
    session.add(sku)
    await session.flush()

    purchase = Purchase(
        user_id=user_id,
        sku_id=sku.id,
        vendor_id=vendor_id,
        quantity=quantity,
        unit_list_price=Decimal(unit_list_price) if unit_list_price is not None else None,
        unit_paid_price=Decimal(unit_paid_price) if unit_paid_price is not None else None,
    )
    session.add(purchase)
    await session.flush()

    for index, status in enumerate((bottle_statuses or []), start=1):
        session.add(
            Bottle(
                user_id=user_id,
                purchase_id=purchase.id,
                label_no=index,
                status=status,
                remaining_ml=0 if status is BottleStatus.FINISHED else None,
            )
        )
    await session.flush()
    return product.id


# --- 랭킹 --------------------------------------------------------------------


async def test_rankings_order_by_expected_basis(session: AsyncSession, user_id: uuid.UUID) -> None:
    """병당 가격·총 구매액·100ml당 가격 순위는 모두 실구매가를 기준으로 한다."""
    await _add_product(
        session,
        user_id,
        name="비쌈",
        quantity=1,
        unit_list_price="100000",
        unit_paid_price="90000",
    )
    await _add_product(
        session,
        user_id,
        name="쌈",
        quantity=1,
        unit_list_price="50000",
        unit_paid_price="95000",
    )

    rankings = await get_rankings(session, user_id=user_id, limit=10)

    # v2.0 실구매가 기준: "쌈"(95000)이 "비쌈"(90000)보다 위에 온다.
    assert [e.product_name for e in rankings.by_bottle_price] == ["쌈", "비쌈"]
    assert [e.product_name for e in rankings.by_total_spend] == ["쌈", "비쌈"]
    assert [e.product_name for e in rankings.by_price_per_100ml] == ["쌈", "비쌈"]


async def test_rankings_leave_zero_priced_products_out_of_price_rankings(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    """가격 미기록·0원 제품은 가격 순위에서 빠지고, 없는 평점은 평점 순위에서 빠진다."""
    await _add_product(session, user_id, name="선물", quantity=1)
    await _add_product(session, user_id, name="평점만", personal_rating=8, quantity=1)
    await _add_product(
        session, user_id, name="산 술", quantity=1, unit_list_price="10000", unit_paid_price="10000"
    )

    rankings = await get_rankings(session, user_id=user_id, limit=10)

    assert [e.product_name for e in rankings.by_price_per_100ml] == ["산 술"]
    assert [e.product_name for e in rankings.by_bottle_price] == ["산 술"]
    assert [e.product_name for e in rankings.by_total_spend] == ["산 술"]
    assert [e.product_name for e in rankings.by_personal_rating] == ["평점만"]


async def test_rankings_tie_break_by_id_is_stable(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    """같은 값이면 새로고침마다 순서가 바뀌지 않도록 id 로 순서를 고정한다."""
    ids = [
        await _add_product(
            session,
            user_id,
            name=f"동점{i}",
            quantity=1,
            unit_list_price="10000",
            unit_paid_price="10000",
        )
        for i in range(3)
    ]

    first = await get_rankings(session, user_id=user_id, limit=10)
    second = await get_rankings(session, user_id=user_id, limit=10)

    first_order = [e.product_id for e in first.by_price_per_100ml]
    second_order = [e.product_id for e in second.by_price_per_100ml]
    assert first_order == second_order
    assert set(first_order) == set(ids)


async def test_rankings_respect_limit(session: AsyncSession, user_id: uuid.UUID) -> None:
    for i in range(5):
        await _add_product(
            session,
            user_id,
            name=f"제품{i}",
            quantity=1,
            unit_list_price=str(10000 + i),
            unit_paid_price=str(10000 + i),
        )

    rankings = await get_rankings(session, user_id=user_id, limit=2)
    assert len(rankings.by_bottle_price) == 2


# --- 주종별 집계 ---------------------------------------------------------------


async def test_category_rollup_groups_to_top_level_ancestor(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    """손자 카테고리의 제품도 최상위 주종으로 롤업돼야 한다."""
    liquor = await create_category(session, user_id=user_id, name="양주")
    whisky = await create_category(session, user_id=user_id, name="위스키", parent_id=liquor.id)
    single_malt = await create_category(
        session, user_id=user_id, name="싱글몰트", parent_id=whisky.id
    )
    wine = await create_category(session, user_id=user_id, name="와인")

    await _add_product(
        session,
        user_id,
        name="글렌알라키",
        category_id=single_malt.id,
        quantity=1,
        unit_list_price="80000",
        unit_paid_price="80000",
    )
    await _add_product(
        session,
        user_id,
        name="레드와인",
        category_id=wine.id,
        quantity=2,
        unit_list_price="30000",
        unit_paid_price="30000",
    )
    await _add_product(session, user_id, name="미분류술", quantity=1)

    stats = await get_category_rollup(session, user_id=user_id)
    by_name = {stat.name: stat for stat in stats}

    assert by_name["양주"].bottle_count == 1
    assert by_name["양주"].category_id == liquor.id
    assert by_name["와인"].bottle_count == 2
    assert by_name[UNCATEGORIZED_LABEL].bottle_count == 1
    assert by_name[UNCATEGORIZED_LABEL].category_id is None


async def test_category_rollup_totals_and_averages(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    beer = await create_category(session, user_id=user_id, name="맥주")
    await _add_product(
        session,
        user_id,
        name="맥주A",
        category_id=beer.id,
        abv="5.0",
        personal_rating="4.0",
        volume_ml=500,
        quantity=2,
        unit_list_price="3000",
        unit_paid_price="2700",
    )
    await _add_product(
        session,
        user_id,
        name="맥주B",
        category_id=beer.id,
        abv="7.0",
        personal_rating="5.0",
        volume_ml=500,
        quantity=1,
        unit_list_price="4000",
        unit_paid_price="4000",
    )

    [beer_stat] = await get_category_rollup(session, user_id=user_id)

    assert beer_stat.bottle_count == 3
    assert beer_stat.total_spend == Decimal("9400.00")  # 실구매 총액: 2700*2 + 4000
    assert beer_stat.avg_abv == Decimal("6.0000")  # (5.0 + 7.0) / 2, 제품 단위 단순 평균
    assert beer_stat.avg_rating == Decimal("4.5000")


async def test_category_rollup_empty_when_no_products(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    assert await get_category_rollup(session, user_id=user_id) == []


# --- 전체 합계 -----------------------------------------------------------------


async def test_summary_matches_manual_totals(session: AsyncSession, user_id: uuid.UUID) -> None:
    vendor_a = Vendor(user_id=user_id, name="가게A", kind=VendorKind.BOTTLE_SHOP)
    vendor_b = Vendor(user_id=user_id, name="가게B", kind=VendorKind.MART)
    session.add_all([vendor_a, vendor_b])
    await session.flush()

    await _add_product(
        session,
        user_id,
        name="제품1",
        quantity=2,
        volume_ml=750,
        unit_list_price="20000",
        unit_paid_price="18000",
        vendor_id=vendor_a.id,
        bottle_statuses=[BottleStatus.FINISHED, BottleStatus.UNOPENED],
    )
    await _add_product(
        session,
        user_id,
        name="제품2(선물)",
        quantity=1,
        volume_ml=500,
        vendor_id=vendor_b.id,
        bottle_statuses=[BottleStatus.OPEN],
    )

    summary = await get_summary(session, user_id=user_id)

    assert summary.purchased_count == 3
    assert summary.consumed_count == 1
    assert summary.unopened_count == 1
    assert summary.opened_count == 1
    assert summary.total_volume_ml == 2 * 750 + 500
    assert summary.list_total == Decimal("40000.00")  # 가격 미기록(NULL)은 모수에서 제외(v2.0)
    assert summary.paid_total == Decimal("36000.00")
    assert summary.avg_list_price == Decimal("20000.00")
    assert summary.avg_paid_price == Decimal("18000.00")
    assert summary.vendor_count == 2


async def test_summary_empty_collection_returns_null_money_not_zero(
    session: AsyncSession, user_id: uuid.UUID
) -> None:
    """레코드가 하나도 없으면 금액은 0이 아니라 None이어야 한다(§5-D35)."""
    summary = await get_summary(session, user_id=user_id)

    assert summary.purchased_count == 0
    assert summary.list_total is None
    assert summary.avg_list_price is None
    assert summary.vendor_count == 0


async def test_summary_scopes_by_user(
    session: AsyncSession, user_id: uuid.UUID, other_user_id: uuid.UUID
) -> None:
    await _add_product(
        session, user_id, name="내 술", quantity=1, unit_list_price="10000", unit_paid_price="10000"
    )
    await _add_product(
        session,
        other_user_id,
        name="남의 술",
        quantity=1,
        unit_list_price="99999",
        unit_paid_price="99999",
    )

    summary = await get_summary(session, user_id=user_id)
    assert summary.purchased_count == 1
    assert summary.list_total == Decimal("10000.00")


async def test_stats_only_transfer_aggregate_rows_and_ignore_deleted_or_foreign_records(
    session: AsyncSession, user_id: uuid.UUID, other_user_id: uuid.UUID
) -> None:
    """같은 달·그룹의 여러 구매를 넣어도 DB에서 개별 제품·구매·시음 전부를 읽지 않는다."""
    day = date(2026, 6, 2)
    for i in range(14):
        owner = other_user_id if i == 12 else user_id
        product_id = await _add_product(
            session,
            owner,
            name=f"집계 검증 {i}",
            quantity=2,
            unit_paid_price="100" if i < 12 else "99999",
            bottle_statuses=[BottleStatus.FINISHED, BottleStatus.FINISHED],
        )
        session.add(TastingSession(user_id=owner, product_id=product_id, tasted_on=day, rating=9))
        if i == 13:
            await session.execute(
                update(Product).where(Product.id == product_id).values(deleted_at=utc_now())
            )
    await session.flush()
    await session.execute(update(Purchase).values(purchased_on=day))

    counts: list[int] = []
    connection = (await session.connection()).sync_connection

    def record_rows(_conn: Any, cursor: Any, *_args: Any) -> None:
        counts.append(cursor.rowcount)

    event.listen(connection, "after_cursor_execute", record_rows)
    try:
        summary = await get_summary(session, user_id=user_id)
        assert summary.purchased_count == 24 and summary.paid_total == Decimal("2400")
        assert summary.avg_personal_rating == Decimal("9")
        assert counts == [1]
        counts.clear()
        [category] = await get_category_rollup(session, user_id=user_id)
        assert category.product_count == 12
        assert counts == [1]
        counts.clear()
        [cell] = await get_pivot(
            session,
            user_id=user_id,
            row_dimension="country",
            column_dimension="vintage_decade",
            metric="paid_total",
        )
        assert cell.row_key is None and cell.column_key is None and cell.value == summary.paid_total
        assert counts == [1]
        counts.clear()
        [month] = await get_timeseries(session, user_id=user_id)
        assert month.bottle_count == 24 and month.tasting_count == 12
        assert counts == [1]
        counts.clear()
        period = await get_period_insights(session, user_id=user_id)
        assert period["purchases_count"] == 12 and period["monthly_series"] == [month]
        assert counts == [1, 1]
        counts.clear()
        rankings = await get_rankings(session, user_id=user_id, limit=1)
        assert rankings.by_total_spend[0].value == Decimal("200")
        assert counts == [5]
        counts.clear()
        candidates = await get_rebuy_candidates(session, user_id=user_id, limit=3)
        assert len(candidates) == 3 and all(row["consumed_count"] == 2 for row in candidates)
        assert counts == [3]
    finally:
        event.remove(connection, "after_cursor_execute", record_rows)
