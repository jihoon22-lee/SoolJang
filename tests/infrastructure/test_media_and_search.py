"""미디어 파이프라인(EXIF 제거·WebP 리사이즈)과 경량 외부 검색 어댑터 단위 테스트."""

from __future__ import annotations

import io
from datetime import UTC, datetime

import httpx
import pytest
from PIL import Image

from sooljang.infrastructure.external.search import (
    SearchOutcome,
    build_search_requests,
    canonical_document_url,
    normalized_publication_date,
    parse_search_response,
    plain_excerpt,
    search_provider,
)
from sooljang.infrastructure.media import InvalidImageError, process_uploaded_image


def _make_jpeg_with_exif(width: int = 1600, height: int = 1200) -> bytes:
    img = Image.new("RGB", (width, height), color=(120, 60, 40))
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif, quality=90)
    return buf.getvalue()


def test_process_uploaded_image_strips_exif_and_builds_webp_variants() -> None:
    raw = _make_jpeg_with_exif(1600, 1200)
    assert b"SecretCameraMake" in raw

    result = process_uploaded_image(raw)
    assert result.original_content_type == "image/webp"
    assert result.original_extension == ".webp"
    assert result.width == 1600
    assert result.height == 1200
    assert b"SecretCameraMake" not in result.original_bytes
    assert b"SecretCameraMake" not in result.medium_bytes
    assert b"SecretCameraMake" not in result.thumb_bytes

    med_img = Image.open(io.BytesIO(result.medium_bytes))
    thumb_img = Image.open(io.BytesIO(result.thumb_bytes))
    assert max(med_img.size) == 1200
    assert max(thumb_img.size) == 400


def test_process_uploaded_image_rejects_corrupt_bytes() -> None:
    with pytest.raises(InvalidImageError):
        process_uploaded_image(b"not-an-image")


def test_search_url_canonicalization_and_excerpt_helpers() -> None:
    assert (
        canonical_document_url("https://example.com/item?id=1&utm_source=x&fbclid=y")
        == "https://example.com/item?id=1"
    )
    assert canonical_document_url("http://127.0.0.1/admin") is None
    assert canonical_document_url("https://example.com/?api_key=secret") is None
    assert plain_excerpt("<b>글렌예시</b> &amp; 15년") == "글렌예시 & 15년"
    assert normalized_publication_date("20261128") == "2026-11-28"
    assert normalized_publication_date("2026-11-28T00:00:00Z") == "2026-11-28T00:00:00+00:00"
    assert normalized_publication_date("invalid") is None


def test_build_and_parse_search_providers() -> None:
    naver_reqs = build_search_requests(
        "naver_hub", {"client_id": "cid", "client_secret": "csec"}, query="글렌예시 15"
    )
    assert len(naver_reqs) == 2
    docs = parse_search_response(
        "naver_hub",
        {
            "items": [
                {
                    "title": "<b>글렌예시 15년</b>",
                    "link": "https://shop.example.com/1?utm_medium=cpc",
                    "lprice": "135000",
                    "mallName": "보틀샵",
                },
                {
                    "title": "secret leak csec",
                    "link": "https://shop.example.com/2",
                    "description": "ignored",
                },
            ]
        },
        fetched_at=datetime.now(UTC),
        secrets=("cid", "csec"),
    )
    assert len(docs) == 1
    assert docs[0].url == "https://shop.example.com/1"
    assert "135000원" in docs[0].excerpt

    brave_reqs = build_search_requests("brave", {"api_key": "bkey"}, query="whisky")
    assert len(brave_reqs) == 1
    exa_reqs = build_search_requests("exa", {"api_key": "ekey"}, query="whisky")
    assert exa_reqs[0].method == "POST"


async def test_search_provider_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {
                            "title": "Spring Sample 10 Review",
                            "url": "https://whisky.example.com/sb10",
                            "description": "Classic Campbeltown single malt",
                        }
                    ]
                }
            },
        )

    result = await search_provider(
        "brave",
        {"api_key": "test-brave-key"},
        query="Spring Sample 10",
        transport=httpx.MockTransport(handler),
    )
    assert result.outcome == SearchOutcome.SUCCESS
    assert len(result.documents) == 1
    assert result.documents[0].domain == "whisky.example.com"
