"""이미지 내려받기가 주소 검증·robots.txt·요청 간격을 지키는지 가짜 전송으로 검증한다."""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import time
from collections.abc import Iterator

import httpx
import pytest

from sooljang.infrastructure.external import safe_http, web_images
from sooljang.infrastructure.external.web_images import (
    ImageBlockedError,
    ImageFetchError,
    fetch_image,
    reset_image_fetch_state,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic"
URL = "https://shop.example/bottle.png?size=1"
OPEN = httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
type Answer = httpx.Response | Exception


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(web_images, "MIN_INTERVAL_SECONDS", 0.0)
    reset_image_fetch_state()
    yield
    reset_image_fetch_state()


class Web:
    """주소별로 정해 둔 답을 돌려주고 받은 요청을 기록한다."""

    def __init__(self, answers: dict[str, Answer]) -> None:
        self.answers = answers
        self.sent: list[str] = []
        self.times: list[tuple[str, float]] = []
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._respond)

    def _respond(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(request)
        self.sent.append(url)
        self.times.append((url, time.monotonic()))
        answer = self.answers.get(url, httpx.Response(404))
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)


def moved(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


async def test_image_is_fetched_after_robots_with_an_anonymous_agent() -> None:
    web = Web({"https://shop.example/robots.txt": OPEN, URL: httpx.Response(200, content=PNG)})
    image = await fetch_image(URL, transport=web.transport)
    assert image.data == PNG
    assert image.sha256 == hashlib.sha256(PNG).hexdigest()
    assert image.fetched_at.tzinfo is not None
    assert web.sent == ["https://shop.example/robots.txt", URL]
    for request in web.requests:
        assert "sooljang" not in request.headers["user-agent"].lower()
        assert not {"cookie", "authorization", "referer"} & set(request.headers)


@pytest.mark.parametrize(
    ("robots", "fetched"),
    [
        (httpx.Response(200, text="User-agent: *\nDisallow: /*.png?size=\n"), False),
        (httpx.Response(200, text="User-agent: *\nCrawl-delay: 60\n"), False),
        (httpx.Response(200, text="<html>not robots</html>"), True),
        (httpx.Response(404), True),
        (httpx.Response(403), True),
        (httpx.Response(429), False),
        (httpx.Response(503), False),
        (httpx.ConnectError("down"), False),
    ],
)
async def test_robots_answer_decides_whether_the_image_is_requested(
    robots: Answer, fetched: bool
) -> None:
    web = Web({"https://shop.example/robots.txt": robots, URL: httpx.Response(200, content=PNG)})
    if fetched:
        assert (await fetch_image(URL, transport=web.transport)).data == PNG
    else:
        with pytest.raises(ImageBlockedError):
            await fetch_image(URL, transport=web.transport)
    assert (URL in web.sent) is fetched


async def test_every_redirect_target_asks_its_own_robots() -> None:
    web = Web(
        {
            "https://shop.example/robots.txt": moved("https://www.shop.example/robots.txt"),
            "https://www.shop.example/robots.txt": OPEN,
            URL: moved("//cdn.example/a.png"),
            "https://cdn.example/robots.txt": httpx.Response(404),
            "https://cdn.example/a.png": httpx.Response(200, content=PNG),
        }
    )
    assert (await fetch_image(URL, transport=web.transport)).data == PNG
    assert web.sent == list(web.answers)

    reset_image_fetch_state()
    web.answers["https://cdn.example/robots.txt"] = httpx.Response(
        200, text="User-agent: *\nDisallow: /"
    )
    with pytest.raises(ImageBlockedError):
        await fetch_image(URL, transport=web.transport)
    assert web.sent.count("https://cdn.example/a.png") == 1


UNSAFE = [
    "ftp://shop.example/a.png",
    "mailto:someone@shop.example",
    "https://user:secret@shop.example/a.png",
    "https://shop.example:8443/a.png",
    "https://localhost/a.png",
    "http://127.0.0.1/a.png",
    "http://169.254.169.254/latest/meta-data",
    "http://[::1]/a.png",
    "http://[::1",
    "https://" + "a" * 70 + ".example/a.png",
]


@pytest.mark.parametrize(
    "url", [*UNSAFE, "", "not a url", "bottle.png", "https://", "https://shop.example/a b.png"]
)
async def test_unsafe_address_never_reaches_the_network(url: str) -> None:
    web = Web({})
    with pytest.raises(ImageFetchError) as failure:
        await fetch_image(url, transport=web.transport)
    assert not web.sent
    assert "secret" not in str(failure.value)


@pytest.mark.parametrize("location", UNSAFE)
async def test_redirect_to_an_unsafe_address_is_not_followed(location: str) -> None:
    web = Web({"https://shop.example/robots.txt": OPEN, URL: moved(location)})
    with pytest.raises(ImageFetchError):
        await fetch_image(URL, transport=web.transport)
    assert web.sent == ["https://shop.example/robots.txt", URL]


async def test_private_dns_answer_is_rejected_even_when_the_name_looks_public(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def private(_host: str, _port: int) -> list[str]:
        return ["10.0.0.7"]

    monkeypatch.setattr(web_images, "resolve_public_addresses", private)
    web = Web({URL: httpx.Response(200, content=PNG)})
    with pytest.raises(ImageFetchError):
        await fetch_image(URL, transport=web.transport)
    assert not web.sent


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(200, text="<html>shop</html>"), "이미지가 아닌"),
        (httpx.Response(200, content=b""), "이미지가 아닌"),
        (httpx.Response(200, content=PNG + b"0" * 2000), "너무 큽니다"),
        (httpx.Response(404), "내려받지 못했습니다"),
        (httpx.ReadTimeout("slow"), "내려받지 못했습니다"),
    ],
)
async def test_failure_reason_is_plain_and_hides_the_address(
    answer: Answer, message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_images, "MAX_IMAGE_BYTES", 1000)
    web = Web({"https://shop.example/robots.txt": OPEN, URL: answer})
    with pytest.raises(ImageFetchError, match=message) as failure:
        await fetch_image(URL, transport=web.transport)
    assert "shop.example" not in str(failure.value)
    assert not isinstance(failure.value, ImageBlockedError)


