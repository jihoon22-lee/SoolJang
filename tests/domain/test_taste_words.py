"""적은 글에서 맛 표현을 찾는 규칙."""

import re

import pytest

from sooljang.domain.flavor_taxonomy import FLAVOR_TAXONOMY
from sooljang.domain.taste_words import (
    TASTE_TERMS,
    TasteHit,
    find_taste_words,
    merge_tastes,
    tag_patterns,
    taste_labels,
    tastes_of_axes,
    tastes_of_tags,
)


def _levels(text: str) -> dict[str, str]:
    return {name: hit.level for name, hit in find_taste_words(text).items()}


def test_each_taste_keeps_its_own_strength_and_the_sentence_it_came_from() -> None:
    found = find_taste_words("잔에서 바닐라. 단맛이 아주 진하고 산미는 살짝 비친다!\n여운은 짧다")
    assert found == {
        "바닐라·카라멜": TasteHit("mid", "잔에서 바닐라"),
        "단맛": TasteHit("high", "단맛이 아주 진하고 산미는 살짝 비친다"),
        "산미": TasteHit("low", "단맛이 아주 진하고 산미는 살짝 비친다"),
        "여운": TasteHit("low", "여운은 짧다"),
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("쓴맛이 강하지 않다", {"쓴맛": "low"}),
        ("탄산은 전혀 없다", {}),
        ("꿀은 못 느꼈다", {}),
        ("꿀이 아니라 설탕 같다", {}),
        ("꿀이 끝없이 이어진다", {"꿀": "mid"}),
        ("여운이 끝없이 길다", {"여운": "high"}),
        ("단맛은 거의 없다", {"단맛": "low"}),
        ("떫지 않아서 편하다", {}),
        ("단맛보다는 산미가 두드러진다", {"산미": "high"}),
        ("꿀, 은은한 꽃", {"꿀": "mid", "꽃": "low"}),
        ("커피는 약한데 초콜릿이 진하다", {"초콜릿·커피": "high"}),
        ("매우 가벼운 술", {"바디": "low"}),
        ("약간 묵직하다", {"바디": "mid"}),
        ("배 향과 사과", {"사과·배": "mid"}),
        ("꿀을 넣은 듯 달콤하다", {"꿀": "mid", "단맛": "mid"}),
        # 없다고 적은 맛
        ("달지 않다", {}),
        ("달지는 않고 부드럽다", {"부드러움": "mid"}),
        ("별로 달지 않다", {"단맛": "low"}),
        ("안 달고 좋다", {}),
        ("탄산이 안 느껴진다", {}),
        ("쓴맛 없이 깔끔하다", {"깔끔함": "mid"}),
        ("알코올 부즈 없이 부드럽다", {"부드러움": "mid"}),
        # 뒤에 이어지는 다른 이야기
        ("달지만 끈적이지 않는다", {"단맛": "mid"}),
        ("달고 산미는 없다", {"단맛": "mid"}),
        ("피니시에 은은한 바닐라", {"여운": "mid", "바닐라·카라멜": "low"}),
        ("단맛에 약간의 산미", {"단맛": "mid", "산미": "low"}),
        # 다른 낱말에 든 글자
        ("전체적으로 달콤하다", {"단맛": "mid"}),
        ("탄산이 적은 편", {"탄산": "low"}),
        ("종류별로 단맛이 다르다", {"단맛": "mid"}),
        ("넘길 때 여운이 있다", {"여운": "mid"}),
        ("부드럽긴 하나 밋밋하다", {"부드러움": "mid"}),
        ("여운이 길다", {"여운": "high"}),
        ("긴 여운", {"여운": "high"}),
        ("탄산도 과하지 않다", {"탄산": "low"}),
    ],
)
def test_strength_follows_the_words_around_the_taste(text: str, expected: dict[str, str]) -> None:
    assert _levels(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "탄산수에 타 마심",
        "오크통 숙성 24개월",
        "포도주를 담은 병",
        "라임을 넣어 마심",
        "가볍게 한 잔 하기 좋다",
        "드라이 호핑 두 번",
        "꿀꺽 마심",
        "일단 맛있다",
        "전에 마신 맛 그대로",
        "어젯밤 맛있게 마셨다",
        "두 배 맛있다",
        "무탄산 막걸리",
        "논피트 위스키",
        "꽃등심과 마심",
        "무형문화재 보유자가 빚은 술",
        "유자가 들어간 막걸리",
        "누룩으로 빚은 술",
        "오크 숙성 5년",
        "오렌지 와인은 처음",
        "싱글몰트 맛을 알게 됐다",
        "",
    ],
)
def test_ingredients_and_manners_of_drinking_are_not_tastes(text: str) -> None:
    assert _levels(text) == {}


