"""제공자 오류와 앱 로그인 만료를 구분하고 잘못된 외부 결과를 저장 후보에서 제외한다."""

from decimal import Decimal
from unittest.mock import AsyncMock

import psycopg
import pytest
from fastapi.testclient import TestClient

from sooljang.application import ai_service
from sooljang.config import get_settings
from sooljang.infrastructure.ai.providers import AiProviderError, AiResponse
from sooljang.infrastructure.database.models import ProviderKind
from tests.api.test_ai import _jpeg_bytes
from tests.api.test_record_integrity import _purchase_with_bottles
from tests.conftest import _database_url


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    for name in (
        "OPENAI_API_KEY",
        "CLAUDE_API_KEY",
        "CLAUDE_EXTRA_API_KEY",
        "ANTHROPIC_API_KEY",
        "NAVER_CLIENT_ID",
        "NAVER_CLIENT_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"SOOLJANG_{name}", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-external-credential")
    get_settings.cache_clear()
    mock = AsyncMock()
    monkeypatch.setattr(ai_service, "generate_json", mock)
    monkeypatch.setattr(ai_service, "search_provider", AsyncMock(side_effect=AssertionError))
    monkeypatch.setattr(ai_service, "ping_ai_provider", AsyncMock(side_effect=AssertionError))
    return mock


def test_provider_auth_failure_does_not_expire_session_or_erase_drafts(
    api_client: TestClient, prefix: str, provider: AsyncMock
) -> None:
    _purchase_with_bottles(api_client, prefix, quantity=1)
    for code, expected in ((401, 502), (403, 502), (504, 504)):
        provider.side_effect = AiProviderError("제공자 응답 실패", status_code=code)
        responses = [
            api_client.post(
                f"{prefix}/ai/lookup-product", json={"query": "합성", "use_web_search": False}
            ),
            api_client.post(f"{prefix}/ai/suggest-flavors", json={"note": "사과향"}),
            api_client.post(f"{prefix}/ai/sommelier", json={"mood": "상쾌한"}),
            api_client.post(
                f"{prefix}/ai/extract-intake",
                files={"label_image": ("b.jpg", _jpeg_bytes(), "image/jpeg")},
            ),
        ]
        for response in responses:
            assert response.status_code == expected, response.text
            assert "ai-provider-error" in response.json()["type"]
            assert "synthetic-external-credential" not in response.text
        assert api_client.get(f"{prefix}/auth/me").status_code == 200
    assert provider.await_count == 12


def test_unavailable_model_lists_use_explicit_fallback_and_missing_search_key_fails_locally(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch, provider: AsyncMock
) -> None:
    models = AsyncMock(side_effect=[[], AiProviderError("잠시 후 재시도")])
    monkeypatch.setattr(ai_service, "list_provider_models", models)
    settings = f"{prefix}/ai/settings"
    for kind in ("gemini", "gemini", "openai"):
        res = api_client.get(f"{settings}/{kind}/models")
        assert res.status_code == 200 and not res.json()["fetched_live"]
        assert res.json()["models"] and res.json()["detail"]
    assert models.await_count == 2
    assert api_client.get(f"{settings}/brave/models").status_code == 422
    assert api_client.post(f"{settings}/openai/test").json()["ok"] is False
    assert api_client.post(f"{settings}/naver_hub/test").json()["ok"] is False
    solo = api_client.put(f"{settings}/naver_hub", json={"api_key": "synthetic-id"})
    assert not solo.json()["configured"]
    assert "Client Secret" in api_client.post(f"{settings}/naver_hub/test").json()["detail"]
    assert api_client.delete(f"{settings}/openai").status_code == 404
    provider.assert_not_awaited()


def test_disabled_and_unreadable_provider_cannot_send_notes_using_environment_key(
    api_client: TestClient, prefix: str, provider: AsyncMock
) -> None:
    settings = f"{prefix}/ai/settings"
    path = f"{settings}/gemini"
    res = api_client.put(
        path,
        json={"api_key": "synthetic-stored-credential", "is_default": True, "is_enabled": False},
    )
    assert res.status_code == 200
    assert api_client.get(settings).json()["active_ai_provider"] is None
    for preferred in ("gemini", "brave", None):
        response = api_client.post(
            f"{prefix}/ai/suggest-flavors", json={"note": "단맛", "provider": preferred}
        )
        assert response.status_code == 422
    with psycopg.connect(_database_url().replace("+psycopg", ""), autocommit=True) as conn:
        conn.execute("UPDATE ai_provider_setting SET encrypted_api_key = %s", (b"unreadable",))
        status = api_client.put(path, json={"is_enabled": True, "model": "local-model"}).json()
        assert status["decryption_error"] and not status["configured"]
        assert api_client.get(settings).json()["active_ai_provider"] is None
        response = api_client.post(f"{prefix}/ai/suggest-flavors", json={"note": "산미가 있음"})
        assert response.status_code == 422 and "복호화" in response.text
        assert conn.execute("SELECT encrypted_api_key FROM ai_provider_setting").fetchone() == (
            b"unreadable",
        )
        assert api_client.put(path, json={"clear_stored_key": True}).json()["source"] == "env"
    provider.assert_not_awaited()


def test_untrusted_ocr_does_not_round_fractional_bottles_or_assume_prices_are_krw(
    api_client: TestClient, prefix: str, provider: AsyncMock
) -> None:
    data = {
        "name": 20,
        "age_years": "NaN",
        "vintage": 2010.3,
        "confidence": 1.01,
        "unit_paid_price": "1,20",
        "unit_list_price": 4000,
        "quantity": 2.5,
        "volume_ml": "750.1",
        "purchased_on": "2025-02-29",
        "abv": True,
    }
    provider.return_value = AiResponse("", data, ProviderKind.GEMINI, "local")
    files = {"label_image": ("b.jpg", _jpeg_bytes(), "image/jpeg")}
    res = api_client.post(f"{prefix}/ai/extract-intake", files=files)
    assert res.status_code == 200
    assert res.json()["currency"] == "XXX" and res.json()["quantity"] == 1
    for field in data.keys() - {"quantity"}:
        assert res.json()[field] is None, field
    for key, value in {"currency": "jpy", "unit_paid_price": "2,345.50", "quantity": "2.0"}.items():
        data[key] = value
    res = api_client.post(f"{prefix}/ai/extract-intake", files=files)
    assert res.json()["currency"] == "JPY" and res.json()["quantity"] == 2
    assert Decimal(res.json()["unit_paid_price"]) == Decimal("2345.50")
    assert res.json()["unit_list_price"] is None
    assert ai_service._opt_decimal("1e18") is None
    assert ai_service._opt_decimal("Infinity") is None
    assert ai_service._opt_decimal("error") is None
