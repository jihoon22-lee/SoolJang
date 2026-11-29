"""멀티 프로바이더 AI 어댑터 단위 테스트 (OpenAI · Gemini · Claude · Claude Extra)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from sooljang.infrastructure.ai import providers as ai_providers
from sooljang.infrastructure.ai.providers import (
    AiProviderError,
    ImageInput,
    extract_json_object,
    generate_json,
    ping_ai_provider,
)
from sooljang.infrastructure.database.models.ai_settings import ProviderKind


def test_extract_json_object_handles_fenced_and_embedded_json() -> None:
    assert extract_json_object('{"ok": true}') == {"ok": True}
    assert extract_json_object('```json\n{"name": "글렌알라키"}\n```') == {"name": "글렌알라키"}
    assert extract_json_object('참고: {"abv": 46.0} 끝') == {"abv": 46.0}

    for invalid in ("", "   ", "not json", "[1, 2, 3]"):
        with pytest.raises(AiProviderError):
            extract_json_object(invalid)


async def test_generate_json_openai_with_vision(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeCompletions:
        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"name": "아드벡 10"}'))]
            )

    class FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            self.chat = SimpleNamespace(completions=FakeCompletions())

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncOpenAI", FakeOpenAI)
    resp = await generate_json(
        provider=ProviderKind.OPENAI,
        api_key="synthetic-openai-token",  # scan-secrets-allow
        model="gpt-4o-mini",
        system_prompt="sys",
        user_prompt="user",
        images=[ImageInput(data=b"img-bytes", media_type="image/webp")],
    )
    assert resp.data == {"name": "아드벡 10"}
    assert resp.provider is ProviderKind.OPENAI
    user_parts = captured["messages"][1]["content"]
    assert user_parts[1]["type"] == "image_url"


async def test_generate_json_gemini_with_vision(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    class FakeModels:
        async def generate_content(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(text='```json\n{"ok": true}\n```')

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            self.aio = SimpleNamespace(models=FakeModels())

    monkeypatch.setattr(ai_providers.genai, "Client", FakeClient)
    resp = await generate_json(
        provider=ProviderKind.GEMINI,
        api_key="synthetic-gemini-token",  # scan-secrets-allow
        model="gemini-2.5-flash",
        system_prompt="sys",
        user_prompt="hello",
        images=[ImageInput(data=b"webp-data", media_type="image/webp")],
    )
    assert resp.data == {"ok": True}
    assert captured["model"] == "gemini-2.5-flash"
    assert len(captured["contents"]) == 2


@pytest.mark.parametrize("provider", [ProviderKind.CLAUDE, ProviderKind.CLAUDE_EXTRA])
async def test_generate_json_claude_and_claude_extra(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind
) -> None:
    class FakeMessages:
        async def create(self, **kwargs: Any) -> Any:
            return SimpleNamespace(content=[SimpleNamespace(text='{"ok": true, "v": 2}')])

    class FakeAnthropic:
        def __init__(self, **kwargs: Any) -> None:
            self.messages = FakeMessages()

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncAnthropic", FakeAnthropic)
    model = await ping_ai_provider(
        provider=provider,
        api_key="synthetic-claude-token",  # scan-secrets-allow
    )
    assert "claude" in model


async def test_generate_json_rejects_empty_key_and_search_provider() -> None:
    with pytest.raises(AiProviderError, match="API 키"):
        await generate_json(
            provider=ProviderKind.OPENAI,
            api_key="   ",
            system_prompt="s",
            user_prompt="u",
        )
    with pytest.raises(AiProviderError, match="지원하지 않는"):
        await generate_json(
            provider=ProviderKind.BRAVE,
            api_key="synthetic-key",  # scan-secrets-allow
            system_prompt="s",
            user_prompt="u",
        )
