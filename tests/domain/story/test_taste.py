"""종류·맛·값에 따라 점수가 갈렸는지 말하는 기준."""

import random
import uuid
from collections.abc import Sequence
from dataclasses import replace

import pytest

from sooljang.domain.story import Drink, tell_story
from sooljang.domain.story.records import Gap, stand_out
from tests.domain.story.shelf import TODAY, drink, drinks, story

LIKED = [8, 9, 8, 7, 9, 8]
EVEN = [6, 7, 5, 6, 7, 6]
HARSH = [3, 4, 3, 2, 4, 3]
#: 값 순으로 놓아도 오르내리지 않는 점수.
STEADY = [6, 5, 6, 7] * 3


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


def test_a_clear_but_small_difference_is_not_worth_saying() -> None:
    # 160종이면 0.4점 차이도 우연은 아니지만, 후하다고 할 만큼은 아니다.
    found = story(drinks([6, 7, 7, 7, 6] * 16, "위스키"), drinks([6, 6, 7, 6, 6] * 16, "와인"))
    assert [(t.name, round(t.mean, 1), t.stance) for t in found.types] == [
        ("위스키", 6.6, "even"),
        ("와인", 6.2, "even"),
    ]


def test_too_few_drinks_to_know_the_usual_spread_say_nothing() -> None:
    # 열 종만으로는 점수가 평소 얼마나 흩어지는지 알 수 없다.
    found = story(drinks([9, 9, 8, 9, 9], "위스키"), drinks([3, 3, 2, 3, 3], "맥주"))
    assert {t.stance for t in found.types} == {"even"}


def test_the_three_furthest_names_are_said_for_each_side() -> None:
    liked = [drinks([9] * (6 - i) + [8] * i, "양주", name) for i, name in enumerate("가나다라")]
    harsh = [drinks([2] * (6 - i) + [3] * i, "맥주", name) for i, name in enumerate("마바사아")]
    assert story(*liked, *harsh).taste == (
        "가, 나, 다에 점수를 후하게 주고, 마, 바, 사에는 박하게 줬습니다.",
    )


def test_the_more_is_compared_the_clearer_a_difference_must_be() -> None:
    quiet = {f"조용한 {i}": Gap(0.1, 0.3) for i in range(29)}
    assert set(stand_out({"하나": Gap(1, -2.5)})) == {"하나"}
    assert stand_out({**quiet, "하나": Gap(1, 2.5)}) == {}
    # 뚜렷한 것이 여럿이면 우연히 그럴 수는 없으므로 함께 말한다.
    loud = {name: Gap(1, 2.8) for name in ("가", "나", "다")}
    assert set(stand_out({**quiet, **loud})) == set(loud)


def test_ratings_unrelated_to_anything_rarely_make_a_story() -> None:
    said = 0
    for seed in range(60):
        rng = random.Random(seed)
        shelf = [
            drink(
                f"술 {i}",
                "주종",
                f"종류 {rng.randrange(8)}",
                rating=min(10, max(0, round(rng.gauss(6, 1.7)))),
                tastes={f"맛 {word}": "" for word in range(30) if rng.random() < 0.12},
                bottle_price=rng.choice([10_000, 20_000, 40_000, 80_000]),
            )
            for i in range(160)
        ]
        found = story(shelf)
        said += bool(found.words) + bool(found.same_money)
        said += any(kind.stance != "even" for kind in found.types)
    # 세 이야기를 60번씩, 모두 180번 가운데 우연히 말한 것은 열에 하나 남짓이어야 한다.
    assert said <= 27


def test_types_sharing_a_name_are_told_apart_by_their_parent() -> None:
    found = story(
        drinks(LIKED, "양주", "리큐르"), drinks(HARSH, "전통주", "리큐르"), drinks(EVEN, "맥주")
    )
    assert found.taste == ("양주 리큐르에 점수를 후하게 주고, 전통주 리큐르에는 박하게 줬습니다.",)


@pytest.mark.parametrize("umbrella", [("맥주",), ("양주", "위스키")])
def test_drinks_filed_only_under_an_umbrella_category_are_not_a_type(
    umbrella: tuple[str, ...],
) -> None:
    found = story(drinks(LIKED, *umbrella), drinks(EVEN, *umbrella, "세부"), drinks(EVEN, "사케"))
    assert [t.name for t in found.types] == ["사케", "세부"]


