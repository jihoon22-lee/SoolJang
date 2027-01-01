"""인터넷 이미지 한 장을 내려받는 경계.

주소는 처음과 리다이렉트마다 공개 HTTP(S) 주소인지 다시 검증한다. 요청하기 전에 그 서버의
robots.txt 를 확인하고, 같은 서버에는 한 번에 하나씩 간격을 두고 보낸다. 받은 내용은 이미지
형식인지만 보며, 해독과 크기 조정은 부르는 쪽이 맡는다. 예외 문장은 사용자에게 보여도 되며
주소를 담지 않는다.
"""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import weakref
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from urllib.parse import urljoin

import httpx

from sooljang.clock import utc_now
from sooljang.infrastructure.external.robots import RobotsRules
from sooljang.infrastructure.external.safe_http import (
    HttpLimits,
    ResponseTooLarge,
    SafeHttpClient,
    UnsafeRequest,
    resolve_public_addresses,
)
from sooljang.infrastructure.storage import sniff_image_extension

AGENT = "personal-image-fetch"
_HEADERS = {
    "user-agent": f"Mozilla/5.0 (compatible; {AGENT}/1.0)",
    "accept": "image/webp,image/png,image/jpeg,*/*;q=0.1",
    "accept-language": "ko,en;q=0.8",
}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_ROBOTS_BYTES = 512 * 1024
#: 리다이렉트를 포함해 한 주소에 보내는 요청 수.
MAX_HOPS = 5
#: robots.txt 확인과 차례 기다리기를 포함하는 요청 하나의 상한.
DEADLINE_SECONDS = 15.0
MIN_INTERVAL_SECONDS = 1.0
#: 이보다 긴 간격을 요구하는 서버는 기다리지 않고 포기한다.
MAX_INTERVAL_SECONDS = 5.0
ROBOTS_TTL_SECONDS = 3600.0
#: 확인하지 못한 결과는 짧게만 기억해, 다시 찾을 때 새로 물어본다.
ROBOTS_RETRY_SECONDS = 60.0
MAX_SITES = 256

#: 요청을 보내기 직전에 부른다. 요청이 끝날 때까지 쥘 것은 받은 묶음에 넣는다.
type Permission = Callable[[AsyncExitStack[bool | None], httpx.Request], Awaitable[None]]


class ImageFetchError(Exception):
    """이미지를 받지 못한 이유."""


class ImageBlockedError(ImageFetchError):
    """그 사이트가 자동 내려받기를 허용하지 않거나, 허용하는지 확인할 수 없다."""


@dataclass(frozen=True, slots=True)
class WebImage:
    data: bytes
    sha256: str
    fetched_at: datetime.datetime


