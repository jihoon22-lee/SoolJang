"""실제 DNS나 네트워크 연결 없이 외부 요청 경계의 동작과 정리를 검증한다."""

from __future__ import annotations

import asyncio
import gzip
import socket
import zlib
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from typing import Any

import httpx
import pytest

from sooljang.infrastructure.external.safe_http import (
    HttpLimits,
    ResponseTooLarge,
    SafeHttpClient,
    UnsafeRequest,
    resolve_public_addresses,
    validate_url,
)

HOST = "source.example"
URL = f"https://{HOST}/search"
MARKER = "synthetic-marker"
PUBLIC_IP = "93.184.216.34"


@pytest.mark.parametrize(
    "options",
    [
        {"deadline_seconds": 0},
        {"io_timeout_seconds": float("nan")},
        {"max_retry_after_seconds": -1},
        {"max_retry_after_seconds": float("inf")},
        {"max_request_bytes": 0},
        {"max_response_bytes": -1},
        {"max_concurrency": 0},
        {"max_redirects": -1},
        {"max_retries": -1},
    ],
)
def test_invalid_limits_are_rejected_before_a_request(options: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        HttpLimits(**options)


@pytest.mark.parametrize(
    "url",
    [
        "https://source.example/invalid path",
        "https://source.example:invalid/path",
        "ftp://source.example/path",
        "https://user@source.example/path",
        "https://source.example:444/path",
        "https://other.example/path",
        "https://source.example./path",
        "https://single-label/path",
        "http://127.0.0.1/path",
    ],
)
def test_rejected_url_is_not_copied_into_the_error(url: str) -> None:
    with pytest.raises(UnsafeRequest) as rejected:
        validate_url(f"{url}?q={MARKER}", frozenset({HOST}))
    assert MARKER not in str(rejected.value)


def test_hosts_and_credentials_must_be_explicit_and_cannot_replace_routing_headers() -> None:
    with pytest.raises(UnsafeRequest):
        SafeHttpClient(["x" * 64 + ".example"])
    with pytest.raises(ValueError):
        SafeHttpClient([HOST], credential_host="other.example")
    with pytest.raises(ValueError):
        SafeHttpClient([HOST], credential_headers={"x-fixture": MARKER})
    for key in ("HOST", "Content-Length", "Transfer-Encoding"):
        with pytest.raises(ValueError):
            SafeHttpClient([HOST], credential_host=HOST, credential_headers={key: MARKER})


async def test_only_valid_requests_reach_the_transport_and_post_is_never_replayed() -> None:
    sent: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if len(sent) == 1:
            return httpx.Response(307, headers={"location": "/next"})
        return httpx.Response(503, headers={"retry-after": "0"})

    async with SafeHttpClient(
        [HOST], transport=httpx.MockTransport(respond), limits=HttpLimits(max_request_bytes=4)
    ) as client:
        with pytest.raises(UnsafeRequest):
            await client.request("DELETE", URL)
        with pytest.raises(UnsafeRequest):
            await client.get(URL, headers={"x-fixture": MARKER})
        for method in ("GET", "HEAD"):
            with pytest.raises(UnsafeRequest):
                await client.request(method, URL, content=b"x")
        with pytest.raises(ResponseTooLarge):
            await client.post(URL, content=b"12345")
        assert not sent
        assert (await client.post(URL, content=b"1234")).status_code == 307
        assert (await client.post(URL, content=b"5678")).status_code == 503
    assert [req.content for req in sent] == [b"1234", b"5678"]


async def test_dns_resolves_once_with_stream_addresses_and_maps_os_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, int]] = []

    async def answer(host: str, port: int, *, type: int) -> list[tuple[Any, ...]]:
        calls.append((host, port))
        assert type == socket.SOCK_STREAM
        if port == 80:
            raise OSError(MARKER)
        return [(socket.AF_INET, type, 0, "", (PUBLIC_IP, port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", answer)
    assert await resolve_public_addresses(PUBLIC_IP, 443) == [PUBLIC_IP]
    assert calls == []
    assert await resolve_public_addresses(HOST, 443) == [PUBLIC_IP]
    with pytest.raises(httpx.ConnectError) as failure:
        await resolve_public_addresses(HOST, 80)
    assert MARKER not in str(failure.value)
    assert calls == [(HOST, 443), (HOST, 80)]


@pytest.mark.parametrize("addresses", [[], [PUBLIC_IP, "127.0.0.1"], ["invalid"]])
async def test_invalid_dns_answer_stops_before_reserving_or_sending(addresses: list[str]) -> None:
    async def resolve(_host: str, _port: int) -> list[str]:
        return addresses

    async def unexpected(_request: httpx.Request) -> None:
        pytest.fail("거부된 DNS 응답으로 요청을 예약했습니다")

    async with SafeHttpClient(
        [HOST],
        before_request=unexpected,
        resolver=resolve,
        transport=httpx.MockTransport(lambda _: pytest.fail("전송하면 안 됩니다")),
    ) as client:
        with pytest.raises(UnsafeRequest):
            await client.get(URL)


async def test_redirects_and_retries_repeat_checks_without_replaying_secrets_or_cookies() -> None:
    dns: list[tuple[str, int]] = []
    checked: list[str] = []
    sent: list[httpx.Request] = []

    async def resolve(host: str, port: int) -> list[str]:
        dns.append((host, port))
        return [PUBLIC_IP]

    async def reserve(request: httpx.Request) -> None:
        checked.append(str(request.url))
        assert len(dns) == len(checked)

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        assert checked[-1] == str(request.url)
        assert request.headers["host"] == request.url.host
        assert request.headers["accept"] == "application/json"
        assert "cookie" not in request.headers
        if len(sent) == 1:
            assert request.headers["x-fixture"] == MARKER
            return httpx.Response(301, headers={"location": "/relative", "set-cookie": "a=b"})
        assert "x-fixture" not in request.headers
        if len(sent) == 2:
            return httpx.Response(302, headers={"location": "https://next.example/end"})
        if len(sent) == 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, content=b"ok")

    async with SafeHttpClient(
        [HOST, "next.example"],
        credential_host=HOST,
        credential_headers={"x-fixture": MARKER},
        before_request=reserve,
        resolver=resolve,
        transport=httpx.MockTransport(respond),
    ) as client:
        response = await client.get(
            URL + "#fragment", headers={"Accept": "application/json"}, params={"q": "a"}
        )
    assert response.content == b"ok"
    assert checked == [
        URL + "?q=a",
        "https://source.example/relative",
        "https://next.example/end",
        "https://next.example/end",
    ]
    assert dns == [(HOST, 443)] * 2 + [("next.example", 443)] * 2


async def test_robots_detail_plain_http_and_other_hosts_have_no_credentials() -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200)

    async with SafeHttpClient(
        [HOST, "next.example"],
        credential_host=HOST,
        credential_headers={"x-fixture": MARKER},
        transport=httpx.MockTransport(respond),
    ) as client:
        await client.get("https://source.example/robots.txt")
        await client.get(URL, robots=True)
        await client.get(URL, send_credentials=False)
        await client.get("http://source.example/detail")
        await client.get("https://next.example/detail")
    assert not any("x-fixture" in req.headers for req in requests)
    assert [req.extensions["sooljang_robots"] for req in requests] == [
        True,
        True,
        False,
        False,
        False,
    ]


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("https://other.example/path", UnsafeRequest),
        ("https://source.example:invalid/path", UnsafeRequest),
        (f"/reflected?q={MARKER}", UnsafeRequest),
        ("/loop", httpx.TooManyRedirects),
    ],
)
async def test_invalid_or_repeated_redirects_stop_and_report_only_the_failure(
    location: str, expected: type[Exception]
) -> None:
    sent: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(308, headers={"location": location})

    async with SafeHttpClient(
        [HOST],
        credential_host=HOST,
        credential_headers={"authorization": f"Bearer {MARKER}"},
        limits=HttpLimits(max_redirects=1),
        transport=httpx.MockTransport(respond),
    ) as client:
        with pytest.raises(expected) as failure:
            await client.request("HEAD", URL)
    assert MARKER not in str(failure.value)
    assert len(sent) == (2 if location == "/loop" else 1)


