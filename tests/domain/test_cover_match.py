"""대표 이미지 후보의 검색어·순위·확실함 판정 규칙을 검증한다."""

import pytest

from sooljang.domain.cover_match import Drink, FoundImage, Reading, is_certain, rank, search_query

WHISKY = Drink("글렌예시 12y", ("Glen Example 12 Years",), "위스키 > 싱글몰트")
WINE = Drink("Château Exemple", ("샤토 엑상플",), "와인 > 레드와인", 2016)


def found(title: str, page: str = "https://shop.example/item", image: str = "") -> FoundImage:
    return FoundImage(image or f"https://cdn.example/{title or 'x'}.jpg", page, title)


@pytest.mark.parametrize(
    ("drink", "name", "expected"),
    [
        (WHISKY, "글렌예시 12y", "글렌예시 12년 싱글몰트 위스키 병 제품 사진"),
        (WHISKY, "Glen Example 12y", "Glen Example 12 years bottle product photo"),
        (WINE, "샤토 엑상플", "샤토 엑상플 2016 레드와인 와인 병 제품 사진"),
        (WINE, "Château Exemple", "Château Exemple 2016 bottle product photo"),
        (WINE, "Château Exemple 2016", "Château Exemple 2016 bottle product photo"),
        (Drink("예시주", kind="전통주"), "예시주", "예시주 전통주 병 제품 사진"),
        (Drink("예시주"), "예시주", "예시주 병 제품 사진"),
    ],
)
def test_query_uses_only_the_name_type_and_vintage(drink: Drink, name: str, expected: str) -> None:
    assert search_query(drink, name) == expected


def test_long_names_still_fit_the_search_limit() -> None:
    assert len(search_query(Drink("가" * 400, kind="맥주"), "가" * 400)) <= 300


def test_pages_that_name_the_drink_come_first_in_either_spelling() -> None:
    images = [
        found("위스키 추천 모음"),
        found("Glen Example 12 Year Old", image="https://cdn.example/en.jpg"),
        found("글렌예시 12년 700ml", image="https://cdn.example/ko.jpg"),
        found("", "https://shop.example/glen-example-12-years", "https://cdn.example/slug.jpg"),
    ]
    assert {image.image_url for image in rank(WHISKY, images, limit=3)} == {
        "https://cdn.example/en.jpg",
        "https://cdn.example/ko.jpg",
        "https://cdn.example/slug.jpg",
    }


def test_recorded_vintage_breaks_the_tie() -> None:
    older = found("Chateau Exemple 2012", image="https://cdn.example/2012.jpg")
    match = found("Chateau Exemple 2016", image="https://cdn.example/2016.jpg")
    assert rank(WINE, [older, match], limit=1) == [match]


def test_one_page_or_picture_cannot_fill_the_list_and_site_furniture_is_dropped() -> None:
    page = "https://shop.example/glen-example-12"
    same_page = [found("글렌예시 12", page, f"https://cdn.example/{n}.jpg") for n in range(6)]
    furniture = [
        found("글렌예시 12", f"https://shop.example/{n}", f"https://cdn.example/{name}")
        for n, name in enumerate(["logo.png", "banner_12.jpg", "a.svg", "a.GIF?x=1", "favicon.ico"])
    ]
    kept = found("글렌예시 12", "https://blog.example/1", "https://cdn.example/kakaotalk_1.jpg")
    ranked = rank(WHISKY, [*same_page, *same_page, *furniture, kept], limit=20)
    assert kept in ranked
    assert len(ranked) == 4


def test_every_candidate_order_is_stable() -> None:
    images = [found("글렌예시 12", f"https://s{n}.example/a") for n in range(5)]
    images = [
        FoundImage(f"https://cdn.example/{n}.jpg", image.page_url, image.title)
        for n, image in enumerate(images)
    ]
    assert rank(WHISKY, images, limit=5) == images


@pytest.mark.parametrize(
    ("drink", "reading", "title", "expected"),
    [
        (WHISKY, Reading("yes", None, True), "글렌예시 12년", True),
        (WHISKY, Reading("yes", None, True), "Glen Example 12 Year Old 70cl", True),
        # AI 가 확신하지 못하거나 병이 온전하지 않으면 사용자가 고른다.
        (WHISKY, Reading("unsure", None, True), "글렌예시 12년", False),
        (WHISKY, Reading("no", None, True), "글렌예시 12년", False),
        (WHISKY, Reading("yes", None, False), "글렌예시 12년", False),
        # 출처에 이름이 없거나 숫자가 다르면 AI 말만 믿지 않는다.
        (WHISKY, Reading("yes", None, True), "오늘 마신 위스키", False),
        (WHISKY, Reading("yes", None, True), "글렌예시 18년", False),
        # 빈티지를 기록한 술은 라벨이나 출처에서 같은 연도를 확인해야 한다.
        (WINE, Reading("yes", 2016, True), "Chateau Exemple", True),
        (WINE, Reading("yes", None, True), "Chateau Exemple 2016", True),
        (WINE, Reading("yes", None, True), "Chateau Exemple", False),
        (WINE, Reading("yes", 2012, True), "Chateau Exemple 2016", False),
    ],
)
def test_only_confirmed_pictures_are_certain(
    drink: Drink, reading: Reading, title: str, expected: bool
) -> None:
    assert is_certain(drink, reading, found(title)) is expected


def test_page_address_counts_as_evidence_even_when_percent_encoded() -> None:
    page = "https://shop.example/%EA%B8%80%EB%A0%8C%EC%98%88%EC%8B%9C-12%EB%85%84"
    assert is_certain(WHISKY, Reading("yes", None, True), found("상품 상세", page))