def test_type_rows_carry_the_category_and_words_used_unusually_often() -> None:
    everywhere = {"꽃": ""}
    # 여섯 종 가운데 다섯이 약하다고, 셋이 탄산이 있다고 적었다. 두 번뿐인 말은 버릇이 아니다.
    beers = [
        drink(
            f"맥주 {i}",
            "맥주",
            rating=rating,
            tastes=everywhere
            | ({"약한 탄산": ""} if i < 5 else {})
            | ({"탄산": ""} if i > 2 else {})
            | ({"홉": ""} if i % 2 else {})
            | ({"꿀": ""} if i < 2 else {}),
        )
        for i, rating in enumerate(LIKED)
    ]
    others = drinks(EVEN * 2, "와인", tastes=everywhere)
    key = uuid.uuid4()
    found = tell_story([*beers, *others], categories={("맥주",): key}, today=TODAY)
    assert found.types[0].category_id == key
    # 어디에나 적은 꽃은 빼고, 엇갈리는 두 말은 더 자주 적은 하나만 남긴다.
    assert found.types[0].words == ("약한 탄산", "홉")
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


def test_a_word_every_drink_of_a_type_shares_says_nothing_about_the_word() -> None:
    """높은 점수를 받는 종류의 특징일 뿐, 같은 종류 안에서는 견줄 술이 없다."""
    rice = drinks([8, 9] * 8, "전통주", "탁주", tastes={"누룩": ""})
    fruit = drinks([5] * 5, "전통주", "과실주", tastes={"베리": ""})
    assert story(rice, fruit).words == ()
    # 한 종이라도 그 맛을 적지 않았으면 견줄 수 있지만, 다섯 종은 있어야 말한다.
    other = drink("다른 과실주", "전통주", "과실주", rating=9, tastes={})
    assert story(rice, fruit, other).words == ()
    # 견줄 수 있는 종류가 따로 있어도, 견주지 못한 종류의 술은 근거로 세지 않는다.
    malt = [
        drink(f"소주 {i}", "소주", rating=9 if i < 5 else 4, tastes={"누룩": ""} if i < 5 else {})
        for i in range(12)
    ]
    assert [(w.word, w.count) for w in story(rice, malt).words] == [("누룩", 5)]


def test_a_small_lead_is_not_clear_just_because_other_ratings_are_all_alike() -> None:
    # 나머지 종류가 한결같은 점수라 흩어짐이 0에 가까워도, 평점은 1점 단위라 그만큼은 흔들린다.
    alike = [d for i in range(8) for d in drinks([5] * 6, "와인", f"품종 {i}", tastes={})]
    sweet = _noted([7, 7, 6, 6, 6, 6], "꿀")
    assert story(alike, sweet, _noted([6] * 6, None)).words == ()


def test_drinks_without_a_note_are_not_taken_as_lacking_the_word() -> None:
    silent = drinks([2] * 8, "위스키")
    assert story(silent, _noted([8, 9, 8, 9, 8], "꿀")).words == ()


def test_liked_and_disliked_words_are_said_together() -> None:
    found = story(
        _noted([6] * 12, None), _noted([9, 8, 9, 9, 9], "꿀"), _noted([3, 4, 3, 2, 3], "알코올")
    )
    assert [w.word for w in found.words] == ["꿀", "알코올"]
    # 근거가 된 술은 그 말을 가장 잘 보여 주는 쪽부터 든다.
    assert [p.drink.rating for p in found.words[0].picks] == [9, 9, 9, 9, 8]
    assert [p.drink.rating for p in found.words[1].picks] == [2, 3, 3, 3, 4]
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
    by_type = story(
        _priced("와인", "레드", 2000, [r - 2 for r in STEADY], 1.05),
        _priced("와인", "스위트", 9000, [r + 2 for r in STEADY], 1.05),
    )
    assert [p.verdict for p in by_type.prices] == ["by_type"]
    assert "같은 종류끼리 견주면" in by_type.prices[0].sentence
    assert not any("비쌀수록" in sentence for sentence in by_type.taste)


def test_paying_more_without_a_better_rating_is_said_as_flat() -> None:
    beers = [*_priced("맥주", "에일", 300, STEADY, 1.4), *_priced("맥주", "라거", 300, STEADY, 1.4)]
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


def test_types_far_apart_in_rating_can_still_be_flat_in_price() -> None:
    ale, lager = [r + 2 for r in STEADY], [r - 3 for r in STEADY]
    found = story(_priced("맥주", "에일", 300, ale, 1.4), _priced("맥주", "라거", 300, lager, 1.4))
    assert [p.verdict for p in found.prices] == ["flat"]


