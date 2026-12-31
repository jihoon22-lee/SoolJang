"""지금 가진 병에서 고르는 기준."""

import datetime
import uuid
from decimal import Decimal

from sooljang.domain.story import Drink, StockBottle, Story
from tests.domain.story.shelf import TODAY, bottle, drink, drinks, story


def _ago(days: int) -> datetime.date:
    return TODAY - datetime.timedelta(days=days)


def _said(found: Story) -> dict[str, list[tuple[str, str]]]:
    return {g.key: [(p.drink.name, p.reason) for p in g.picks.items] for g in found.now}


def _bottles(count: int, first: int = 1, **known: datetime.date) -> tuple[StockBottle, ...]:
    return tuple(bottle(first + i, **known) for i in range(count))


def test_opened_bottles_follow_the_same_advice_as_home() -> None:
    old = bottle(1, is_open=True, opened_on=_ago(9))
    older = bottle(2, is_open=True, opened_on=_ago(4))
    found = story(
        drink("오래 연 와인", "와인", rating=9, bottles=(bottle(3), old)),
        drink("며칠 연 와인", "와인", bottles=(older,)),
        drink("막 연 와인", "와인", rating=9, bottles=(bottle(4, is_open=True, opened_on=TODAY),)),
    )
    assert _said(found) == {
        "soon": [
            ("오래 연 와인", "개봉 9일 · 빠른 음용 권장"),
            ("며칠 연 와인", "개봉 4일 · 풍미 변화 참고"),
        ],
        "open": [("막 연 와인", "오늘 개봉")],
    }
    assert found.now[0].picks.items[0].bottle_id == uuid.UUID(int=1)


def test_the_most_urgent_of_several_open_bottles_is_offered() -> None:
    newer = bottle(1, is_open=True, opened_on=_ago(4))
    older = bottle(2, is_open=True, opened_on=_ago(9))
    for bottles in ((newer, older), (older, newer)):
        [group] = story(drink("두 병 연 와인", "와인", bottles=bottles)).now
        assert group.picks.items[0].reason == "개봉 9일 · 빠른 음용 권장"
        assert group.picks.items[0].bottle_id == older.id


def test_a_nearly_empty_spirit_opened_long_ago_is_also_first() -> None:
    low = bottle(1, is_open=True, opened_on=_ago(200), remaining_ratio=0.2)
    full = bottle(2, is_open=True, opened_on=_ago(200), remaining_ratio=0.9)
    found = story(
        drink("바닥", "위스키", rating=8, bottles=(low,)),
        drink("가득", "위스키", rating=8, bottles=(full,)),
    )
    assert _said(found) == {
        "soon": [("바닥", "개봉 200일 · 저잔량 산화 참고")],
        "open": [("가득", "개봉 200일")],
    }


def test_open_liked_bottles_come_best_first_with_the_oldest_open_bottle() -> None:
    first, second = bottle(5, is_open=True, opened_on=_ago(3)), bottle(1, is_open=True)
    found = story(
        drink("여덟", "위스키", rating=8, bottles=(second, first, bottle(9))),
        drink("열", "위스키", rating=10, bottles=(bottle(2, is_open=True),)),
        drink("내일", "위스키", rating=9, bottles=(bottle(4, is_open=True, opened_on=_ago(-1)),)),
        drink("일곱", "위스키", rating=7, bottles=(bottle(3, is_open=True),)),
    )
    assert _said(found) == {
        "open": [("열", "열어 둔 병"), ("내일", "열어 둔 병"), ("여덟", "개봉 3일")]
    }
    assert found.now[0].picks.items[2].bottle_id == first.id


def test_an_open_bottle_comes_before_older_unopened_ones() -> None:
    kept = bottle(1, purchased_on=_ago(900))
    opened = bottle(2, is_open=True, opened_on=_ago(3))
    [group] = story(drink("둘 다 있음", "위스키", rating=9, bottles=(kept, opened))).now
    assert (group.key, group.picks.items[0].bottle_id) == ("open", opened.id)


