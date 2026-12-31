"""비슷한 값끼리 견주는 기준과 쓴 돈·남은 술."""

from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from sooljang.domain.story import Drink, Picks
from tests.domain.story.shelf import bottle, drink, drinks, story


def _names(picks: Picks) -> list[str]:
    return [pick.drink.name for pick in picks.items]


def test_worth_is_judged_against_the_same_type_at_a_similar_price() -> None:
    peers = drinks([6, 6, 6, 6, 6], "위스키", "버번", unit_price=10_000.0)
    cheap = drinks([1, 1, 1, 1, 1], "위스키", "버번", unit_price=5_000.0)
    good = drink("잘 산 술", "위스키", "버번", rating=8, unit_price=17_000.0)
    poor = drink("아쉬운 술", "위스키", "버번", rating=4, unit_price=10_000.0)
    found = story(peers, [replace(d, name=f"싼 {d.name}") for d in cheap], good, poor)
    assert _names(found.worth) == ["잘 산 술"]
    assert found.worth.items[0].reason == "비슷한 값의 버번 6종 평균 5.7점"
    assert _names(found.unworth) == ["아쉬운 술"]
    # 1.7배를 넘으면 비슷한 값이 아니다.
    far = replace(good, unit_price=17_001.0)
    assert story(peers, poor, far).worth.total == 0


def test_too_few_of_the_same_type_are_compared_one_level_up() -> None:
    bourbons = drinks([6, 6, 6, 6], "위스키", "버번", unit_price=10_000.0)
    malt = drink("몰트", "위스키", "몰트", rating=6, unit_price=10_000.0)
    good = drink("잘 산 술", "위스키", "버번", rating=9, unit_price=10_000.0)
    assert story(bourbons, good).worth.total == 0
    [pick] = story(bourbons, malt, good).worth.items
    assert pick.reason == "비슷한 값의 위스키 5종 평균 6점"


def test_only_paid_prices_and_real_ratings_enter_the_comparison() -> None:
    peers = drinks([6] * 5, "위스키", unit_price=10_000.0)
    # 선물(0원)과 가격 미기록은 값이 없고, 평점이 없으면 견줄 점수가 없다.
    gift = drink("선물", "위스키", rating=9)
    unrated = drink("미평가", "위스키", unit_price=10_000.0)
    loose = drinks([9] * 6, unit_price=10_000.0)
    found = story(peers, gift, unrated, loose)
    assert (found.compared_count, found.worth.total, found.unworth.total) == (0, 0, 0)
    # 값을 알면 여섯 종이 저마다 다른 다섯 종과 견줘진다.
    assert story(peers, replace(gift, unit_price=10_000.0)).compared_count == 6


def test_a_small_lead_over_similar_drinks_is_not_called_worth_it() -> None:
    peers = drinks([6] * 5, "와인", unit_price=2_000.0)
    near = drink("조금 나음", "와인", rating=7.4, unit_price=2_000.0)
    assert story(peers, near).worth.total == 0
    assert _names(story(peers, replace(near, rating=7.5)).worth) == ["조금 나음"]


def test_a_low_rating_is_never_called_worth_its_price() -> None:
    peers = drinks([3] * 5, "와인", unit_price=2_000.0)
    six = drink("여섯", "와인", rating=6, unit_price=2_000.0)
    seven = replace(six, name="일곱", rating=7)
    assert story(peers, six).worth.total == 0
    assert _names(story(peers, seven).worth) == ["일곱"]


def _band(ratings: Sequence[float], kind: str, price: float) -> list[Drink]:
    return drinks(ratings, "술", kind, bottle_price=price)


def test_types_are_compared_at_the_same_bottle_price() -> None:
    high, low = [9, 8, 8, 9, 8], [5, 5, 4, 5, 5]
    # 값이 다른 술의 점수는 이 비교에 끼어들지 않는다.
    dear = [replace(d, name=f"비싼 {d.name}") for d in _band([9] * 5, "나", 200_000)]
    found = story(_band(high, "가", 59_999), _band(low, "나", 30_000), dear)
    assert found.same_money == (
        "한 병 3만~6만 원이면 가 평균이 8.4점으로 높았고, 나 평균은 4.8점이었습니다.",
    )


