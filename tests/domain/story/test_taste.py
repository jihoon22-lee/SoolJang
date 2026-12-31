"""종류·맛·값에 따라 점수가 갈렸는지 말하는 기준."""

import uuid
from collections.abc import Sequence
from dataclasses import replace

import pytest

from sooljang.domain.story import Drink, tell_story
from tests.domain.story.shelf import TODAY, drink, drinks, story

LIKED = [8, 9, 8, 7, 9, 8]
EVEN = [6, 7, 5, 6, 7, 6]
HARSH = [3, 4, 3, 2, 4, 3]


def test_an_empty_or_small_shelf_says_nothing() -> None:
    empty = story()
    assert (empty.mean, empty.taste, empty.types, empty.now, empty.spending) == (
        None,
        (),
        (),
        (),
        (),
    )
    small = story(drinks([9, 9, 8, 9], "위스키"), drinks([2, 3, 2, 3], "맥주"))
    assert (small.rated_count, small.liked_count, small.mean) == (8, 4, 5.625)
    assert small.taste == () and small.types == ()


def test_a_type_is_named_from_five_ratings() -> None:
    found = story(drinks([7, 7, 7, 7, 7], "사케"), drinks([6, 6, 6, 6], "소주"))
    assert [(t.name, t.count, t.mean) for t in found.types] == [("사케", 5, 7)]
    assert found.types[0].scores == (0, 0, 0, 0, 0, 0, 0, 5, 0, 0, 0)


def test_clearly_different_types_open_the_story_best_first() -> None:
    found = story(
        drinks(HARSH, "맥주", "라거"), drinks(EVEN, "와인", "화이트"), drinks(LIKED, "위스키")
    )
    assert [(t.name, t.stance) for t in found.types] == [
        ("위스키", "high"),
        ("화이트", "even"),
        ("라거", "low"),
    ]
    assert found.taste == ("위스키에 점수를 후하게 주고, 라거에는 박하게 줬습니다.",)
    assert [d.rating for d in found.types[0].favorites] == [9, 9, 8]


@pytest.mark.parametrize(
    ("ratings", "sentence"),
    [
        (LIKED, "청주에 점수를 후하게 줬습니다."),
        (HARSH, "청주에는 점수를 박하게 줬습니다."),
    ],
)
def test_one_sided_differences_are_said_alone(ratings: Sequence[float], sentence: str) -> None:
    # 견줄 나머지는 다섯을 넘지 못한 종류들이라 이름이 나오지 않는다.
    rest = [d for i in range(4) for d in drinks([6, 7, 5, 6], "와인", f"품종 {i}")]
    assert story(drinks(ratings, "청주"), rest).taste == (sentence,)


def test_a_difference_smaller_than_the_usual_spread_is_not_claimed() -> None:
    found = story(drinks([2, 9, 5, 8, 3, 9], "위스키"), drinks([3, 8, 2, 9, 4, 5], "와인"))
    assert {t.stance for t in found.types} == {"even"}
    assert found.taste == ("어느 종류에 점수를 더 주는지는 아직 뚜렷하지 않습니다.",)


@pytest.mark.parametrize("umbrella", [("맥주",), ("양주", "위스키")])
def test_drinks_filed_only_under_an_umbrella_category_are_not_a_type(
    umbrella: tuple[str, ...],
) -> None:
    found = story(drinks(LIKED, *umbrella), drinks(EVEN, *umbrella, "세부"), drinks(EVEN, "사케"))
    assert [t.name for t in found.types] == ["사케", "세부"]


def test_type_rows_carry_the_category_and_words_used_unusually_often() -> None:
    smoky = {"피트·훈연": "연기", "탄산": "", "약한 탄산": ""}
    whisky = drinks(LIKED, "위스키", tastes=smoky)
    others = drinks(EVEN * 2, "와인", tastes={"탄산": ""})
    key = uuid.uuid4()
    found = tell_story([*whisky, *others], categories={("위스키",): key}, today=TODAY)
    assert found.types[0].category_id == key
    # 어디에나 적은 탄산은 빼고, 엇갈리는 두 말은 하나만 남긴다.
    assert found.types[0].words == ("약한 탄산", "피트·훈연")
    assert found.types[1].words == ()


def _noted(ratings: Sequence[float], word: str | None) -> list[Drink]:
    tastes = {word: f"{word} 향"} if word else {}
    return [
        drink(f"{word} {i}", "위스키", rating=rating, tastes=tastes)
        for i, rating in enumerate(ratings)
    ]