def test_a_word_inside_another_taste_is_not_counted_twice() -> None:
    assert _levels("건포도와 버터스카치") == {"말린 과일": "mid", "바닐라·카라멜": "mid"}
    assert _levels("말린 자두, 건살구") == {"말린 과일": "mid"}


def test_a_long_note_quotes_only_around_the_word() -> None:
    quote = find_taste_words("가" * 80 + " 시트러스 " + "나" * 80)["감귤"].quote
    assert "시트러스" in quote and quote.startswith("…") and quote.endswith("…")
    assert len(quote) <= 62


def _suggested(text: str) -> set[str]:
    """화면과 같은 방법으로 찾은 태그."""
    return {
        tag
        for tag, pattern in tag_patterns().items()
        if any(match.group(1) for match in re.finditer(pattern, f" {text}"))
    }


def test_every_flavor_tag_can_be_suggested_from_its_words() -> None:
    tags = {tag for group in FLAVOR_TAXONOMY.values() for tag in group}
    assert {tag for term in TASTE_TERMS for tag in term.tags} == tags == tag_patterns().keys()
    for term in TASTE_TERMS:
        for word in term.words:
            assert set(term.tags) <= _suggested(word), word
    # 정규식으로 읽힐 글자가 낱말에 섞이면 화면과 서버가 다르게 읽을 수 있다.
    assert not any(re.search(r"[^\w ]", word) for t in TASTE_TERMS for word in t.words + t.but)
    assert _suggested("오크통에서 꿀꺽") == set()
    assert "시트러스" in _suggested("자몽 껍질") and "청사과/배" in _suggested("배향이 난다")


@pytest.mark.parametrize(
    ("text", "suggested"),
    [
        ("꿀 향은 전혀 없고 바닐라가 난다", False),
        ("꿀 향도 거의 없다", False),
        ("꿀맛이 나지 않는다", False),
        ("꿀은 못 느꼈다", False),
        ("꿀 없이 담백하다", False),
        ("꿀 향이 강하지 않다", True),
        ("꿀이 끝없이 이어진다", True),
        ("꿀 향에 부담 없는 단맛", True),
        ("잡내 없이 꿀 향이 난다", True),
        ("조청은 없지만 꿀은 있다", True),
    ],
)
def test_a_taste_written_as_absent_is_not_suggested(text: str, suggested: bool) -> None:
    assert ("꿀" in _suggested(text)) == suggested


def test_chosen_tags_count_under_the_same_names_as_written_words() -> None:
    assert tastes_of_tags(["셰리/건포도", "오크/바닐라", "레몬 껍질", "생일"]) == {
        "말린 과일": TasteHit("mid"),
        "오크": TasteHit("mid"),
        "바닐라·카라멜": TasteHit("mid"),
        "감귤": TasteHit("mid"),
    }
    # 숙성통을 가리키는 말은 태그로 제안하지만 맛으로 세지 않는다.
    assert _levels("셰리 캐스크") == {} and "셰리/건포도" in _suggested("셰리 캐스크")


def test_sensory_scores_become_strengths_except_the_middle() -> None:
    axes = {"sweetness": 5, "acidity": 2, "body": 3, "intensity": 5, "finish": True}
    assert tastes_of_axes(axes) == {"단맛": TasteHit("high"), "산미": TasteHit("low")}
    assert tastes_of_axes(None) == tastes_of_axes({"sweetness": 9, "body": "4"}) == {}


def test_several_records_of_one_drink_merge_into_the_clearest() -> None:
    weak, strong = TasteHit("low", "살짝"), TasteHit("high")
    quoted = TasteHit("high", "진한 꿀")
    assert merge_tastes([{"꿀": weak}, {"꿀": strong}, {"꿀": quoted}, {"꿀": strong}]) == {
        "꿀": quoted
    }


def test_labels_split_only_where_strength_changes_the_meaning() -> None:
    tastes = {
        "단맛": TasteHit("low", "덜 달다"),
        "바디": TasteHit("mid"),
        "여운": TasteHit("high"),
        "꿀": TasteHit("low"),
    }
    assert taste_labels(tastes) == {"약한 단맛": "덜 달다", "긴 여운": "", "꿀": ""}