async def test_endless_redirects_stop() -> None:
    web = Web({"https://shop.example/robots.txt": OPEN, URL: moved(URL)})
    with pytest.raises(ImageFetchError):
        await fetch_image(URL, transport=web.transport)
    assert web.sent.count(URL) == web_images.MAX_HOPS


async def test_same_site_is_asked_once_for_robots_and_spaced_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web_images, "MIN_INTERVAL_SECONDS", 0.08)
    urls = [f"https://shop.example/{n}.png" for n in range(3)]
    other = "https://other.example/a.png"
    web = Web({url: httpx.Response(200, content=PNG) for url in [*urls, other]})
    await asyncio.gather(*(fetch_image(url, transport=web.transport) for url in [*urls, other]))
    assert web.sent.count("https://shop.example/robots.txt") == 1
    at = dict(web.times)
    shop = sorted(at[url] for url in urls)
    assert min(b - a for a, b in zip(shop, shop[1:], strict=False)) >= 0.07
    assert at[other] < shop[1]


async def test_a_stalled_machine_does_not_bunch_requests_to_one_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """차례를 기다리던 요청들이 멈칫한 뒤 한꺼번에 깨어나도 간격은 그대로다."""
    monkeypatch.setattr(web_images, "MIN_INTERVAL_SECONDS", 0.05)
    sent: list[float] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        sent.append(time.monotonic())
        if len(sent) == 1:
            time.sleep(0.3)  # 이벤트 루프 전체가 다음 차례들을 지나칠 만큼 멈춘다
        return httpx.Response(200, content=PNG)

    transport = httpx.MockTransport(respond)
    urls = [f"https://shop.example/{n}.png" for n in range(4)]
    await asyncio.gather(*(fetch_image(url, transport=transport) for url in urls))
    assert min(b - a for a, b in itertools.pairwise(sent)) >= 0.049