@pytest.mark.parametrize("location", ["https://other.example/next", f"/back?q={MARKER}"])
async def test_unfollowed_redirect_is_returned_without_another_request(location: str) -> None:
    sent: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(302, headers={"location": location})

    async with SafeHttpClient(
        [HOST], limits=HttpLimits(max_redirects=0), transport=httpx.MockTransport(respond)
    ) as client:
        response = await client.get(URL, follow_redirects=False)
        assert (response.status_code, response.headers["location"]) == (302, location)
        with pytest.raises(httpx.TooManyRedirects):
            await client.get(URL)
    assert sent == [URL, URL]


@pytest.mark.parametrize(
    ("retry_after", "expected_count"),
    [
        (None, 2),
        ("0", 2),
        ("5", 1),
        ("invalid", 1),
        ("Sun, 06 Nov 1994 08:49:37 GMT", 2),
        ("Sun, 06 Nov 1994 08:49:37", 1),
    ],
)
async def test_retry_after_controls_one_bounded_retry(
    retry_after: str | None, expected_count: int
) -> None:
    attempts = 0

    def unavailable(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        headers = {"retry-after": retry_after} if retry_after is not None else {}
        return httpx.Response(503, headers=headers)

    async with SafeHttpClient(
        [HOST],
        limits=HttpLimits(max_retry_after_seconds=0),
        transport=httpx.MockTransport(unavailable),
    ) as client:
        assert (await client.get(URL)).status_code == 503
    assert attempts == expected_count


class _Chunks(httpx.AsyncByteStream):
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.data[:2]
        yield self.data[2:]

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("encoding", "data"),
    [("gzip", gzip.compress(b"ok")), ("deflate", zlib.compress(b"ok")), ("identity", b"ok")],
)
async def test_exact_wire_limit_accepts_chunks_and_replaces_encoding_headers(
    encoding: str, data: bytes
) -> None:
    stream = _Chunks(data)
    headers = {"content-encoding": encoding, "content-length": str(len(data))}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, headers=headers, stream=stream))
    async with SafeHttpClient(
        [HOST], transport=transport, limits=HttpLimits(max_response_bytes=len(data))
    ) as client:
        response = await client.get(URL)
    assert stream.closed
    assert response.content == b"ok" and response.headers["content-length"] == "2"
    assert "content-encoding" not in response.headers


