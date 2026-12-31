"""인터넷에서 상품 이미지 주소를 찾는 경계(Exa).

문서 검색과 달리 본문을 받지 않고, 페이지마다 알려 주는 이미지 주소만 읽는다. 예외 문장은 사용자에게
보여도 된다.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from sooljang.domain.cover_match import FoundImage
from sooljang.infrastructure.external.safe_http import HttpLimits, SafeHttpClient
from sooljang.infrastructure.external.search import (
    canonical_document_url,
    plain_excerpt,
    reflects_credentials,
)

_HOST = "api.exa.ai"
PAGES = 8
LINKS_PER_PAGE = 4
DEADLINE_SECONDS = 15.0

_REFUSED = {
    401: "Exa 검색 키가 맞지 않습니다. 설정에서 키를 확인하세요",
    402: "Exa에 남은 사용량이 없습니다",
    403: "Exa가 검색을 거절했습니다. 설정에서 키를 확인하세요",
    429: "Exa 검색을 너무 자주 불렀습니다. 잠시 후 다시 시도하세요",
}


class ImageSearchError(Exception):
    """이미지를 검색하지 못한 이유. 결과가 없는 것과 구분한다."""


def _is_address(value: Any) -> bool:
    if not isinstance(value, str) or len(value) > 2000:
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname)


def parse_images(payload: Any, *, secret: str) -> list[FoundImage]:
    rows = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ImageSearchError("이미지 검색 결과를 읽지 못했습니다")
    found: list[FoundImage] = []
    for row in rows[:PAGES]:
        if not isinstance(row, dict):
            continue
        page = canonical_document_url(row.get("url"))
        if page is None:
            continue
        title = plain_excerpt(row.get("title"), 200)
        extras = row.get("extras")
        links = extras.get("imageLinks") if isinstance(extras, dict) else None
        links = links[:LINKS_PER_PAGE] if isinstance(links, list) else []
        found += [
            FoundImage(link, page, title)
            for link in (row.get("image"), *links)
            if _is_address(link) and not reflects_credentials(f"{link} {page} {title}", (secret,))
        ]
    return found


async def search_images(
    api_key: str, query: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> list[FoundImage]:
    """검색어로 찾은 페이지의 이미지 주소. 검색하지 못하면 `ImageSearchError` 를 낸다."""
    try:
        async with SafeHttpClient(
            [_HOST],
            credential_host=_HOST,
            credential_headers={"x-api-key": api_key},
            limits=HttpLimits(deadline_seconds=DEADLINE_SECONDS, max_retries=0, max_redirects=0),
            transport=transport,
        ) as client:
            response = await client.request(
                "POST",
                f"https://{_HOST}/search",
                json={
                    "query": query,
                    "type": "auto",
                    "numResults": PAGES,
                    "contents": {"extras": {"imageLinks": LINKS_PER_PAGE}},
                },
            )
        if response.status_code != 200:
            raise ImageSearchError(
                _REFUSED.get(response.status_code, "이미지 검색이 응답하지 않습니다")
            )
        payload = response.json()
    except httpx.HTTPError, ValueError:
        raise ImageSearchError("이미지 검색에 연결하지 못했습니다") from None
    return parse_images(payload, secret=api_key)
