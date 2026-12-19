"""한영 이름 검색 공통 정답. 실제 검색 제공자의 성능과 구분한다."""

import json
from pathlib import Path

import pytest

from sooljang.domain.search import expand_search_queries, matches_query, normalize_search_text

CASES = json.loads((Path(__file__).parents[1] / "fixtures/search_cases.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[item["id"] for item in CASES])
def test_shared_name_retrieval(case: dict[str, object]) -> None:
    assert matches_query(str(case["name"]), str(case["query"])) is case["match"]


def test_expansion_preserves_edition_and_has_a_bound() -> None:
    queries = expand_search_queries("글렌알라키 12년 700ml 배치 3")
    assert queries[0] == "글렌알라키 12년 700ml 배치 3"
    assert len(queries) == 2
    assert "glenallachie" in queries[1].lower()
    assert queries[1] == "GlenAllachie 12년 700ml 배치 3"


def test_unknown_query_is_not_guessed() -> None:
    assert expand_search_queries("미확인브랜드") == ["미확인브랜드"]
    assert matches_query("The Glenlivet 12", "ㄱㄹㄹㅂ")


def test_reverse_expansion_keeps_original_units_and_edition() -> None:
    assert expand_search_queries("GlenAllachie 12 years old, 0.7L (Batch 3)") == [
        "GlenAllachie 12 years old, 0.7L (Batch 3)",
        "글렌알라키 12 years old, 0.7L (Batch 3)",
    ]


@pytest.mark.parametrize(
    ("name", "query", "expected"),
    [
        ("The Glenlivet 12", "The", True),
        ("The Glenlivet 12", "The Glen", True),
        ("The Glenlivet 12", "The Glenlivet 1", False),
        ("ガ 12", "カ 12", False),
        ("ガ 12", "カ\u3099 12", True),
        ("Kahlúa", "Kahlua", True),
    ],
)
def test_partial_original_and_non_latin_marks(name: str, query: str, expected: bool) -> None:
    assert matches_query(name, query) is expected


# 웹 `search.test.ts`의 같은 이름 테스트와 같은 표다(D244 동일 정규화).
LITER_PARITY = [
    ("1.1l", "1100ml"),
    ("0.75L", "750ml"),
    ("1.2345l", "1234 5ml"),
    ("0.7l병", "700ml병"),
    ("1 liter", "1 liter"),
    # 단위 뒤에 숫자·밑줄이 이어지면 판본 표기다(용량으로 바꾸지 않는다).
    ("batch 1l2", "batch 1l2"),
    ("cask_1l_a", "cask 1l a"),
]


@pytest.mark.parametrize(("raw", "normalized"), LITER_PARITY)
def test_liters_normalize_without_float_error_like_web(raw: str, normalized: str) -> None:
    assert normalize_search_text(raw) == normalized


@pytest.mark.parametrize(
    ("name", "query", "match"),
    [
        ("합성 진 0.7L", "0.7", True),
        ("합성 진 0.7L", "700ml", True),
        ("합성 위스키 120", "12", False),
        # 원문 소수의 조각은 숫자로 보지 않는다(700ml에 "7"·"0"이 걸리지 않게). 웹과 같은 표.
        ("합성 진 0.7L", "7", False),
        ("합성 진 0.7L", "0", False),
        ("합성 몰트 43.5%", "43", True),
    ],
)
def test_raw_decimal_in_name_is_searchable_but_numbers_stay_whole(
    name: str, query: str, match: bool
) -> None:
    assert matches_query(name, query) is match


# 웹 `search.test.ts`의 같은 이름 표다(D244). 입력 중인 한글 별칭 앞부분으로 영문 제품을 찾는다.
ALIAS_PREFIX_PARITY = [
    ("Ballantine's 17", "발렌", True),
    ("Ballantine's 17", "발렌 17", False),
    ("발렌타인 17년 합성", "발렌", True),
    ("The Glenlivet 12", "글렌리", True),
    ("Glenallachie 10", "글렌", True),
    ("Chivas Regal 18", "시바스 리", True),
    ("Ballantine's 17", "발", False),
    ("Glenfarclas 15", "글렌리", False),
]


@pytest.mark.parametrize(("name", "query", "match"), ALIAS_PREFIX_PARITY)
def test_korean_alias_prefix_finds_latin_product_like_web(
    name: str, query: str, match: bool
) -> None:
    assert matches_query(name, query) is match


@pytest.mark.parametrize("q", ["ㄱㄹㅇㄹㅋ12", "ㄱㄹㅇㄹㅋ 12", "12ㄱㄹㅇㄹㅋ", "ㄱㄹㅇㄹㅋ12년"])
def test_consonants_and_attached_age_keep_whole_numbers(q: str) -> None:
    assert matches_query("GlenAllachie 12 700ml", q)
    assert not matches_query("GlenAllachie 120 700ml", q)
    assert not matches_query("GlenAllachie 18 700ml", q)
    assert not matches_query("Glenlivet 12 700ml", q)
