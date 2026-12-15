"""경량 외부 웹 검색 어댑터 (v2.0: Naver / Brave / Exa).

HTTP 송신과 순수 문서 파싱을 분리하고 원문 HTML 을 보관하지 않는다.
`SafeHttpClient` 를 통해 허용 호스트·DNS 검증·리다이렉트·응답 크기 제한을 적용한다.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

import httpx

from sooljang.infrastructure.external.safe_http import (
    HttpLimits,
    SafeHttpClient,
    UnsafeRequest,
    validate_url,
)

SEARCH_KINDS = frozenset({"naver_hub", "naver_legacy", "brave", "exa"})
_SECRET_QUERY = re.compile(r"token|secret|password|api.?key|authorization|signature", re.I)
_TAG_RE = re.compile(r"<[^>]+>")


class SearchOutcome(StrEnum):
    SUCCESS = "success"
    EMPTY = "empty"
    PARTIAL = "partial"
    AUTHENTICATION_FAILED = "authentication_failed"
    FORBIDDEN = "forbidden"
    RATE_LIMITED = "rate_limited"
    NETWORK_ERROR = "network_error"
    PARSE_ERROR = "parse_error"
    POLICY_BLOCKED = "policy_blocked"


@dataclass(frozen=True)
class ProviderRequest:
    method: str
    url: str
    headers: dict[str, str]
    params: dict[str, str] = field(default_factory=dict)
    body: dict[str, Any] | None = None


@dataclass
class SearchDocument:
    id: str
    url: str
    domain: str
    title: str
    excerpt: str
    fetched_at: datetime
    published_at: str | None = None
    provider: str = ""


@dataclass
class SearchResult:
    outcome: SearchOutcome
    documents: list[SearchDocument] = field(default_factory=list)
    warning: str | None = None
    requests: int = 0


def canonical_document_url(value: Any) -> str | None:
    """추적 파라미터를 제거하고 공개 HTTP(S) URL 만 허용한다."""
    if not isinstance(value, str) or len(value) > 2000:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (
            parts.scheme not in {"https", "http"}
            or not host
            or parts.username is not None
            or parts.password is not None
            or parts.port not in {None, 80, 443}
            or any(_SECRET_QUERY.search(key) for key, _ in parse_qsl(parts.query))
        ):
            return None
        ascii_host = host.encode("idna").decode("ascii").lower()
        validate_url(value, allowed_hosts=frozenset({ascii_host}))
        query = urlencode(
            [
                (k, v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
                if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid"}
            ]
        )
        return urlunsplit(
            (parts.scheme, parts.netloc.lower(), parts.path or "/", query, parts.fragment)
        )
    except ValueError, UnsafeRequest:
        return None


def _reflects_credentials(value: str, secrets: tuple[str, ...]) -> bool:
    while True:
        if any(secret and secret in value for secret in secrets):
            return True
        decoded = unquote(value)
        if decoded == value:
            return False
        value = decoded


def plain_excerpt(value: Any, limit: int = 500) -> str:
    """HTML 태그를 제거한 짧은 순수 텍스트 발췌를 반환한다."""
    if not isinstance(value, str):
        return ""
    stripped = _TAG_RE.sub(" ", value[:20_000])
    unescaped = html.unescape(stripped)
    return " ".join(unescaped.split())[:limit]


def normalized_publication_date(value: Any) -> str | None:
    """제공자가 명시한 절대 날짜만 정규화한다."""
    if not isinstance(value, str):
        return None
    try:
        text = value.strip()
        if re.fullmatch(r"\d{8}", text):
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(UTC).isoformat() if parsed.tzinfo else parsed.date().isoformat()
    except ValueError, OverflowError:
        return None


def build_search_requests(
    kind: str,
    credentials: dict[str, str],
    *,
    query: str,
    limit: int = 6,
    language: str = "ko",
) -> list[ProviderRequest]:
    """검색 제공자별 요청 사양을 생성한다."""
    clean_query = query.strip()
    if kind not in SEARCH_KINDS or not clean_query or len(clean_query) > 300:
        raise ValueError("검색 제공자와 검색어를 확인하세요")

    count = max(1, min(limit, 10))
    if kind in {"naver_hub", "naver_legacy"}:
        client_id = (credentials.get("client_id") or "").strip()
        client_secret = (credentials.get("client_secret") or "").strip()
        if not client_id or not client_secret:
            raise ValueError("Naver 검색 인증 키(client_id, client_secret)가 필요합니다")
        headers = {
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
            "Accept": "application/json",
        }
        return [
            ProviderRequest(
                "GET",
                f"https://openapi.naver.com/v1/search/{vertical}.json",
                headers,
                {"query": clean_query, "display": str(count), "start": "1"},
            )
            for vertical in ("webkr", "shop")
        ]

    if kind == "brave":
        api_key = (credentials.get("api_key") or "").strip()
        if not api_key:
            raise ValueError("Brave 검색 API 키가 필요합니다")
        return [
            ProviderRequest(
                "GET",
                "https://api.search.brave.com/res/v1/web/search",
                {"X-Subscription-Token": api_key, "Accept": "application/json"},
                {
                    "q": clean_query,
                    "count": str(count),
                    "result_filter": "web",
                    "text_decorations": "false",
                    "search_lang": language,
                },
            )
        ]

    api_key = (credentials.get("api_key") or "").strip()
    if not api_key:
        raise ValueError("Exa 검색 API 키가 필요합니다")
    return [
        ProviderRequest(
            "POST",
            "https://api.exa.ai/search",
            {
                "x-api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            body={
                "query": clean_query,
                "type": "fast",
                "numResults": count,
                "contents": {"text": {"maxCharacters": 800}},
            },
        )
    ]


def parse_search_response(
    kind: str,
    payload: Any,
    *,
    fetched_at: datetime,
    secrets: tuple[str, ...] = (),
) -> list[SearchDocument]:
    if not isinstance(payload, dict):
        raise ValueError("검색 응답 형식을 확인할 수 없습니다")

    if kind.startswith("naver_"):
        rows = payload.get("items")
    elif kind == "brave":
        web = payload.get("web", {})
        rows = web.get("results", []) if isinstance(web, dict) else None
    else:
        rows = payload.get("results")

    if not isinstance(rows, list):
        raise ValueError("검색 결과 목록이 없습니다")

    results: list[SearchDocument] = []
    seen_urls: set[str] = set()
    for row in rows[:10]:
        if not isinstance(row, dict):
            continue
        url = canonical_document_url(
            row.get("link") if kind.startswith("naver_") else row.get("url")
        )
        title = plain_excerpt(row.get("title"), 300)
        if kind == "exa":
            raw_text = row.get("text") or ""
        elif kind.startswith("naver_") and row.get("lprice"):
            mall = plain_excerpt(row.get("mallName"), 80)
            raw_text = f"최저가 {row.get('lprice')}원" + (f" · {mall}" if mall else "")
        else:
            raw_text = row.get("description") or ""
        excerpt = plain_excerpt(raw_text)
        if (
            not url
            or url in seen_urls
            or not title
            or _reflects_credentials(url + title + excerpt, secrets)
        ):
            continue
        seen_urls.add(url)
        published = normalized_publication_date(
            row.get("publishedDate") or row.get("postdate") or row.get("page_age")
        )
        if published and _reflects_credentials(published, secrets):
            published = None
        results.append(
            SearchDocument(
                id=hashlib.sha256(url.encode()).hexdigest()[:24],
                url=url,
                domain=urlsplit(url).hostname or "",
                title=title,
                excerpt=excerpt,
                fetched_at=fetched_at,
                published_at=published,
                provider=kind,
            )
        )
    return results


async def search_provider(
    kind: str,
    credentials: dict[str, str],
    *,
    query: str,
    limit: int = 6,
    language: str = "ko",
    transport: httpx.AsyncBaseTransport | None = None,
) -> SearchResult:
    """안전한 HTTP 클라이언트로 단일 검색 제공자를 조회한다."""
    requests = build_search_requests(kind, credentials, query=query, limit=limit, language=language)
    documents: list[SearchDocument] = []
    seen_urls: set[str] = set()
    outcome = SearchOutcome.EMPTY
    count = 0
    secrets = tuple(credentials.values())

    try:
        host = httpx.URL(requests[0].url).host
        async with (
            asyncio.timeout(15),
            SafeHttpClient(
                [host],
                credential_host=host,
                credential_headers=requests[0].headers,
                transport=transport,
                limits=HttpLimits(deadline_seconds=15, max_retries=0, max_redirects=0),
            ) as client,
        ):
            for req in requests:
                count += 1
                response = await client.request(
                    req.method, req.url, params=req.params, json=req.body
                )
                if response.status_code != 200:
                    outcome = {
                        401: SearchOutcome.AUTHENTICATION_FAILED,
                        403: SearchOutcome.FORBIDDEN,
                        429: SearchOutcome.RATE_LIMITED,
                    }.get(response.status_code, SearchOutcome.NETWORK_ERROR)
                    break
                parsed = parse_search_response(
                    kind,
                    response.json(),
                    fetched_at=datetime.now(UTC),
                    secrets=secrets,
                )
                for doc in parsed:
                    if doc.url not in seen_urls:
                        seen_urls.add(doc.url)
                        documents.append(doc)
            else:
                outcome = SearchOutcome.SUCCESS if documents else SearchOutcome.EMPTY
    except UnsafeRequest:
        outcome = SearchOutcome.POLICY_BLOCKED
    except httpx.HTTPError, TimeoutError:
        outcome = SearchOutcome.NETWORK_ERROR
    except ValueError, TypeError:
        outcome = SearchOutcome.PARSE_ERROR

    failed = outcome not in {SearchOutcome.SUCCESS, SearchOutcome.EMPTY}
    return SearchResult(
        outcome=SearchOutcome.PARTIAL if failed and documents else outcome,
        documents=documents,
        requests=count,
        warning="일부 검색을 완료하지 못했습니다." if failed else None,
    )
