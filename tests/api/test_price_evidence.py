from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sooljang.application import ai_service
from sooljang.config import get_settings
from sooljang.domain.price_evidence import document_prices, non_price_summary
from sooljang.infrastructure.ai.providers import AiResponse
from sooljang.infrastructure.database.models import ProviderKind
from sooljang.infrastructure.external.search import SearchDocument, SearchOutcome, SearchResult


@pytest.mark.parametrize(
    "case",
    [
        "쿠폰 750ml 90,000원",
        "700ml 90,000원",
        "750ml 700ml 90,000원",
        "750ml 2병 9만원",
        "한정판 750ml 9만원",
        "750ml $90",
        "750ml 90,000원 8만원",
        "750ml 2017 빈티지 9만원",
        "750ml batch 3 9만원",
        "750ml 0원",
        "가격 미확인",
        "750ml 면세 9만원",
        "750ml Reserve 9만원",
        "750ml 캐스크 스트렝스 9만원",
    ],
)
def test_different_conditions_do_not_supply_price(case: str) -> None:
    assert not document_prices("합성 와인 2019", "합성 와인 2019", case, 750)


def test_price_ranges_units_and_model_text_stay_separate() -> None:
    assert document_prices("합성 와인", "합성 와인 750ml", "200000원", 750) == (200000,)
    assert not document_prices("합성 2019", "합성 2019원", "750ml", 750)
    assert document_prices("합성 와인", "합성 와인 0.75L", "7.5~9만원", 750) == (75000, 90000)
    assert document_prices("합성 와인", "합성 와인 750ml", "KRW 125000", 750) == (125000,)
    assert document_prices("합성 46%", "합성 46% 700ml", "₩125000", 700) == (125000,)
    assert not document_prices("합성 46%", "합성 46% 700ml", "40% 125000원", 700)
    assert not document_prices("합성", "다른 와인", "700ml 125000원", 700)
    assert not document_prices("합성 0.7L", "합성 700ml", "38,000원", 1000)
    assert non_price_summary("단맛과 산미. 6만원입니다. 구매 추천!") == "단맛과 산미."
    assert non_price_summary(None) is None


@pytest.mark.requires_db
@pytest.mark.parametrize(
    "mode",
    [
        "disabled",
        "unconfigured",
        "error",
        "empty",
        "partial",
        "ok",
        "wrong_edition",
        "bad_link",
        "failed_response",
    ],
)
def test_model_cannot_create_an_unsupported_market_price(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("CLAUDE_EXTRA_API_KEY", "synthetic-claude-extra")
    get_settings.cache_clear()

    async def credentials(*_: Any) -> list[tuple[ProviderKind, dict[str, str]]]:
        if mode == "unconfigured":
            return []
        return [(ProviderKind.EXA, {}), (ProviderKind.BRAVE, {})]

    async def search(kind: str, *_: Any, **kwargs: Any) -> SearchResult:
        assert mode != "disabled"
        assert "750ml" in kwargs["query"]
        if mode == "error" or (mode == "partial" and kind == "brave"):
            raise RuntimeError("offline")
        if mode == "empty":
            return SearchResult(SearchOutcome.EMPTY)
        doc = SearchDocument(
            "d",
            "not-a-url" if mode == "bad_link" else f"https://example.com/a?utm_source={kind}",
            "example.com",
            "합성 와인 2019",
            "750ml 95,000원" + (" 2016" if mode == "wrong_edition" else ""),
            datetime(2026, 12, 1, tzinfo=UTC),
        )
        return SearchResult(
            SearchOutcome.RATE_LIMITED if mode == "failed_response" else SearchOutcome.SUCCESS,
            [doc],
        )

    async def generate(**_: Any) -> AiResponse:
        return AiResponse(
            "",
            {
                "summary": "향이 강합니다. 18만원에 구매하세요.",
                "market_price_min_krw": 180000,
                "market_price_max_krw": 190000,
                "market_price_note": "무조건 구매",
                "volume_ml": 1000,
            },
            ProviderKind.CLAUDE_EXTRA,
            "mock",
        )

    monkeypatch.setattr(ai_service, "_resolve_search_credentials", credentials)
    monkeypatch.setattr(ai_service, "search_provider", search)
    monkeypatch.setattr(ai_service, "generate_json", generate)
    r = api_client.post(
        f"{prefix}/ai/lookup-product",
        json={"query": "합성 와인 2019", "volume_ml": 750, "use_web_search": mode != "disabled"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"] == "향이 강합니다."
    assert "무조건" not in body["market_price_note"]
    expected = {"wrong_edition": "ok", "bad_link": "empty", "failed_response": "error"}.get(
        mode, mode
    )
    assert body["search_status"] == expected
    assert len(body["sources"]) <= 1
    if mode in ("ok", "partial"):
        assert body["price_evidence"] == "matched"
        assert body["volume_ml"] == 750
        assert body["sources"][0]["matched_price"]
        assert (
            Decimal(body["market_price_min_krw"]) == Decimal(body["market_price_max_krw"]) == 95000
        )
        assert body["searched_at"].startswith("2026-12-01")
    else:
        assert body["price_evidence"] == "unavailable"
        assert body["market_price_min_krw"] is None
        assert body["market_price_max_krw"] is None