def test_a_word_counts_only_against_the_same_type() -> None:
    plain = _noted([5, 6, 5, 6, 5, 6, 5, 6], None)
    found = story(plain, _noted([8, 9, 8, 9, 8], "꿀"), drinks([2] * 6, "맥주", tastes={"홉": ""}))
    assert [(w.word, w.count, w.gap > 1.5) for w in found.words] == [("꿀", 5, True)]
    assert [(p.drink.rating, p.reason) for p in found.words[0].picks[:2]] == [
        (9, "꿀 향"),
        (9, "꿀 향"),
    ]
    assert "점수를 더 준 맛은 꿀입니다." in found.taste[-1]
    # 다섯 번을 채우지 못한 말은 점수가 아무리 높아도 말하지 않는다.
    assert story(plain, _noted([9, 9, 9, 9], "꿀")).words == ()


def test_liked_and_disliked_words_are_said_together() -> None:
    found = story(
        _noted([6] * 12, None), _noted([9, 9, 9, 9, 9], "꿀"), _noted([3, 3, 3, 3, 3], "알코올")
    )
    assert [w.word for w in found.words] == ["꿀", "알코올"]
    assert [p.drink.rating for p in found.words[1].picks] == [3] * 5
    assert found.taste[-1] == (
        "같은 종류의 다른 술보다 점수를 더 준 맛은 꿀이고, 덜 준 맛은 알코올입니다."
    )


def _priced(
    root: str, kind: str, start: float, ratings: Sequence[float], step: float
) -> list[Drink]:
    return [
        drink(f"{kind} {i}", root, kind, rating=rating, unit_price=start * step**i)
        for i, rating in enumerate(ratings)
    ]


def test_price_and_rating_rise_together_only_within_types() -> None:
    climbing = [4, 5, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9]
    rises = story(
        _priced("위스키", "몰트", 5000, climbing, 1.2),
        _priced("위스키", "버번", 5000, climbing, 1.2),
    )
    assert [(p.name, p.verdict, len(p.steps)) for p in rises.prices] == [("위스키", "rises", 3)]
    assert rises.taste[-1] == "위스키에서는 비쌀수록 점수가 높았습니다."
    first, *_, last = rises.prices[0].steps
    assert first.low is None and last.high is None and first.high == rises.prices[0].steps[1].low
    assert sum(step.count for step in rises.prices[0].steps) == 24 and first.mean < last.mean

    # 비싼 종류를 좋아할 뿐 같은 종류 안에서는 값과 상관없으면 그렇게 말한다.
    steady = [6, 5, 6, 7, 6, 5, 6, 7, 6, 5, 6, 7]
    by_type = story(
        _priced("와인", "레드", 2000, [r - 2 for r in steady], 1.05),
        _priced("와인", "스위트", 9000, [r + 2 for r in steady], 1.05),
    )
    assert [p.verdict for p in by_type.prices] == ["by_type"]
    assert "같은 종류끼리 견주면" in by_type.prices[0].sentence
    assert not any("비쌀수록" in sentence for sentence in by_type.taste)


def test_paying_more_without_a_better_rating_is_said_as_flat() -> None:
    steady = [6, 5, 6, 7, 6, 5, 6, 7, 6, 5, 6, 7]
    beers = [*_priced("맥주", "에일", 300, steady, 1.4), *_priced("맥주", "라거", 300, steady, 1.4)]
    found = story(beers)
    assert [p.verdict for p in found.prices] == ["flat"]
    assert found.taste[-1] == "맥주에서는 값을 더 줘도 점수가 높지 않았습니다."
    climbing = [4, 5, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9]
    both = story(
        beers,
        _priced("위스키", "몰트", 5000, climbing, 1.2),
        _priced("위스키", "버번", 5000, climbing, 1.2),
    )
    assert both.taste[-1] == (
        "위스키에서는 비쌀수록 점수가 높았고, 맥주에서는 값을 더 줘도 점수가 높지 않았습니다."
    )


def test_price_is_left_out_without_enough_drinks_or_a_real_price_range() -> None:
    climbing = [4, 5, 5, 6, 6, 7, 8, 8, 9]
    few = [
        *_priced("위스키", "몰트", 5000, climbing, 1.3),
        *_priced("위스키", "버번", 5000, climbing, 1.3),
    ]
    assert len(few) == 18 and story(few).prices == ()
    narrow = [
        d
        for kind in ("몰트", "버번", "라이")
        for d in _priced("위스키", kind, 5000, climbing, 1.01)
    ]
    assert story(narrow).prices == ()
    unknown = [replace(d, unit_price=None) for d in narrow]
    assert story(unknown).prices == ()


def test_drinks_at_one_price_stay_in_one_step() -> None:
    same = [drink(f"캔 {i}", "맥주", "라거", rating=6 + i % 2, unit_price=700.0) for i in range(16)]
    dear = [
        drink(f"병 {i}", "맥주", "라거", rating=6 + i % 2, unit_price=1600.0 + i) for i in range(8)
    ]
    [beer] = story(same, dear).prices
    assert [(step.high, step.count) for step in beer.steps] == [(700.0, 16), (None, 8)]
