"""AI 제공자 설정·보안·4종 AI 어시스턴트 API 통합 테스트 (v2.0)."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from sooljang.application import ai_service
from sooljang.config import get_settings
from sooljang.infrastructure.ai.providers import AiResponse
from sooljang.infrastructure.database.models.ai_settings import ProviderKind
from sooljang.infrastructure.external.search import SearchDocument, SearchOutcome, SearchResult


def _jpeg_bytes(color: tuple[int, int, int] = (110, 60, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def test_ai_settings_env_fallback_db_override_and_no_secret_leak(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-env-gemini-9876")
    monkeypatch.setenv("CLAUDE_EXTRA_API_KEY", "synthetic-env-cextra-4321")
    get_settings.cache_clear()

    overview = api_client.get(f"{prefix}/ai/settings")
    assert overview.status_code == 200, overview.text
    assert "no-store" in overview.headers["cache-control"]
    assert "synthetic-env-gemini" not in overview.text
    assert "synthetic-env-cextra" not in overview.text

    body = overview.json()
    assert body["active_ai_provider"] == "gemini"
    by_name = {p["provider"]: p for p in body["providers"]}
    assert by_name["gemini"]["source"] == "env"
    assert by_name["gemini"]["api_key_hint"] == "9876"
    assert by_name["claude_extra"]["source"] == "env"

    # 사용자가 DB 에 OpenAI 키를 저장하고 기본 제공자로 지정
    saved = api_client.put(
        f"{prefix}/ai/settings/openai",
        json={
            "api_key": "synthetic-db-openai-1122",
            "model": "gpt-4o",
            "is_default": True,
        },
    )
    assert saved.status_code == 200, saved.text
    assert "synthetic-db-openai" not in saved.text
    assert saved.json()["source"] == "db"
    assert saved.json()["api_key_hint"] == "1122"
    assert saved.json()["is_default"] is True

    after = api_client.get(f"{prefix}/ai/settings").json()
    assert after["active_ai_provider"] == "openai"
    assert after["active_ai_model"] == "gpt-4o"

    # Naver 검색 키 저장 및 테스트
    naver = api_client.put(
        f"{prefix}/ai/settings/naver_hub",
        json={"api_key": "synthetic-naver-id", "extra_secret": "synthetic-naver-sec"},
    )
    assert naver.status_code == 200
    assert naver.json()["configured"] is True

    # 삭제 후 다시 env(gemini)로 복귀
    assert api_client.delete(f"{prefix}/ai/settings/openai").status_code == 204
    reverted = api_client.get(f"{prefix}/ai/settings").json()
    assert reverted["active_ai_provider"] == "gemini"


def test_ai_provider_connection_test_ai_and_search(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_API_KEY", "synthetic-claude-5555")
    get_settings.cache_clear()

    async def fake_ping(*, provider: ProviderKind, api_key: str, model: str | None = None) -> str:
        assert provider is ProviderKind.CLAUDE
        assert api_key == "synthetic-claude-5555"
        return model or "claude-sonnet-5-5"

    monkeypatch.setattr(ai_service, "ping_ai_provider", fake_ping)
    res = api_client.post(f"{prefix}/ai/settings/claude/test")
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True

    # 미저장 모델 오버라이드 테스트 및 실시간 모델 목록 조회
    res_override = api_client.post(
        f"{prefix}/ai/settings/claude/test", json={"model": "claude-opus-5-5"}
    )
    assert res_override.status_code == 200, res_override.text
    assert res_override.json()["model"] == "claude-opus-5-5"

    async def fake_list_models(*, provider: ProviderKind, api_key: str) -> list[str]:
        assert provider is ProviderKind.CLAUDE
        assert api_key == "synthetic-claude-5555"
        return ["claude-sonnet-5-5", "claude-opus-5-5"]

    monkeypatch.setattr(ai_service, "list_provider_models", fake_list_models)
    models_res = api_client.get(f"{prefix}/ai/settings/claude/models")
    assert models_res.status_code == 200, models_res.text
    assert models_res.json()["fetched_live"] is True
    assert models_res.json()["models"] == ["claude-sonnet-5-5", "claude-opus-5-5"]

    # 검색 제공자 env 키 폴백 및 테스트
    monkeypatch.setenv("EXA_API_KEY", "synthetic-exa-env-7788")
    get_settings.cache_clear()
    overview = api_client.get(f"{prefix}/ai/settings").json()
    exa_status = next(p for p in overview["providers"] if p["provider"] == "exa")
    assert exa_status["source"] == "env"
    assert exa_status["configured"] is True
    assert exa_status["api_key_hint"] == "7788"

    # 검색 제공자 DB 저장 테스트
    api_client.put(f"{prefix}/ai/settings/brave", json={"api_key": "synthetic-brave-key"})

    async def fake_search(*args: Any, **kwargs: Any) -> SearchResult:
        return SearchResult(
            outcome=SearchOutcome.SUCCESS,
            documents=[
                SearchDocument(
                    id="d1",
                    url="https://example.com/1",
                    domain="example.com",
                    title="Whisky",
                    excerpt="Notes",
                    fetched_at=datetime.now(UTC),
                    provider="brave",
                )
            ],
        )

    monkeypatch.setattr(ai_service, "search_provider", fake_search)
    search_test = api_client.post(f"{prefix}/ai/settings/brave/test")
    assert search_test.status_code == 200 and search_test.json()["ok"] is True


def test_ai_extract_intake_with_label_receipt_and_duplicate_match(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-openai-ocr")
    get_settings.cache_clear()

    # 기존 동일 이름 제품 등록 (중복 후보 탐지 확인용)
    existing = api_client.post(
        f"{prefix}/products",
        json={"name": "글렌알라키 15년", "abv": "46.0", "skus": [{"volume_ml": 700}]},
    ).json()

    async def fake_generate_json(**kwargs: Any) -> AiResponse:
        assert len(kwargs["images"]) == 2
        return AiResponse(
            text="{}",
            data={
                "name": "글렌알라키 15년",
                "name_en": "GlenAllachie 15",
                "producer_name": "GlenAllachie",
                "category_hint": "위스키/싱글몰트",
                "country": "스코틀랜드",
                "abv": 46.0,
                "age_years": 15,
                "volume_ml": 700,
                "vendor_name": "와인앤모어",
                "purchased_on": "2026-11-28",
                "unit_list_price": 150000,
                "unit_paid_price": 135000,
                "currency": "KRW",
                "quantity": 1,
                "confidence": 0.94,
            },
            provider=ProviderKind.OPENAI,
            model="gpt-4o-mini",
        )

    monkeypatch.setattr(ai_service, "generate_json", fake_generate_json)
    res = api_client.post(
        f"{prefix}/ai/extract-intake",
        files=[
            ("label_image", ("label.jpg", _jpeg_bytes(), "image/jpeg")),
            ("receipt_image", ("receipt.jpg", _jpeg_bytes((200, 200, 200)), "image/jpeg")),
        ],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "글렌알라키 15년"
    assert body["unit_paid_price"] == "135000"
    assert body["vendor_name"] == "와인앤모어"
    assert [c["product_id"] for c in body["duplicate_candidates"]] == [existing["id"]]


def test_ai_sommelier_excludes_private_prices_and_validates_cellar_ids(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-somm")
    get_settings.cache_clear()

    prod = api_client.post(
        f"{prefix}/products",
        json={
            "name": "아드벡 우거달",
            "abv": "54.2",
            "personal_rating": 9,
            "skus": [{"volume_ml": 700}],
        },
    ).json()
    vendor = api_client.post(f"{prefix}/vendors", json={"name": "비밀구매처"}).json()
    purchase = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": prod["skus"][0]["id"],
            "vendor_id": vendor["id"],
            "quantity": 1,
            "unit_paid_price": "123456",
        },
    ).json()
    bottle = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]
    api_client.post(f"{prefix}/bottles/{bottle['id']}:open", json={"remaining_ml": 500})

    async def fake_generate_json(**kwargs: Any) -> AiResponse:
        # 개인 구매가·구매처는 절대 LLM 프롬프트에 포함되지 않아야 한다.
        assert "123456" not in kwargs["user_prompt"]
        assert "비밀구매처" not in kwargs["user_prompt"]
        return AiResponse(
            text="{}",
            data={
                "greeting": "비 오는 밤, 묵직한 피트 한 잔 어떨까요?",
                "picks": [
                    {
                        "product_id": prod["id"],
                        "reason": "셰리와 피트의 조화가 비 오는 날과 잘 어울립니다.",
                        "serving_tip": "니트 또는 물 두 방울",
                        "pairing_note": "다크 초콜릿",
                    },
                    {
                        # 존재하지 않는 환각 ID 는 자동으로 걸러져야 한다.
                        "product_id": "00000000-0000-0000-0000-000000000000",
                        "reason": "환각 항목",
                    },
                ],
            },
            provider=ProviderKind.GEMINI,
            model="gemini-2.5-flash",
        )

    monkeypatch.setattr(ai_service, "generate_json", fake_generate_json)
    res = api_client.post(
        f"{prefix}/ai/sommelier",
        json={"mood": "비 오는 날 묵직한 한 잔", "pairing": "초콜릿", "open_only": True},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["picks"]) == 1
    assert body["picks"][0]["product_id"] == prod["id"]
    assert body["picks"][0]["bottle_id"] == bottle["id"]
    assert body["picks"][0]["remaining_ml"] == 500


def test_ai_lookup_product_and_suggest_flavors(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_EXTRA_API_KEY", "synthetic-claude-extra")
    get_settings.cache_clear()
    api_client.put(f"{prefix}/ai/settings/exa", json={"api_key": "synthetic-exa-key"})

    async def fake_search(*args: Any, **kwargs: Any) -> SearchResult:
        return SearchResult(
            outcome=SearchOutcome.SUCCESS,
            documents=[
                SearchDocument(
                    id="s1",
                    url="https://shop.example.com/sb10",
                    domain="shop.example.com",
                    title="스프링뱅크 10년",
                    excerpt="캠벨타운 싱글몰트 46% 700ml 국내 시세 15~18만원",
                    fetched_at=datetime.now(UTC),
                    provider="exa",
                )
            ],
        )

    async def fake_generate_json(**kwargs: Any) -> AiResponse:
        if "tasting_note" in kwargs["user_prompt"]:
            return AiResponse(
                text="{}",
                data={
                    "flavor_tags": ["바닐라", "피트", "소금기"],
                    "sensory_profile": {
                        "body": 4,
                        "sweetness": 3,
                        "acidity": 2,
                        "intensity": 5,
                        "finish": 4,
                    },
                    "summary": "은은한 피트와 짠맛이 균형 잡힌 피니시",
                },
                provider=ProviderKind.CLAUDE_EXTRA,
                model="claude-sonnet-4-6",
            )
        return AiResponse(
            text="{}",
            data={
                "summary": "캠벨타운 대표 싱글몰트 위스키입니다.",
                "name_ko": "스프링뱅크 10년",
                "name_en": "Springbank 10",
                "country": "스코틀랜드",
                "region": "캠벨타운",
                "abv": 46.0,
                "volume_ml": 700,
                "market_price_min_krw": 150000,
                "market_price_max_krw": 180000,
                "flavor_tags": ["피트", "바다소금", "바닐라"],
            },
            provider=ProviderKind.CLAUDE_EXTRA,
            model="claude-sonnet-4-6",
        )

    monkeypatch.setattr(ai_service, "search_provider", fake_search)
    monkeypatch.setattr(ai_service, "generate_json", fake_generate_json)

    lookup = api_client.post(f"{prefix}/ai/lookup-product", json={"query": "스프링뱅크 10년"})
    assert lookup.status_code == 200, lookup.text
    lbody = lookup.json()
    assert lbody["used_web_search"] is True
    assert lbody["market_price_min_krw"] == "150000"
    assert len(lbody["sources"]) == 1

    flavors = api_client.post(
        f"{prefix}/ai/suggest-flavors",
        json={
            "note": "첫 향에서 바닐라와 은은한 바다 소금기, 약한 피트가 길게 이어진다",
            "category_path": ["양주", "위스키", "싱글몰트"],
        },
    )
    assert flavors.status_code == 200, flavors.text
    fbody = flavors.json()
    assert "피트" in fbody["flavor_tags"]
    assert fbody["sensory_profile"]["intensity"] == 5
