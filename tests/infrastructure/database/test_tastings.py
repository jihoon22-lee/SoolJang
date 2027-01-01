"""병 상태 전이와 시음 세션 서비스 테스트 (v2.0: 10점 정수 평점, 비보유 시음 지원)."""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.tastings import (
    BottleTransitionError,
    InsufficientRemainingError,
    InvalidRatingError,
    TastingInput,
    finish_bottle,
    hand_over_bottle,
    list_tastings,
    open_bottle,
    record_tasting,
    reopen_bottle,
    summarize_tastings,
    unopen_bottle,
    validate_rating,
)
from sooljang.infrastructure.database.models import (
    Bottle,
    BottleStatus,
    Category,
    Product,
    Purchase,
    Sku,
)

USER_ID = uuid.UUID("00000000-0000-0000-0000-0000000000aa")
TODAY = datetime.date(2026, 7, 1)


@pytest_asyncio.fixture
async def bottle(session: AsyncSession) -> Bottle:
    """750ml 미개봉 병 하나."""
    category = Category(user_id=USER_ID, name="위스키", slug="whisky", sort_order=1)
    session.add(category)
    await session.flush()

    product = Product(
        user_id=USER_ID,
        name="테스트 위스키",
        normalized_name="테스트위스키",
        category_id=category.id,
    )
    session.add(product)
    await session.flush()

    sku = Sku(user_id=USER_ID, product_id=product.id, volume_ml=750)
    session.add(sku)
    await session.flush()

    purchase = Purchase(user_id=USER_ID, sku_id=sku.id, quantity=1)
    session.add(purchase)
    await session.flush()

    record = Bottle(user_id=USER_ID, purchase_id=purchase.id, label_no=1)
    session.add(record)
    await session.flush()
    return record


async def _ids_of(session: AsyncSession, bottle: Bottle) -> tuple[uuid.UUID, uuid.UUID]:
    purchase = await session.get(Purchase, bottle.purchase_id)
    assert purchase is not None
    sku = await session.get(Sku, purchase.sku_id)
    assert sku is not None
    return sku.product_id, sku.id


class TestRatingValidation:
    @pytest.mark.parametrize("value", [0, 1, 5, 10])
    def test_유효한_평점(self, value: int) -> None:
        assert validate_rating(value) == value

    def test_없는_평점은_통과한다(self) -> None:
        assert validate_rating(None) is None

    @pytest.mark.parametrize("value", [-1, 11, 100])
    def test_범위를_벗어나면_거부한다(self, value: int) -> None:
        with pytest.raises(InvalidRatingError, match="0 이상 10 이하"):
            validate_rating(value)

    def test_불리언은_거부한다(self) -> None:
        with pytest.raises(InvalidRatingError):
            validate_rating(True)


class TestOpenBottle:
    async def test_개봉하면_잔량이_규격_용량으로_초기화된다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        assert bottle.status == BottleStatus.OPEN
        assert bottle.opened_on == TODAY
        assert bottle.remaining_ml == 750

    async def test_잔량을_직접_지정할_수_있다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY, remaining_ml=500)
        assert bottle.remaining_ml == 500

    async def test_이미_개봉한_병은_다시_개봉할_수_없다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        with pytest.raises(BottleTransitionError, match="미개봉 병만"):
            await open_bottle(session, bottle)


class TestFinishBottle:
    async def test_소진하면_잔량이_0이_된다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        await finish_bottle(session, bottle, finished_on=TODAY + datetime.timedelta(days=30))
        assert bottle.status == BottleStatus.FINISHED
        assert bottle.remaining_ml == 0
        assert bottle.finished_on == TODAY + datetime.timedelta(days=30)

    async def test_미개봉_병도_바로_소진할_수_있다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await finish_bottle(session, bottle, finished_on=TODAY)
        assert bottle.status == BottleStatus.FINISHED
        assert bottle.opened_on == TODAY

    async def test_소진일이_개봉일보다_앞서면_거부한다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        with pytest.raises(BottleTransitionError, match="앞설 수 없습니다"):
            await finish_bottle(session, bottle, finished_on=TODAY - datetime.timedelta(days=1))

    async def test_내보낸_병은_소진할_수_없다(self, session: AsyncSession, bottle: Bottle) -> None:
        await hand_over_bottle(session, bottle, status=BottleStatus.GIFTED, on=TODAY)
        with pytest.raises(BottleTransitionError, match="이미 내보낸"):
            await finish_bottle(session, bottle)


