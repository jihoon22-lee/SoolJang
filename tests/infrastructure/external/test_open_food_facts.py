"""바코드 보조 조회의 성공·미일치·오류·취소 경로를 외부 송신 없이 확인한다."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
import pytest

from sooljang.infrastructure.external import open_food_facts

BARCODE = "0000000000000"
HOST = "world.openfoodfacts.org"


async def test_public_lookup_requests_only_used_fields_and_preserves_source_url() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.host == HOST
        assert request.url.path == f"/api/v2/product/{BARCODE}.json"
        assert dict(request.url.params) == {"fields": "product_name,brands,quantity,image_url"}
        assert "authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "status": 1,
                "product": {
                    "product_name": "합성 제품",
                    "brands": "브랜드",
                    "quantity": "750 ml",
                    "image_url": "https://catalog.example/label.jpg?utm_source=fixture&size=1",
                },
            },
        )

    product = await open_food_facts.lookup(BARCODE, transport=httpx.MockTransport(answer))
    assert product is not None
    assert product.source_url == f"https://{HOST}/product/{BARCODE}"
    assert (product.name, product.brand, product.quantity_text) == ("합성 제품", "브랜드", "750 ml")
    assert product.image_url == "https://catalog.example/label.jpg?size=1"


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"status": 0},
        {"status": 1},
        {"status": 1, "product": []},
        {"status": 1, "product": {"product_name": 42}},
        {"status": 1, "product": {"product_name": "   "}},
    ],
)
async def test_unknown_or_unnamed_product_falls_back_to_local_entry(payload: Any) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    assert await open_food_facts.lookup(BARCODE, transport=transport) is None


async def test_unusable_optional_fields_do_not_discard_a_valid_product() -> None:
    payload = {
        "status": 1,
        "product": {
            "product_name": "합성 제품",
            "brands": ["브랜드"],
            "quantity": 700,
            "image_url": "https://catalog.example/label?signature=fixture",
        },
    }
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    product = await open_food_facts.lookup(BARCODE, transport=transport)
    assert product is not None and product.name == "합성 제품"
    assert product.brand is None and product.quantity_text is None and product.image_url is None


@pytest.mark.parametrize(
    ("scenario", "error_name"),
    [("timeout", "ReadTimeout"), ("server", "HTTPStatusError"), ("json", "JSONDecodeError")],
)
async def test_lookup_logs_only_failure_category_without_barcode_url_or_remote_text(
    scenario: str, error_name: str, caplog: pytest.LogCaptureFixture
) -> None:
    marker = "synthetic-remote-diagnostic"

    def respond(_request: httpx.Request) -> httpx.Response:
        if scenario == "timeout":
            raise httpx.ReadTimeout(marker)
        return httpx.Response(503 if scenario == "server" else 200, text=marker)

    with caplog.at_level(logging.INFO):
        result = await open_food_facts.lookup(BARCODE, transport=httpx.MockTransport(respond))
    assert result is None
    assert all(value not in caplog.text for value in (BARCODE, HOST, marker))
    warnings = [record for record in caplog.records if record.name == open_food_facts.__name__]
    assert len(warnings) == 1 and warnings[0].levelno == logging.WARNING
    assert error_name in warnings[0].getMessage()


@pytest.mark.parametrize(
    "scenario", ["timeout", "rate", "json", "oversize", "redirect", "success", "cancel"]
)
async def test_lookup_uses_bounded_single_source_and_closes_transport_on_every_outcome(
    scenario: str,
) -> None:
    calls: list[httpx.URL] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == HOST and request.extensions["timeout"]["read"] == 5
        calls.append(request.url)
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic timeout")
        if scenario == "cancel":
            raise asyncio.CancelledError
        if scenario == "rate":
            return httpx.Response(429, headers={"retry-after": "0"})
        if scenario == "json":
            return httpx.Response(200, content=b"invalid")
        if scenario == "oversize":
            return httpx.Response(
                200, content=b" " * 512001 + b'{"status":1,"product":{"product_name":"x"}}'
            )
        if scenario == "redirect":
            return httpx.Response(302, headers={"location": "https://other.example/product"})
        if len(calls) == 1:
            return httpx.Response(301, headers={"location": "/product/new-location"})
        return httpx.Response(200, json={"status": 1, "product": {"product_name": "합성 제품"}})

    class Transport(httpx.MockTransport):
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    transport = Transport(respond)
    if scenario == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await open_food_facts.lookup(BARCODE, transport=transport)
    else:
        result = await open_food_facts.lookup(BARCODE, transport=transport)
        if scenario == "success":
            assert result and result.name == "합성 제품"
        else:
            assert result is None
    assert transport.closed and len(calls) == (2 if scenario == "success" else 1)