@dataclass(slots=True)
class _Site:
    """서버 하나의 robots 규칙과 요청 차례."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    rules: RobotsRules | None = None
    valid_until: float = float("-inf")
    turn: asyncio.Lock = field(default_factory=asyncio.Lock)
    free_at: float = float("-inf")


_SITES: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, _Site]] = (
    weakref.WeakKeyDictionary()
)


def reset_image_fetch_state() -> None:
    _SITES.clear()


def _site(origin: str) -> _Site:
    sites = _SITES.setdefault(asyncio.get_running_loop(), {})
    sites[origin] = site = sites.pop(origin, None) or _Site()
    while len(sites) > MAX_SITES:
        del sites[next(iter(sites))]
    return site


@asynccontextmanager
async def _turn(site: _Site, interval: float) -> AsyncGenerator[None]:
    """앞 요청이 끝나고 간격이 지난 뒤에 들어가, 이 요청이 끝날 때까지 다음 요청을 세워 둔다.

    보낼 시각을 미리 나눠 주면 컴퓨터가 멈칫했거나 빈 연결을 기다린 요청들이 한꺼번에 나간다.
    """
    clock = asyncio.get_running_loop().time
    async with site.turn:
        await asyncio.sleep(site.free_at - clock())
        try:
            yield
        finally:
            site.free_at = clock() + interval


async def _get(
    url: str,
    *,
    max_bytes: int,
    permission: Permission | None,
    transport: httpx.AsyncBaseTransport | None,
) -> httpx.Response:
    """리다이렉트마다 주소를 새로 검증하며 따라간다."""
    limits = HttpLimits(
        deadline_seconds=DEADLINE_SECONDS, max_response_bytes=max_bytes, max_retries=0
    )
    for _ in range(MAX_HOPS):
        try:
            host = httpx.URL(url).host
        except httpx.InvalidURL, ValueError:
            raise UnsafeRequest("Invalid URL") from None
        async with (
            AsyncExitStack() as held,
            SafeHttpClient(
                [host],
                before_request=partial(permission, held) if permission else None,
                limits=limits,
                transport=transport,
                resolver=resolve_public_addresses,
            ) as client,
        ):
            response = await client.get(
                url, headers=_HEADERS, robots=permission is None, follow_redirects=False
            )
        location = response.headers.get("location")
        if not response.is_redirect or not location:
            return response
        try:
            url = urljoin(url, location)
        except ValueError:
            raise UnsafeRequest("Invalid redirect URL") from None
    raise httpx.TooManyRedirects("External redirect limit exceeded")


async def _rules(
    origin: str, site: _Site, transport: httpx.AsyncBaseTransport | None
) -> RobotsRules | None:
    """그 서버의 규칙. 확인할 수 없으면 `None` 이다."""
    clock = asyncio.get_running_loop().time
    async with site.lock:
        if clock() < site.valid_until:
            return site.rules
        try:
            response = await _get(
                f"{origin}/robots.txt",
                max_bytes=MAX_ROBOTS_BYTES,
                permission=None,
                transport=transport,
            )
        except httpx.HTTPError:
            site.rules = None
        else:
            if response.status_code == 200:
                site.rules = RobotsRules.parse(response.text, AGENT)
            elif 400 <= response.status_code < 500 and response.status_code != 429:
                site.rules = RobotsRules()
            else:
                site.rules = None
        site.valid_until = clock() + (
            ROBOTS_RETRY_SECONDS if site.rules is None else ROBOTS_TTL_SECONDS
        )
        return site.rules


async def fetch_image(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> WebImage:
    """이미지를 내려받는다. 받지 못하면 `ImageFetchError` 를 낸다."""

    async def ask_first(held: AsyncExitStack[bool | None], request: httpx.Request) -> None:
        origin = f"{request.url.scheme}://{request.url.netloc.decode('ascii')}"
        site = _site(origin)
        rules = await _rules(origin, site, transport)
        if rules is None:
            raise ImageBlockedError("이 사이트가 내려받기를 허용하는지 확인하지 못했습니다")
        interval = max(MIN_INTERVAL_SECONDS, rules.crawl_delay or 0.0)
        path = request.url.raw_path.decode("ascii")
        if interval > MAX_INTERVAL_SECONDS or not rules.allows(path):
            raise ImageBlockedError("이 사이트는 이미지 내려받기를 허용하지 않습니다")
        await held.enter_async_context(_turn(site, interval))

    try:
        response = await _get(
            url, max_bytes=MAX_IMAGE_BYTES, permission=ask_first, transport=transport
        )
    except UnsafeRequest:
        raise ImageFetchError("열 수 없는 주소입니다") from None
    except ResponseTooLarge:
        raise ImageFetchError("이미지가 너무 큽니다") from None
    except httpx.HTTPError:
        raise ImageFetchError("이미지를 내려받지 못했습니다") from None
    if response.status_code != 200:
        raise ImageFetchError("이미지를 내려받지 못했습니다")
    data = response.content
    if sniff_image_extension(data) is None:
        raise ImageFetchError("이미지가 아닌 주소입니다")
    return WebImage(data=data, sha256=hashlib.sha256(data).hexdigest(), fetched_at=utc_now())