class TestHandOverAndRevert:
    async def test_증여하면_잔량을_보존한다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY, remaining_ml=400)
        await hand_over_bottle(
            session, bottle, status=BottleStatus.GIFTED, note="친구에게", on=TODAY
        )
        assert bottle.status == BottleStatus.GIFTED
        assert bottle.remaining_ml == 400

    async def test_소진_되돌리기와_미개봉_되돌리기(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await finish_bottle(session, bottle, finished_on=TODAY)
        await reopen_bottle(session, bottle)
        assert bottle.status == BottleStatus.OPEN
        await unopen_bottle(session, bottle)
        assert bottle.status == BottleStatus.UNOPENED
        assert bottle.opened_on is None
        assert bottle.remaining_ml is None


class TestUnknownOpenedDate:
    """옛 자료의 병은 열려 있거나 비었어도 연 날을 모른다. 시음일로 지어내면 오늘 연 병이 된다."""

    async def _forget(
        self, session: AsyncSession, bottle: Bottle, status: BottleStatus = BottleStatus.OPEN
    ) -> None:
        bottle.status, bottle.opened_on, bottle.remaining_ml = status, None, None
        await session.flush()

    async def _taste(self, session: AsyncSession, bottle: Bottle, data: TastingInput) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=data,
        )

    @pytest.mark.parametrize("status", [BottleStatus.OPEN, BottleStatus.FINISHED])
    async def test_시음을_기록해도_연_날은_모르는_채로_둔다(
        self, session: AsyncSession, bottle: Bottle, status: BottleStatus
    ) -> None:
        await self._forget(session, bottle, status)
        await self._taste(session, bottle, TastingInput(tasted_on=TODAY, poured_ml=30))
        assert (bottle.status, bottle.opened_on) == (status, None)

    async def test_남은_양을_적어도_연_날은_모르는_채로_둔다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await self._forget(session, bottle)
        await self._taste(session, bottle, TastingInput(tasted_on=TODAY, bottle_remaining_ml=300))
        assert (bottle.remaining_ml, bottle.opened_on) == (300, None)

    async def test_비운_날만_적고_연_날은_모르는_채로_둔다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await self._forget(session, bottle)
        await finish_bottle(session, bottle, finished_on=TODAY)
        assert (bottle.finished_on, bottle.opened_on) == (TODAY, None)

        await reopen_bottle(session, bottle)
        assert (bottle.status, bottle.opened_on) == (BottleStatus.OPEN, None)

        await self._taste(session, bottle, TastingInput(tasted_on=TODAY, bottle_remaining_ml=0))
        assert (bottle.status, bottle.finished_on) == (BottleStatus.FINISHED, TODAY)
        assert bottle.opened_on is None


