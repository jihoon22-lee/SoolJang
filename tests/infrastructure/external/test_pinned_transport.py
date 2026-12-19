"""연결은 메모리 스트림으로 대체하고 요청/응답은 실제 HTTP 라이브러리를 통과시킨다."""

from __future__ import annotations

import asyncio
import ssl
from collections.abc import Iterable
from typing import Any

import httpcore
import httpx
import pytest

from sooljang.infrastructure.external.safe_http import HttpLimits, SafeHttpClient

URL = "https://source.example/lookup?q=fixture"
ADDRESS = "93.184.216.34"
MARKER = "synthetic-transport-error"


class _Channel(httpcore.AsyncNetworkStream):
    def __init__(self) -> None:
        self.sent = bytearray()
        self.tls: tuple[str | None, bool, float | None] | None = None
        self.headers_sent = False
        self.closed = False
        self.read_error: Exception | None = None
        self.reading = asyncio.Event()
        self.ready = asyncio.Event()
        self.ready.set()

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.sent.extend(buffer)

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        if not self.headers_sent:
            self.headers_sent = True
            return b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n"
        self.reading.set()
        await self.ready.wait()
        if self.read_error:
            raise self.read_error
        return b"ok"

    async def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.AsyncNetworkStream:
        self.tls = server_hostname, ssl_context.check_hostname, timeout
        return self

    def get_extra_info(self, info: str) -> Any:
        return None

    async def aclose(self) -> None:
        self.closed = True


class _Backend(httpcore.AsyncNetworkBackend):
    def __init__(self) -> None:
        self.channel = _Channel()
        self.connections: list[tuple[str, int, float | None]] = []
        self.connect_error: BaseException | None = None
        self.pools_closed = 0

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        self.connections.append((host, port, timeout))
        if self.connect_error:
            raise self.connect_error
        return self.channel


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> _Backend:
    memory = _Backend()

    class ObservedPool(httpcore.AsyncConnectionPool):
        async def aclose(self) -> None:
            await super().aclose()
            memory.pools_closed += 1

    monkeypatch.setattr(httpcore, "AnyIOBackend", lambda: memory)
    monkeypatch.setattr(httpcore, "AsyncConnectionPool", ObservedPool)
    return memory


def _client() -> SafeHttpClient:
    async def resolve(host: str, port: int) -> list[str]:
        assert (host, port) == ("source.example", 443)
        return [ADDRESS]

    return SafeHttpClient(
        ["source.example"], resolver=resolve, limits=HttpLimits(io_timeout_seconds=1.25)
    )


async def test_connection_uses_resolved_address_but_preserves_tls_name_and_http_origin(
    backend: _Backend,
) -> None:
    async with _client() as client:
        response = await client.get(URL)
    assert response.content == b"ok"
    assert backend.connections == [(ADDRESS, 443, 1.25)]
    assert backend.channel.tls == ("source.example", True, 1.25)
    assert backend.channel.sent.startswith(b"GET /lookup?q=fixture HTTP/1.1\r\n")
    assert b"host: source.example\r\n" in bytes(backend.channel.sent).lower()
    assert backend.channel.closed and backend.pools_closed == 1


@pytest.mark.parametrize(
    ("cause", "expected"),
    [
        (httpcore.ConnectTimeout, httpx.ConnectTimeout),
        (httpcore.ConnectError, httpx.ConnectError),
        (httpcore.RemoteProtocolError, httpx.ConnectError),
        (asyncio.CancelledError, asyncio.CancelledError),
    ],
)
async def test_connection_failures_release_pool_and_preserve_cancellation(
    backend: _Backend, cause: type[BaseException], expected: type[BaseException]
) -> None:
    backend.connect_error = cause(MARKER)
    async with _client() as client:
        with pytest.raises(expected) as failure:
            await client.get(URL)
    if expected is not asyncio.CancelledError:
        assert MARKER not in str(failure.value)
    assert len(backend.connections) == 1 and backend.pools_closed == 1


@pytest.mark.parametrize(
    ("cause", "expected"),
    [
        (httpcore.ReadTimeout, httpx.ReadTimeout),
        (httpcore.ReadError, httpx.ReadError),
        (httpcore.RemoteProtocolError, httpx.ReadError),
    ],
)
async def test_read_failure_closes_response_and_pool_without_exposing_raw_error(
    backend: _Backend, cause: type[Exception], expected: type[Exception]
) -> None:
    backend.channel.read_error = cause(MARKER)
    async with _client() as client:
        with pytest.raises(expected) as failure:
            await client.get(URL)
    assert MARKER not in str(failure.value)
    assert backend.channel.closed and backend.pools_closed == 1


async def test_cancelling_an_inflight_body_read_closes_response_and_pool(backend: _Backend) -> None:
    backend.channel.ready.clear()
    async with _client() as client:
        task = asyncio.create_task(client.get(URL))
        try:
            await asyncio.wait_for(backend.channel.reading.wait(), timeout=5)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    assert backend.channel.closed and backend.pools_closed == 1
