"""모의 검색 결과에서 제공자별 요청·문서·실패 상태를 확인한다."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
import pytest

from sooljang.infrastructure.external.search import (
    SearchOutcome,
    build_search_requests,
    canonical_document_url,
    normalized_publication_date,
    parse_search_response,
    search_provider,
)

MARKER = "synthetic-search/fixture"
NAVER = {"client_id": "source-fixture", "client_secret": MARKER}
FETCHED = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("kind", "credentials", "query"),
    [
        ("unknown", {}, "제품"),
        ("brave", {"api_key": MARKER}, " "),
        ("exa", {"api_key": MARKER}, "a" * 301),
        ("naver_hub", {"client_id": MARKER}, "제품"),
        ("naver_legacy", {"client_secret": MARKER}, "제품"),
        ("brave", {}, "제품"),
        ("exa", {}, "제품"),
    ],
)
def test_invalid_search_settings_fail_without_echoing_credentials(
    kind: str, credentials: dict[str, str], query: str
) -> None:
    with pytest.raises(ValueError) as failure:
        build_search_requests(kind, credentials, query=query)
    assert MARKER not in str(failure.value)


async def test_naver_verticals_merge_only_distinct_urls_and_preserve_product_prices() -> None:
    paths: list[str] = []
    base = "https://catalog.example/item"

    def respond(req: httpx.Request) -> httpx.Response:
        paths.append(req.url.path)
        assert req.method == "GET" and req.url.host == "openapi.naver.com"
        assert dict(req.url.params) == {"query": "시음", "display": "10", "start": "1"}
        assert req.headers["X-Naver-Client-Secret"] == MARKER
        assert MARKER not in str(req.url)
        if len(paths) == 1:
            items = [
                {"title": "<b>원문</b>", "link": base + "?utm_source=test", "postdate": "20261108"}
            ]
        else:
            items = [
                {"title": "중복", "link": base},
                {
                    "title": "판매가",
                    "link": base + "/sale",
                    "lprice": "12000",
                    "mallName": "<em>가게</em>",
                },
            ]
        return httpx.Response(200, json={"items": items})

    result = await search_provider(
        "naver_legacy", NAVER, query="  시음 ", limit=30, transport=httpx.MockTransport(respond)
    )
    assert paths == ["/v1/search/webkr.json", "/v1/search/shop.json"]
    assert result.outcome == SearchOutcome.SUCCESS and result.requests == 2 and not result.warning
    assert [doc.url for doc in result.documents] == [base, base + "/sale"]
    assert result.documents[0].title == "원문" and result.documents[0].published_at == "2026-11-08"
    assert result.documents[1].excerpt == "최저가 12000원 · 가게"


async def test_exa_posts_bounded_json_and_credentials_are_kept_out_of_documents() -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        assert req.method == "POST" and req.url.host == "api.exa.ai"
        assert req.headers["x-api-key"] == MARKER
        assert MARKER not in str(req.url) and MARKER.encode() not in req.content
        assert json.loads(req.content) == {
            "query": "제품",
            "type": "fast",
            "numResults": 1,
            "contents": {"text": {"maxCharacters": 800}},
        }
        row = {
            "url": "https://catalog.example/report?gclid=test&a=1",
            "title": "<h1>참고 자료</h1>",
            "text": "A &amp; B " + "가" * 550,
            "publishedDate": "2026-09-20T21:00:00+09:00",
        }
        return httpx.Response(200, json={"results": [row]})

    result = await search_provider(
        "exa", {"api_key": MARKER}, query="제품", limit=0, transport=httpx.MockTransport(respond)
    )
    assert result.outcome == SearchOutcome.SUCCESS and result.requests == 1
    [doc] = result.documents
    assert doc.provider == "exa" and doc.domain == "catalog.example"
    assert doc.title == "참고 자료" and doc.url == "https://catalog.example/report?a=1"
    assert doc.published_at == "2026-09-20T12:00:00+00:00"
    assert doc.excerpt.startswith("A & B ") and len(doc.excerpt) == 500


def test_malformed_or_reflected_result_fields_are_not_published() -> None:
    entry = {"url": "https://catalog.example/1", "title": "자료", "text": "<b>설명</b>"}
    reflected = quote(quote(MARKER, safe=""), safe="")
    payload = {
        "results": [
            None,
            {**entry, "title": None},
            {**entry, "url": None},
            {**entry, "url": "https://catalog.example/?token=synthetic"},
            {**entry, "text": MARKER},
            {**entry, "title": reflected},
            {**entry, "publishedDate": "2026-12-19"},
            entry,
        ]
    }
    [doc] = parse_search_response(
        "exa", payload, fetched_at=FETCHED, secrets=(MARKER, "2026-12-19")
    )
    assert doc.published_at is None and doc.fetched_at == FETCHED
    assert doc.title == "자료" and doc.excerpt == "설명"
    assert canonical_document_url("https://catalog.example/" + "x" * 2000) is None
    assert canonical_document_url("https://catalog.example:invalid/x") is None
    assert normalized_publication_date("지난 주") is None


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, SearchOutcome.AUTHENTICATION_FAILED),
        (403, SearchOutcome.FORBIDDEN),
        (429, SearchOutcome.RATE_LIMITED),
        (503, SearchOutcome.NETWORK_ERROR),
    ],
)
async def test_failed_vertical_stops_without_retry_or_exposing_upstream_content(
    status: int, expected: SearchOutcome, caplog: pytest.LogCaptureFixture
) -> None:
    calls = 0

    def respond(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, text=MARKER)

    result = await search_provider(
        "naver_hub", NAVER, query="제품", transport=httpx.MockTransport(respond)
    )
    assert calls == result.requests == 1 and result.outcome == expected
    assert result.warning and result.documents == []
    assert MARKER not in repr(result) + caplog.text


async def test_partial_results_keep_only_verified_documents_after_second_timeout() -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("shop.json"):
            raise httpx.ReadTimeout(MARKER)
        return httpx.Response(
            200, json={"items": [{"link": "https://catalog.example", "title": "첫 문서"}]}
        )

    result = await search_provider(
        "naver_hub", NAVER, query="제품", transport=httpx.MockTransport(respond)
    )
    assert result.requests == 2 and result.outcome == SearchOutcome.PARTIAL
    assert result.warning and MARKER not in repr(result)
    assert [row.title for row in result.documents] == ["첫 문서"]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"web": {"results": []}}, SearchOutcome.EMPTY),
        (
            {"web": {"results": [{"url": "https://catalog.example", "title": "공개 자료"}]}},
            SearchOutcome.SUCCESS,
        ),
        ({"web": None}, SearchOutcome.PARSE_ERROR),
        ([], SearchOutcome.PARSE_ERROR),
        ("malformed", SearchOutcome.PARSE_ERROR),
        ("unsupported", SearchOutcome.POLICY_BLOCKED),
        ("timeout", SearchOutcome.NETWORK_ERROR),
    ],
)
async def test_brave_distinguishes_empty_malformed_blocked_and_failed_results(
    payload: Any, expected: SearchOutcome
) -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        assert req.headers["X-Subscription-Token"] == MARKER
        assert req.url.params["search_lang"] == "fr" and req.url.params["count"] == "2"
        if payload == "malformed":
            return httpx.Response(200, content=b"not-json")
        if payload == "unsupported":
            return httpx.Response(200, headers={"content-encoding": "unsupported"})
        if payload == "timeout":
            raise httpx.ReadTimeout(MARKER)
        return httpx.Response(200, json=payload)

    result = await search_provider(
        "brave",
        {"api_key": MARKER},
        query="제품",
        language="fr",
        limit=2,
        transport=httpx.MockTransport(respond),
    )
    assert result.requests == 1 and result.outcome == expected
    assert bool(result.documents) == (expected == SearchOutcome.SUCCESS)
    assert bool(result.warning) == (expected not in (SearchOutcome.SUCCESS, SearchOutcome.EMPTY))
    assert MARKER not in repr(result)


async def test_search_cancellation_closes_transport_instead_of_reporting_empty_results() -> None:
    class Cancellable(httpx.MockTransport):
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    def abort(_req: httpx.Request) -> httpx.Response:
        raise asyncio.CancelledError

    transport = Cancellable(abort)
    with pytest.raises(asyncio.CancelledError):
        await search_provider("brave", {"api_key": MARKER}, query="제품", transport=transport)
    assert transport.closed