class TestRecordTasting:
    async def test_시음을_기록하면_잔량이_차감된다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=TastingInput(tasted_on=TODAY, poured_ml=30, rating=8),
        )
        assert bottle.remaining_ml == 720

    async def test_미개봉_병에_기록하면_자동으로_개봉된다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=TastingInput(tasted_on=TODAY, poured_ml=45),
        )
        assert bottle.status == BottleStatus.OPEN
        assert bottle.opened_on == TODAY
        assert bottle.remaining_ml == 705

    async def test_잔량을_초과하면_거부한다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY, remaining_ml=50)
        product_id, sku_id = await _ids_of(session, bottle)
        with pytest.raises(InsufficientRemainingError) as excinfo:
            await record_tasting(
                session,
                user_id=USER_ID,
                product_id=product_id,
                sku_id=sku_id,
                bottle=bottle,
                data=TastingInput(tasted_on=TODAY, poured_ml=500),
            )
        assert excinfo.value.remaining_ml == 50
        assert excinfo.value.requested_ml == 500
        assert bottle.remaining_ml == 50

    async def test_잔량을_정확히_비우면_소진_처리된다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        await open_bottle(session, bottle, opened_on=TODAY, remaining_ml=60)
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=TastingInput(tasted_on=TODAY, poured_ml=60),
        )
        assert bottle.remaining_ml == 0
        assert bottle.status == BottleStatus.FINISHED

    async def test_자동_소진을_끌_수_있다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY, remaining_ml=60)
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            bottle=bottle,
            data=TastingInput(tasted_on=TODAY, poured_ml=60),
            finish_if_empty=False,
        )
        assert bottle.remaining_ml == 0
        assert bottle.status == BottleStatus.OPEN

    async def test_병과_규격_없이도_비보유_한잔을_기록할_수_있다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        product_id, _ = await _ids_of(session, bottle)
        record = await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=None,
            data=TastingInput(tasted_on=TODAY, rating=9, place="위스키 바", flavor_tags=["바닐라"]),
        )
        assert record.bottle_id is None
        assert record.sku_id is None
        assert record.place == "위스키 바"
        assert record.flavor_tags == ["바닐라"]
        assert bottle.status == BottleStatus.UNOPENED

    async def test_내보낸_병은_기록할_수_없다(self, session: AsyncSession, bottle: Bottle) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        await hand_over_bottle(session, bottle, status=BottleStatus.SOLD, on=TODAY)
        with pytest.raises(BottleTransitionError, match="내보낸 병"):
            await record_tasting(
                session,
                user_id=USER_ID,
                product_id=product_id,
                sku_id=sku_id,
                bottle=bottle,
                data=TastingInput(tasted_on=TODAY, poured_ml=30),
            )

    async def test_잘못된_평점은_거부한다(self, session: AsyncSession, bottle: Bottle) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        with pytest.raises(InvalidRatingError):
            await record_tasting(
                session,
                user_id=USER_ID,
                product_id=product_id,
                sku_id=sku_id,
                data=TastingInput(tasted_on=TODAY, rating=11),
            )


class TestSummaryAndTimeline:
    async def test_평점_추이와_평균을_계산한다(self, session: AsyncSession, bottle: Bottle) -> None:
        await open_bottle(session, bottle, opened_on=TODAY)
        product_id, sku_id = await _ids_of(session, bottle)

        for offset, rating in ((0, 6), (30, 8), (60, 10)):
            await record_tasting(
                session,
                user_id=USER_ID,
                product_id=product_id,
                sku_id=sku_id,
                bottle=bottle,
                data=TastingInput(
                    tasted_on=TODAY + datetime.timedelta(days=offset),
                    poured_ml=30,
                    rating=rating,
                ),
            )

        summary = await summarize_tastings(session, user_id=USER_ID, sku_id=sku_id)
        assert summary.session_count == 3
        assert summary.rated_count == 3
        assert summary.average_rating == Decimal("8.0")
        assert summary.first_rating == 6
        assert summary.latest_rating == 10
        assert summary.rating_change == 4
        assert summary.total_poured_ml == 90

    async def test_평점_없는_세션은_평균에서_제외하고_타사용자_격리한다(
        self, session: AsyncSession, bottle: Bottle
    ) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            data=TastingInput(tasted_on=TODAY, rating=8),
        )
        await record_tasting(
            session,
            user_id=USER_ID,
            product_id=product_id,
            sku_id=sku_id,
            data=TastingInput(tasted_on=TODAY),
        )
        await record_tasting(
            session,
            user_id=uuid.uuid4(),
            product_id=product_id,
            sku_id=sku_id,
            data=TastingInput(tasted_on=TODAY, rating=1),
        )
        summary = await summarize_tastings(session, user_id=USER_ID, sku_id=sku_id)
        assert summary.session_count == 2
        assert summary.rated_count == 1
        assert summary.average_rating == Decimal("8.0")

    async def test_최근순_타임라인과_병_필터(self, session: AsyncSession, bottle: Bottle) -> None:
        product_id, sku_id = await _ids_of(session, bottle)
        for offset in (0, 20, 10):
            await record_tasting(
                session,
                user_id=USER_ID,
                product_id=product_id,
                sku_id=sku_id,
                bottle=bottle if offset == 0 else None,
                data=TastingInput(tasted_on=TODAY + datetime.timedelta(days=offset)),
            )
        timeline = await list_tastings(session, user_id=USER_ID, sku_id=sku_id)
        dates = [record.tasted_on for record in timeline]
        assert dates == sorted(dates, reverse=True)
        by_bottle = await list_tastings(session, user_id=USER_ID, bottle_id=bottle.id)
        assert len(by_bottle) == 1