def test_the_same_price_is_not_enough_without_others_or_a_real_difference() -> None:
    # 견줄 나머지가 다섯 종이 안 되면 말하지 않는다.
    assert story(_band([9] * 6, "가", 40_000), _band([3] * 4, "나", 40_000)).same_money == ()
    # 수가 많아 뚜렷해도 1점이 안 되는 차이는 고를 때 도움이 되지 않는다.
    close = story(_band([6.9] * 40, "가", 40_000), _band([6] * 40, "나", 40_000))
    assert close.same_money == ()


@pytest.mark.parametrize(
    ("price", "ratings", "sentence"),
    [
        (4_000, [8] * 6, "한 병 5천 원 아래이면 캔 평균이 8점으로, 같은 값의 다른 술 5점보다 높"),
        (
            20_000,
            [2] * 6,
            "한 병 1만 5천~3만 원이면 캔 평균이 2점으로, 같은 값의 다른 술 5점보다 낮",
        ),
        (
            300_000,
            [8] * 6,
            "한 병 20만 원 이상이면 캔 평균이 8점으로, 같은 값의 다른 술 5점보다 높",
        ),
    ],
)
def test_a_single_outstanding_type_is_compared_with_the_rest(
    price: float, ratings: Sequence[float], sentence: str
) -> None:
    rest = [d for i in range(4) for d in _band([4, 5, 6, 5], f"종류 {i}", price)]
    assert story(_band(ratings, "캔", price), rest).same_money == (f"{sentence}았습니다.",)


def test_rebuy_lists_only_liked_drinks_that_are_gone() -> None:
    found = story(
        drink("다시", "맥주", rating=8, finished=3, bottle_price=12_000.0),
        drink("선물", "맥주", rating=9, finished=1),
        drink("남음", "맥주", rating=9, finished=1, bottles=(bottle(1),)),
        drink("안 마심", "맥주", rating=9),
        drink("조금 모자람", "맥주", rating=7.9, finished=1),
        drink("미평가", "맥주", finished=5),
    )
    assert [(p.drink.name, p.reason) for p in found.rebuy.items] == [
        ("선물", "1병 마심"),
        ("다시", "3병 마심 · 한 병 12,000원"),
    ]


def _bought(root: str, paid: int, left: int, **known: Any) -> Drink:
    path = (root,) if root else ()
    return drink(
        f"{root} {paid}", *path, paid_total=Decimal(paid), left_value=Decimal(left), **known
    )


def test_spending_keeps_large_categories_and_folds_small_ones() -> None:
    found = story(
        _bought("위스키", 600, 540),
        _bought("위스키", 100, 90),
        _bought("맥주", 260, 52),
        _bought("", 20, 0),
        _bought("백주", 10, 10),
        _bought("사케", 0, 0),
    )
    assert [(r.name, r.paid, r.left) for r in found.spending] == [
        ("위스키", 700, 630),
        ("맥주", 260, 52),
        ("기타", 30, 10),
    ]
    assert found.spending_note == (
        "가장 많이 남은 주종은 위스키(90%), 가장 적게 남은 주종은 맥주(20%)입니다."
    )


def test_the_spending_sentence_agrees_with_the_rows_it_sits_on() -> None:
    found = story(_bought("위스키", 900, 450), _bought("맥주", 60, 6), _bought("백주", 40, 40))
    assert found.spending_note == (
        "가장 많이 남은 주종은 백주(100%), 가장 적게 남은 주종은 맥주(10%)입니다."
    )


def test_what_is_left_never_costs_more_than_what_was_paid() -> None:
    # 한 병만 값을 적고 두 병은 적지 않았으면 재고를 평균으로 어림한 값이 쓴 돈을 넘는다.
    unpriced = drink("값 모름", "위스키", bottles=(bottle(1),))
    [row] = story(_bought("위스키", 30_000, 90_000), unpriced).spending
    assert (row.paid, row.left) == (30_000, 30_000)


def test_spending_says_nothing_when_categories_are_left_alike() -> None:
    found = story(_bought("위스키", 500, 300), _bought("맥주", 500, 200), _bought("", 20, 0))
    # 작은 주종이 하나뿐이면 이름을 숨기지 않는다.
    assert [r.name for r in found.spending] == ["맥주", "위스키", "주종 미지정"]
    assert found.spending_note is None
