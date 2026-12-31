"""이미지 검색 요청의 내용, 응답에서 받아들이는 주소, 실패를 결과 없음과 구분하는지 확인한다."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from sooljang.domain.cover_match import FoundImage
from sooljang.infrastructure.external.image_search import ImageSearchError, search_images

KEY = "synthetic-search/fixture"
PAGE = "https://shop.example/item"


def answering(answer: httpx.Response | Exception, sent: list[httpx.Request] | None = None):
    def respond(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return httpx.MockTransport(respond)


async def test_request_asks_only_for_image_links_and_keeps_the_key_in_a_header() -> None:
    sent: list[httpx.Request] = []
    row = {
        "url": f"{PAGE}?utm_source=test&id=7",
        "title": "<b>합성</b>  상품",
        "image": "https://cdn.example/main.jpg",
        "extras": {"imageLinks": ["https://cdn.example/2.png?w=1", "http://cdn.example/3.webp"]},
    }
    found = await search_images(
        KEY, "합성 술", transport=answering(httpx.Response(200, json={"results": [row]}), sent)
    )
    page = f"{PAGE}?id=7"
    assert found == [
        FoundImage("https://cdn.example/main.jpg", page, "합성 상품"),
        FoundImage("https://cdn.example/2.png?w=1", page, "합성 상품"),
        FoundImage("http://cdn.example/3.webp", page, "합성 상품"),
    ]
    [request] = sent
    assert str(request.url) == "https://api.exa.ai/search"
    assert request.headers["x-api-key"] == KEY and KEY.encode() not in request.content
    assert json.loads(request.content) == {
        "query": "합성 술",
        "type": "auto",
        "numResults": 8,
        "contents": {"extras": {"imageLinks": 4}},
    }


@pytest.mark.parametrize(
    "row",
    [
        "페이지",
        {"image": "https://cdn.example/a.png"},
        {"url": "ftp://shop.example/item", "image": "https://cdn.example/a.png"},
        {"url": "http://127.0.0.1/item", "image": "https://cdn.example/a.png"},
        {"url": PAGE, "image": None, "extras": {"imageLinks": "https://cdn.example/a.png"}},
        {"url": PAGE, "image": "data:image/png;base64,AAAA", "extras": None},
        {"url": PAGE, "image": "https://cdn.example/" + "a" * 2000},
        {"url": PAGE, "image": "https://[broken/a.png"},
        {"url": PAGE, "image": "https:///a.png"},
        {"url": PAGE, "image": f"https://cdn.example/a.png?echo={KEY}"},
        {"url": PAGE, "title": f"제목 {KEY}", "image": "https://cdn.example/a.png"},
    ],
)
async def test_unusable_rows_are_skipped(row: Any) -> None:
    good = {"url": PAGE, "image": "https://cdn.example/good.png"}
    found = await search_images(
        KEY, "합성 술", transport=answering(httpx.Response(200, json={"results": [row, good]}))
    )
    assert [image.image_url for image in found] == ["https://cdn.example/good.png"]


async def test_nothing_found_is_an_empty_list() -> None:
    answer = httpx.Response(200, json={"results": []})
    assert await search_images(KEY, "합성 술", transport=answering(answer)) == []


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (httpx.Response(401, text=KEY), "키가 맞지 않습니다"),
        (httpx.Response(402), "남은 사용량"),
        (httpx.Response(403), "거절"),
        (httpx.Response(429), "잠시 후"),
        (httpx.Response(500, text=KEY), "응답하지 않습니다"),
        (httpx.Response(302, headers={"location": "https://other.example/"}), "응답하지 않습니다"),
        (httpx.Response(200, text="not-json"), "연결하지 못했습니다"),
        (httpx.Response(200, json=[]), "읽지 못했습니다"),
        (httpx.Response(200, json={"results": None}), "읽지 못했습니다"),
        (httpx.ReadTimeout(KEY), "연결하지 못했습니다"),
    ],
)
async def test_failure_is_an_error_not_an_empty_result(
    answer: httpx.Response | Exception, reason: str
) -> None:
    sent: list[httpx.Request] = []
    with pytest.raises(ImageSearchError, match=reason) as failure:
        await search_images(KEY, "합성 술", transport=answering(answer, sent))
    assert KEY not in str(failure.value)
    assert len(sent) == 1