def test_unrated_stock_is_ordered_by_ratings_of_similar_drinks() -> None:
    def waiting(name: str, price: float | None, *bottles: StockBottle) -> Drink:
        cost = Decimal(50_000)
        return drink(
            name, "위스키", unit_price=price, bottles=bottles, paid_total=cost, left_value=cost
        )

    found = story(
        drinks([8] * 5, "위스키", unit_price=20_000.0),
        drinks([5] * 5, "위스키", "싼 종류", unit_price=4_000.0),
        waiting("싼 술", 4_000.0, *_bottles(4)),
        waiting("비싼 술", 20_000.0, *_bottles(2)),
        waiting("값 모름", None, *_bottles(3)),
        waiting("연 병", None, bottle(8, is_open=True)),
        waiting("새 술 한 병", 20_000.0, bottle(9)),
    )
    assert _said(found) == {
        "unrated": [
            ("비싼 술", "2병 · 비슷한 값의 위스키 5종 평균 8점"),
            ("싼 술", "4병 · 비슷한 값의 위스키 5종 평균 5점"),
            ("값 모름", "3병"),
            ("연 병", "1병"),
        ]
    }
    # 권하지 않은 한 병짜리도 아직 점수가 없는 술의 수와 값에는 넣는다.
    assert found.now[0].note == (
        "점수가 없는 보유 술 5종(산 값 250,000원) 가운데 두 병 이상 있거나 열어 둔 술입니다."
    )


def test_the_cost_of_unrated_stock_covers_only_recorded_prices() -> None:
    known = drink(
        "값 적음",
        "위스키",
        bottles=_bottles(2),
        paid_total=Decimal(30_000),
        left_value=Decimal(90_000),
    )
    gift = drink("선물", "위스키", bottles=_bottles(2), left_value=Decimal(0))
    unknown = drink("값 모름", "위스키", bottles=_bottles(2))
    tail = " 가운데 두 병 이상 있거나 열어 둔 술입니다."
    assert [
        story(*shelf).now[0].note for shelf in ([known], [known, gift, unknown], [unknown])
    ] == [
        f"점수가 없는 보유 술 1종(산 값 30,000원){tail}",
        f"점수가 없는 보유 술 3종(값을 적은 2종의 산 값 30,000원){tail}",
        f"점수가 없는 보유 술 1종{tail}",
    ]


def test_liked_stock_and_piled_beer_are_separate_groups() -> None:
    known = _bottles(4, 10, purchased_on=_ago(60)) + _bottles(2, 20, purchased_on=_ago(90))
    found = story(
        drink("좋아하는 맥주", "맥주", rating=8, bottles=_bottles(2)),
        drink("한 병뿐", "맥주", rating=9, bottles=_bottles(1)),
        drink("쌓인 맥주", "맥주", rating=6, bottles=_bottles(3) + known),
        drink("날짜 모름", "맥주", rating=6, bottles=_bottles(6)),
        drink("조금 남음", "맥주", rating=6, bottles=_bottles(5)),
        drink("쌓인 소주", "소주", rating=6, bottles=_bottles(12)),
    )
    assert _said(found) == {
        "stocked": [("좋아하는 맥주", "2병")],
        "beer": [("쌓인 맥주", "9병 · 3월 17일에 산 병부터"), ("날짜 모름", "6병")],
    }
    beers = found.now[1]
    assert beers.note == (
        "안 딴 맥주는 모두 23병입니다. 산 날을 아는 6병은 3월 17일부터 산 것입니다."
    )
    assert beers.picks.items[0].bottle_id == uuid.UUID(int=20)
    last_year = _bottles(6, purchased_on=_ago(200))
    [old] = story(drink("작년 맥주", "맥주", rating=6, bottles=last_year)).now
    assert old.picks.items[0].reason == "6병 · 2025년 11월 27일에 산 병부터"
    unknown = story(drink("날짜 모름", "맥주", rating=6, bottles=_bottles(6)))
    assert unknown.now[0].note == "안 딴 맥주는 모두 6병입니다."


def test_long_lists_keep_the_full_count() -> None:
    shelf = [drink(f"술 {i:02d}", "위스키", rating=8, bottles=_bottles(2)) for i in range(35)]
    [group] = story(shelf).now
    assert (group.picks.total, len(group.picks.items)) == (35, 30)
