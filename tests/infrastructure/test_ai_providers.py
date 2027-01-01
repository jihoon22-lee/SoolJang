"""멀티 프로바이더 AI 어댑터 단위 테스트 (OpenAI · Gemini · Claude · Claude Extra)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest

from sooljang.infrastructure.ai import providers as ai_providers
from sooljang.infrastructure.ai.providers import (
    THINKING_TOKENS,
    AiProviderError,
    ImageInput,
    extract_json_object,
    generate_json,
    list_provider_models,
    ping_ai_provider,
)
from sooljang.infrastructure.database.models.ai_settings import ProviderKind


def test_extract_json_object_handles_fenced_and_embedded_json() -> None:
    assert extract_json_object('{"ok": true}') == {"ok": True}
    assert extract_json_object('```json\n{"name": "글렌예시"}\n```') == {"name": "글렌예시"}
    assert extract_json_object('참고: {"abv": 46.0} 끝') == {"abv": 46.0}

    for invalid in ("", "   ", "not json", "[1, 2, 3]"):
        with pytest.raises(AiProviderError):
            extract_json_object(invalid)


async def test_generate_json_openai_responses_api_with_vision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeResponses:
        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(output_text='{"name": "아일라예시 10"}')

    class FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            self.responses = FakeResponses()

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncOpenAI", FakeOpenAI)
    resp = await generate_json(
        provider=ProviderKind.OPENAI,
        api_key="synthetic-openai-token",  # scan-secrets-allow
        model="gpt-6.2-sol",
        system_prompt="sys",
        user_prompt="user",
        images=[ImageInput(data=b"img-bytes", media_type="image/webp")],
    )
    assert resp.data == {"name": "아일라예시 10"}
    assert resp.provider is ProviderKind.OPENAI
    assert "temperature" not in captured
    assert captured["store"] is False
    assert captured["model"] == "gpt-6.2-sol"
    user_parts = captured["input"][0]["content"]
    assert user_parts[1]["type"] == "input_image"


@pytest.mark.parametrize("prompt", ['{"query": "합성 술"}', "Reply in JSON.", "json 으로 답하세요"])
async def test_openai_user_message_always_mentions_json(
    monkeypatch: pytest.MonkeyPatch, prompt: str
) -> None:
    """JSON 출력 형식은 사용자 메시지에 이 낱말이 없으면 HTTP 400 으로 거절된다."""
    sent: list[str] = []

    class FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            self.responses = self

        async def create(self, **kwargs: Any) -> Any:
            sent.append(kwargs["input"][0]["content"][0]["text"])
            return SimpleNamespace(output_text="{}")

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncOpenAI", FakeOpenAI)
    await generate_json(
        provider=ProviderKind.OPENAI,
        api_key="synthetic-openai-token",  # scan-secrets-allow
        model="gpt-6.2-sol",
        system_prompt="Return JSON only.",
        user_prompt=prompt,
    )
    assert sent[0].startswith(prompt)
    assert sent[0].lower().count("json") == 1


async def test_generate_json_gemini_interactions_api_with_vision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeInteractions:
        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(output_text='```json\n{"ok": true}\n```')

    class FakeClient:
        def __init__(self, **kwargs: Any) -> None:
            self.aio = SimpleNamespace(interactions=FakeInteractions())

    monkeypatch.setattr(ai_providers.genai, "Client", FakeClient)
    resp = await generate_json(
        provider=ProviderKind.GEMINI,
        api_key="synthetic-gemini-token",  # scan-secrets-allow
        model="gemini-4-hydrogen",
        system_prompt="sys",
        user_prompt="hello",
        images=[ImageInput(data=b"webp-data", media_type="image/webp")],
    )
    assert resp.data == {"ok": True}
    assert captured["model"] == "gemini-4-hydrogen"
    assert captured["store"] is False
    assert captured["generation_config"] == {"thinking_level": "low"}
    assert len(captured["input"]) == 2
    assert captured["input"][1]["type"] == "image"


@pytest.mark.parametrize("provider", [ProviderKind.CLAUDE, ProviderKind.CLAUDE_EXTRA])
async def test_generate_json_claude_and_claude_extra_omits_temperature_and_skips_thinking(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind
) -> None:
    captured: dict[str, Any] = {}

    class FakeMessages:
        async def create(self, **kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(
                content=[
                    SimpleNamespace(type="thinking", thinking="internal"),
                    SimpleNamespace(type="text", text='{"ok": true, "v": 2}'),
                ]
            )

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
    assert model == "claude-sonnet-5-5"
    assert "temperature" not in captured
    assert captured["max_tokens"] >= 1024


class _Recorder:
    """두 SDK 의 요청을 가로채 보낸 값을 담는다."""

    def __init__(self) -> None:
        self.sent: dict[str, Any] = {}
        self.responses = self.messages = self

    def __call__(self, **kwargs: Any) -> _Recorder:
        return self

    async def create(self, **kwargs: Any) -> Any:
        self.sent = kwargs
        return SimpleNamespace(output_text="{}", content=[SimpleNamespace(type="text", text="{}")])

    async def close(self) -> None:
        return None


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()
    monkeypatch.setattr(ai_providers, "AsyncOpenAI", recorder)
    monkeypatch.setattr(ai_providers, "AsyncAnthropic", recorder)
    return recorder


@pytest.mark.parametrize(
    ("provider", "model", "field", "room"),
    [
        (ProviderKind.CLAUDE, "claude-sonnet-5-5", "max_tokens", THINKING_TOKENS),
        (ProviderKind.CLAUDE_EXTRA, "claude-opus-5-5", "max_tokens", THINKING_TOKENS),
        (ProviderKind.OPENAI, "gpt-6.2-sol", "max_output_tokens", THINKING_TOKENS),
        # 생각하지 않는 모델에는 얹지 않는다. 출력 상한이 4,096 인 모델은 요청을 거절한다.
        (ProviderKind.OPENAI, "gpt-4-turbo", "max_output_tokens", 0),
    ],
)
async def test_thinking_does_not_eat_into_the_room_for_the_answer(
    recorder: _Recorder, provider: ProviderKind, model: str, field: str, room: int
) -> None:
    await generate_json(
        provider=provider,
        api_key="synthetic-token",  # scan-secrets-allow
        model=model,
        system_prompt="s",
        user_prompt="u",
        max_tokens=4000,
    )
    assert recorder.sent[field] == 4000 + room


@pytest.mark.parametrize(
    ("provider", "model", "effort", "expected"),
    [
        (ProviderKind.CLAUDE, "claude-sonnet-5-5", "low", {"effort": "low"}),
        (ProviderKind.CLAUDE, "claude-sonnet-5-5", None, None),
        # 이 모델은 effort 를 받지 않는다.
        (ProviderKind.CLAUDE, "claude-haiku-4-5-20251001", "low", None),
        (ProviderKind.OPENAI, "gpt-6.2-sol", "low", None),
    ],
)
async def test_effort_goes_only_to_claude_models_that_accept_it(
    recorder: _Recorder, provider: ProviderKind, model: str, effort: Any, expected: Any
) -> None:
    await generate_json(
        provider=provider,
        api_key="synthetic-token",  # scan-secrets-allow
        model=model,
        system_prompt="s",
        user_prompt="u",
        claude_effort=effort,
    )
    assert recorder.sent.get("output_config") == expected


async def test_list_provider_models_filters_and_prioritizes_recommended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeOpenAIModels:
        async def list(self) -> Any:
            return SimpleNamespace(
                data=[
                    SimpleNamespace(id="gpt-6.2-sol"),
                    SimpleNamespace(id="gpt-6-luna"),
                    SimpleNamespace(id="dall-e-3"),
                    SimpleNamespace(id="whisper-1"),
                    SimpleNamespace(id="gpt-5.6-luna"),
                    SimpleNamespace(id="o3"),
                ]
            )

    class FakeOpenAI:
        def __init__(self, **kwargs: Any) -> None:
            self.models = FakeOpenAIModels()

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncOpenAI", FakeOpenAI)
    openai_models = await list_provider_models(
        provider=ProviderKind.OPENAI,
        api_key="synthetic-openai-token",  # scan-secrets-allow
    )
    assert openai_models[:3] == ["gpt-6-luna", "gpt-6.2-sol", "gpt-5.6-luna"]
    assert "o3" in openai_models
    assert "dall-e-3" not in openai_models

    class FakeGeminiModels:
        async def list(self) -> AsyncIterator[Any]:
            async def _gen() -> AsyncIterator[Any]:
                for name in (
                    "models/gemini-4-hydrogen",
                    "models/gemini-4-carbon",
                    "models/gemini-embedding-001",
                    "models/gemini-3.8-flash-tts",
                    "models/gemini-3.8-flash",
                ):
                    yield SimpleNamespace(name=name)

            return _gen()

    class FakeGeminiClient:
        def __init__(self, **kwargs: Any) -> None:
            self.aio = SimpleNamespace(models=FakeGeminiModels())

    monkeypatch.setattr(ai_providers.genai, "Client", FakeGeminiClient)
    gemini_models = await list_provider_models(
        provider=ProviderKind.GEMINI,
        api_key="synthetic-gemini-token",  # scan-secrets-allow
    )
    assert gemini_models == ["gemini-4-hydrogen", "gemini-4-carbon", "gemini-3.8-flash"]

    class FakeClaudeModels:
        async def list(self, **kwargs: Any) -> Any:
            return SimpleNamespace(
                data=[
                    SimpleNamespace(id="claude-opus-5-5"),
                    SimpleNamespace(id="claude-sonnet-5-5"),
                    SimpleNamespace(id="claude-custom-preview"),
                ]
            )

    class FakeAnthropic:
        def __init__(self, **kwargs: Any) -> None:
            self.models = FakeClaudeModels()

        async def close(self) -> None:
            return None

    monkeypatch.setattr(ai_providers, "AsyncAnthropic", FakeAnthropic)
    claude_models = await list_provider_models(
        provider=ProviderKind.CLAUDE,
        api_key="synthetic-claude-token",  # scan-secrets-allow
    )
    assert claude_models[:2] == ["claude-sonnet-5-5", "claude-opus-5-5"]
    assert "claude-custom-preview" in claude_models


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
    with pytest.raises(AiProviderError, match="지원하지 않는"):
        await list_provider_models(
            provider=ProviderKind.EXA,
            api_key="synthetic-key",  # scan-secrets-allow
        )