@pytest.mark.parametrize(
    ("headers", "data", "expected"),
    [
        ({"content-encoding": "other"}, b"", UnsafeRequest),
        ({"content-length": "invalid"}, b"", UnsafeRequest),
        ({"content-length": "-1"}, b"", UnsafeRequest),
        ({"content-length": "65"}, b"", ResponseTooLarge),
        ({}, b"x" * 65, ResponseTooLarge),
        ({"content-encoding": "gzip"}, gzip.compress(b"x" * 65), ResponseTooLarge),
        ({"content-encoding": "gzip"}, gzip.compress(b"ok")[:-1], UnsafeRequest),
        ({"content-encoding": "gzip"}, gzip.compress(b"a") + gzip.compress(b"b"), UnsafeRequest),
        ({"content-encoding": "deflate"}, b"invalid", UnsafeRequest),
    ],
)
async def test_invalid_or_oversized_body_always_closes_the_stream(
    headers: dict[str, str], data: bytes, expected: type[Exception]
) -> None:
    stream = _Chunks(data)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, headers=headers, stream=stream))
    async with SafeHttpClient(
        [HOST], transport=transport, limits=HttpLimits(max_response_bytes=64)
    ) as client:
        with pytest.raises(expected):
            await client.get(URL)
    assert stream.closed


async def test_preflight_can_check_robots_and_reject_before_sending_the_page() -> None:
    sent: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.path)
        return httpx.Response(200)

    async def preflight(request: httpx.Request) -> None:
        if not request.extensions["sooljang_robots"]:
            await client.get("https://source.example/robots.txt")
            raise PermissionError("예약 거절")

    async with SafeHttpClient(
        [HOST], before_request=preflight, transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(PermissionError):
            await client.get(URL)
    assert sent == ["/robots.txt"]


async def test_deadline_includes_waiting_for_response_and_releases_the_client_slot() -> None:
    released = False

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal released
        if request.url.path == "/search":
            try:
                await asyncio.Event().wait()
            finally:
                released = True
        return httpx.Response(200)

    limits = HttpLimits(deadline_seconds=0.05, max_concurrency=1)
    async with SafeHttpClient(
        [HOST], limits=limits, transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(httpx.TimeoutException, match="deadline"):
            await client.get(URL)
        assert released
        assert (await client.get(URL + "/next")).status_code == 200


@pytest.mark.parametrize(("clients", "max_in_flight"), [(1, 2), (6, 4)])
async def test_concurrent_sends_respect_per_client_and_shared_limits(
    clients: int, max_in_flight: int
) -> None:
    active = 0
    peak = 0

    async def respond(_request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        return httpx.Response(200)

    async with AsyncExitStack() as stack:
        pool = [
            await stack.enter_async_context(
                SafeHttpClient(
                    [HOST],
                    limits=HttpLimits(max_concurrency=2),
                    transport=httpx.MockTransport(respond),
                )
            )
            for _ in range(clients)
        ]
        responses = await asyncio.gather(*(pool[i % clients].get(URL) for i in range(12)))
    assert len(responses) == 12 and peak == max_in_flight and active == 0