@pytest.mark.parametrize(
    "groups",
    [
        pytest.param(
            # 두 배마다 0.15점씩, 값이 30배로 벌어진 끝에서는 0.6점 높다.
            [(250, [6] * 9 + [7, 6, 6, 7, 6, 6, 6, 7, 6, 7, 7, 6, 7, 6, 7], 1.16)] * 2,
            id="a slow rise over a wide range",
        ),
        pytest.param(
            # 오르는 것은 뚜렷한데 끝에서도 0.4점 차이다. 비쌀수록 높다고도, 높지 않다고도 못 한다.
            [(300, [6, 6, 6, 6, 6, 7] * 2 + [6, 7, 6, 6, 7, 6, 6, 7, 6, 7, 6, 7], 1.06)] * 4,
            id="a clear rise too small to matter",
        ),
        pytest.param(
            [(5000, [3, 9, 5, 8, 4, 9, 8, 3, 9, 5, 8, 4], 1.15)] * 2,
            id="ratings too scattered to tell",
        ),
        pytest.param(
            [(5000, [3, 9, 4, 8, 5, 9, 3, 8, 6, 9, 4, 9], 1.15)] * 2,
            id="a rise no larger than chance",
        ),
        pytest.param(
            # 비싼 종류의 점수가 높지만 같은 종류 안에서는 비쌀수록 낮다.
            [(2000, [5, 4, 5, 4, 4, 3, 4, 3, 3, 2, 3, 2], 1.12)]
            + [(9000, [10, 9, 10, 9, 9, 8, 9, 8, 8, 7, 8, 7], 1.12)],
            id="types and drinks pull apart",
        ),
        pytest.param(
            # 종류 안에서는 평평하지만 표의 비싼 칸이 1.5점 높아 보인다.
            [(360, [r + 2 for r in STEADY], 1.4), (250, [r - 3 for r in STEADY], 1.4)],
            id="flat inside but not in the table",
        ),
    ],
)
def test_price_says_nothing_when_the_slope_and_the_table_do_not_agree(
    groups: list[tuple[float, list[float], float]],
) -> None:
    shelf = [
        d
        for i, (start, ratings, step) in enumerate(groups)
        for d in _priced("위스키", f"종류 {i}", start, ratings, step)
    ]
    assert story(shelf).prices == ()


def test_price_is_left_out_without_enough_drinks_or_a_real_price_range() -> None:
    climbing = [4, 5, 5, 6, 6, 7, 8, 8, 9]
    few = [
        *_priced("위스키", "몰트", 5000, climbing, 1.3),
        *_priced("위스키", "버번", 5000, climbing, 1.3),
    ]
    assert len(few) == 18 and story(few).prices == ()
    # 다섯 종이 안 되는 종류는 기울기를 잴 수 없어 표본으로 세지 않는다.
    tiny = _priced("위스키", "라이", 5000, [4, 6, 7, 9], 2)
    assert len(few + tiny) == 22 and story(few, tiny).prices == ()
    narrow = [
        d
        for kind in ("몰트", "버번", "라이")
        for d in _priced("위스키", kind, 5000, climbing, 1.01)
    ]
    assert story(narrow).prices == ()
    unknown = [replace(d, unit_price=None) for d in narrow]
    assert story(unknown).prices == ()


@pytest.mark.parametrize(
    ("following", "limit"), [(15100.0, 15000.0), (14600.0, 14500.0), (14258.0, 14257.0)]
)
def test_price_steps_end_at_the_roundest_value_that_moves_no_drink(
    following: float, limit: float
) -> None:
    prices = [
        *(14257.0 - i for i in range(7)),
        *(following + i for i in range(7)),
        *(40000.0 + i for i in range(7)),
    ]
    shelf = [
        drink(f"술 {i}", "위스키", "몰트", rating=4 + i // 7 * 2 + i % 2, unit_price=price)
        for i, price in enumerate(prices)
    ]
    [whisky] = story(shelf).prices
    assert [(step.low, step.high, step.count) for step in whisky.steps] == [
        (None, limit, 7),
        (limit, 20000.0, 7),
        (20000.0, None, 7),
    ]


def test_drinks_at_one_price_stay_in_one_step() -> None:
    same = [drink(f"캔 {i}", "맥주", "라거", rating=6 + i % 2, unit_price=700.0) for i in range(16)]
    dear = [
        drink(f"병 {i}", "맥주", "라거", rating=6 + i % 2, unit_price=1600.0 + i) for i in range(8)
    ]
    [beer] = story(same, dear).prices
    assert [(step.high, step.count) for step in beer.steps] == [(1000.0, 16), (None, 8)]
    # 세 칸으로 나누면 한 종뿐인 칸이 생길 때도 두 칸으로 줄인다.
    between = drink("하나", "맥주", "라거", rating=6, unit_price=800.0)
    [beer] = story(same[:15], between, dear).prices
    assert [(step.high, step.count) for step in beer.steps] == [(700.0, 15), (None, 9)]