async def test_requests_waiting_for_a_free_connection_keep_their_distance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """다른 사이트가 연결을 모두 쓰는 동안 밀린 요청이, 자리가 났을 때 붙어 나가지 않는다."""
    monkeypatch.setattr(web_images, "MIN_INTERVAL_SECONDS", 0.05)
    busy = [f"https://slow{n}.example/a.png" for n in range(safe_http._PROCESS_LIMIT)]
    occupied = asyncio.Semaphore(0)
    released = asyncio.Event()
    sent: list[float] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "shop.example":
            sent.append(time.monotonic())
        else:
            occupied.release()
            await released.wait()
        return httpx.Response(200, content=PNG)

    transport = httpx.MockTransport(respond)
    urls = [f"https://shop.example/{n}.png" for n in range(3)]
    # 규칙은 미리 받아 둔다. 연결이 모두 차면 robots.txt 도 기다려야 하기 때문이다.
    await fetch_image("https://shop.example/first.png", transport=transport)
    async with asyncio.TaskGroup() as group:
        for url in busy:
            group.create_task(fetch_image(url, transport=transport))
        for _ in busy:
            await occupied.acquire()
        for url in urls:
            group.create_task(fetch_image(url, transport=transport))
        await asyncio.sleep(0.25)
        assert len(sent) == 1
        released.set()
    assert min(b - a for a, b in itertools.pairwise(sent[1:])) >= 0.049


async def test_crawl_delay_of_the_site_is_respected(monkeypatch: pytest.MonkeyPatch) -> None:
    urls = [f"https://shop.example/{n}.png" for n in range(2)]
    web = Web({url: httpx.Response(200, content=PNG) for url in urls})
    web.answers["https://shop.example/robots.txt"] = httpx.Response(
        200, text="User-agent: *\nCrawl-delay: 0.1\n"
    )
    for url in urls:
        await fetch_image(url, transport=web.transport)
    at = dict(web.times)
    assert at[urls[1]] - at[urls[0]] >= 0.09


async def test_unreachable_robots_is_asked_again_later_but_rules_are_remembered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    robots = "https://shop.example/robots.txt"
    web = Web({robots: httpx.Response(503), URL: httpx.Response(200, content=PNG)})
    with pytest.raises(ImageBlockedError):
        await fetch_image(URL, transport=web.transport)
    with pytest.raises(ImageBlockedError):
        await fetch_image(URL, transport=web.transport)
    assert web.sent == [robots]

    reset_image_fetch_state()
    monkeypatch.setattr(web_images, "ROBOTS_RETRY_SECONDS", 0.0)
    with pytest.raises(ImageBlockedError):
        await fetch_image(URL, transport=web.transport)
    web.answers[robots] = OPEN
    await fetch_image(URL, transport=web.transport)
    await fetch_image(URL, transport=web.transport)
    assert web.sent.count(robots) == 3


async def test_a_cancelled_robots_request_does_not_block_the_next_visitor() -> None:
    started = asyncio.Event()
    hang = True

    async def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt" and hang:
            started.set()
            await asyncio.Event().wait()
        return httpx.Response(200, content=PNG if request.url.path != "/robots.txt" else b"")

    transport = httpx.MockTransport(respond)
    first = asyncio.create_task(fetch_image(URL, transport=transport))
    await started.wait()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    hang = False
    assert (await fetch_image(URL, transport=transport)).data == PNG


async def test_old_sites_are_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_images, "MAX_SITES", 2)
    urls = [f"https://s{n}.example/a.png" for n in range(3)]
    web = Web({url: httpx.Response(200, content=PNG) for url in urls})
    for url in [*urls, urls[0], urls[0]]:
        await fetch_image(url, transport=web.transport)
    assert web.sent.count("https://s0.example/robots.txt") == 2
