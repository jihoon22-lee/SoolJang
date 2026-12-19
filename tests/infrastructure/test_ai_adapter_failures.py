"""합성 응답으로 SDK 수명, 연결 판정, 오류 비노출 계약을 확인한다."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from sooljang.infrastructure.ai import providers as sdk
from sooljang.infrastructure.database.models import ProviderKind

NAMES = [ProviderKind.OPENAI, ProviderKind.GEMINI, ProviderKind.CLAUDE, ProviderKind.CLAUDE_EXTRA]


class RemoteError(Exception):
    def __init__(self, status: object) -> None:
        self.status_code = status
        self.code = status
        self.body = {"error": {"message": "synthetic-personal-record"}}
        super().__init__("synthetic-personal-record")


def clients(monkeypatch: pytest.MonkeyPatch, call: AsyncMock) -> AsyncMock:
    close = AsyncMock()
    endpoint = SimpleNamespace(list=call, create=call)
    client = SimpleNamespace(
        aio=SimpleNamespace(aclose=close, models=endpoint, interactions=endpoint),
        models=endpoint,
        responses=endpoint,
        messages=endpoint,
        close=close,
    )
    for name in ("OpenAIAPIError", "AnthropicAPIError"):
        monkeypatch.setattr(sdk, name, RemoteError)
    monkeypatch.setattr(sdk.genai_errors, "APIError", RemoteError)

    def factory(**_: Any) -> Any:
        return client

    monkeypatch.setattr(sdk, "AsyncOpenAI", factory)
    monkeypatch.setattr(sdk, "AsyncAnthropic", factory)
    monkeypatch.setattr(sdk.genai, "Client", factory)
    return close


@pytest.mark.parametrize("provider", NAMES)
@pytest.mark.parametrize(
    "status,expected", [(401, 401), (403, 401), (429, 429), (503, 502), ("bad", 502), (None, 504)]
)
async def test_generation_fails_without_repeating_or_disclosing_content(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind, status: object, expected: int
) -> None:
    call = AsyncMock(side_effect=RemoteError(status) if status is not None else TimeoutError())
    close = clients(monkeypatch, call)
    with pytest.raises(sdk.AiProviderError) as raised:
        await sdk.generate_json(
            provider=provider,
            api_key="test",
            model="dummy",
            system_prompt="test",
            user_prompt="test",
            images=[sdk.ImageInput(b"data")],
        )
    assert "synthetic-personal-record" not in str(raised.value)
    assert raised.value.status_code == expected
    call.assert_awaited_once()
    close.assert_awaited_once()


@pytest.mark.parametrize("provider", NAMES)
@pytest.mark.parametrize("status,expected", [(403, 401), (500, 502), (None, 504)])
async def test_model_lookup_errors_release_client(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind, status: object, expected: int
) -> None:
    call = AsyncMock(side_effect=RemoteError(status) if status is not None else TimeoutError())
    close = clients(monkeypatch, call)
    with pytest.raises(sdk.AiProviderError) as raised:
        await sdk.list_provider_models(provider=provider, api_key="test")
    assert raised.value.status_code == expected
    assert "synthetic-personal-record" not in str(raised.value)
    close.assert_awaited_once()


@pytest.mark.parametrize("provider", NAMES)
async def test_cancelled_call_releases_client_without_retry(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind
) -> None:
    call = AsyncMock(side_effect=asyncio.CancelledError())
    close = clients(monkeypatch, call)
    with pytest.raises(asyncio.CancelledError):
        await sdk.ping_ai_provider(provider=provider, api_key="test")
    call.assert_awaited_once()
    close.assert_awaited_once()


@pytest.mark.parametrize("provider", NAMES)
@pytest.mark.parametrize("ok", [True, False])
async def test_connectivity_requires_a_true_check_from_the_text_parts(
    monkeypatch: pytest.MonkeyPatch, provider: ProviderKind, ok: bool
) -> None:
    msg = '{"ok": true}' if ok else '{"ok": false}'
    parts = [
        SimpleNamespace(type="image"),
        SimpleNamespace(type="text", text=""),
        SimpleNamespace(type="text", text=msg),
    ]
    result = SimpleNamespace(
        steps=[SimpleNamespace(type="tool"), SimpleNamespace(type="model_output", content=parts)],
        output=[SimpleNamespace(content=parts)],
        content=parts,
    )
    call = AsyncMock(return_value=result)
    close = clients(monkeypatch, call)

    async def ping() -> str:
        return await sdk.ping_ai_provider(provider=provider, api_key="test", model="dummy")

    if ok:
        assert await ping() == "dummy"
    else:
        with pytest.raises(sdk.AiProviderError, match="연결 확인"):
            await ping()
    if provider == ProviderKind.GEMINI:
        assert call.await_args is not None
        assert isinstance(call.await_args.kwargs["input"], str)
        assert "generation_config" not in call.await_args.kwargs
    close.assert_awaited_once()


async def test_no_supported_models_does_not_substitute_recommendations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    close = clients(
        monkeypatch,
        AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(id="gpt-image-1")])),
    )
    assert await sdk.list_provider_models(provider=ProviderKind.OPENAI, api_key="test") == []
    close.assert_awaited_once()
    with pytest.raises(sdk.AiProviderError, match="API 키"):
        await sdk.list_provider_models(provider=ProviderKind.OPENAI, api_key="  ")
    with pytest.raises(sdk.AiProviderError, match="지원하지 않는"):
        await sdk.generate_json(
            provider=ProviderKind.BRAVE,
            model="dummy",
            api_key="test",
            system_prompt="s",
            user_prompt="u",
        )


async def test_sdk_specific_gemini_timeout_and_wrapped_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ReadTimeout(Exception):
        pass

    for exc, expected in [
        (ReadTimeout(), 504),
        (sdk.AiProviderError("안내", status_code=400), 400),
    ]:
        close = clients(monkeypatch, AsyncMock(side_effect=exc))
        with pytest.raises(sdk.AiProviderError) as raised:
            await sdk.ping_ai_provider(provider=ProviderKind.GEMINI, api_key="test")
        assert raised.value.status_code == expected
        close.assert_awaited_once()
