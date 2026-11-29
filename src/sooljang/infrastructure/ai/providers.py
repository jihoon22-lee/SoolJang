"""멀티 프로바이더 AI 호출 어댑터 (OpenAI · Gemini · Anthropic Claude · Claude Extra).

외부 SDK 호출과 에러 정규화를 이 경계 안에 격리해 도메인·서비스가 SDK 구현을 알지 못하게 한다.
평문 API 키는 예외 메시지나 로그에 절대 남기지 않는다.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from anthropic import APIError as AnthropicAPIError
from anthropic import AsyncAnthropic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from openai import APIError as OpenAIAPIError
from openai import AsyncOpenAI

from sooljang.infrastructure.database.models.ai_settings import DEFAULT_MODELS, ProviderKind

RECOMMENDED_MODELS: dict[ProviderKind, tuple[str, ...]] = {
    ProviderKind.OPENAI: ("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"),
    ProviderKind.GEMINI: ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    ProviderKind.CLAUDE: ("claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-6"),
    ProviderKind.CLAUDE_EXTRA: (
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
        "claude-opus-4-6",
    ),
}

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class AiProviderError(RuntimeError):
    """AI 제공자 호출·응답 파싱 실패."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class ImageInput:
    """비전 요청에 첨부할 단일 이미지."""

    data: bytes
    media_type: str = "image/webp"


@dataclass(frozen=True, slots=True)
class AiResponse:
    """구조화 JSON 생성 결과."""

    text: str
    data: dict[str, Any]
    provider: ProviderKind
    model: str


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """LLM 텍스트 응답에서 최상위 JSON 객체를 안전하게 추출한다."""
    text = raw_text.strip()
    if not text:
        raise AiProviderError("AI 응답이 비어 있습니다")

    candidates = [text]
    fenced = _FENCE_RE.search(text)
    if fenced:
        candidates.insert(0, fenced.group(1).strip())
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(text[first_brace : last_brace + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    raise AiProviderError("AI 응답을 JSON 형식으로 해석하지 못했습니다")


async def _call_openai(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    images: Sequence[ImageInput],
    max_tokens: int,
    timeout_seconds: float,
) -> str:
    content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    for img in images:
        b64 = base64.b64encode(img.data).decode("ascii")
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:{img.media_type};base64,{b64}"}}
        )
    client = AsyncOpenAI(api_key=api_key, timeout=timeout_seconds, max_retries=0)
    try:
        completion = await client.chat.completions.create(
            model=model,
            messages=cast(
                Any,
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": content},
                ],
            ),
            response_format={"type": "json_object"},
            max_tokens=max_tokens,
            temperature=0.2,
        )
    except OpenAIAPIError as error:
        code = getattr(error, "status_code", 502) or 502
        if code in {401, 403}:
            raise AiProviderError("OpenAI API 키 인증에 실패했습니다", status_code=401) from None
        if code == 429:
            raise AiProviderError("OpenAI 요청 한도를 초과했습니다", status_code=429) from None
        raise AiProviderError(f"OpenAI 호출 오류 (HTTP {code})", status_code=502) from None
    except TimeoutError:
        raise AiProviderError("OpenAI 응답 시간이 초과되었습니다", status_code=504) from None
    finally:
        await client.close()

    choice = completion.choices[0] if completion.choices else None
    return (choice.message.content or "") if choice and choice.message else ""


async def _call_gemini(
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    images: Sequence[ImageInput],
    max_tokens: int,
    timeout_seconds: float,
) -> str:
    parts: list[Any] = [user_prompt]
    for img in images:
        parts.append(genai_types.Part.from_bytes(data=img.data, mime_type=img.media_type))
    client = genai.Client(api_key=api_key)
    try:
        async with asyncio.timeout(timeout_seconds):
            response = await client.aio.models.generate_content(
                model=model,
                contents=parts,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    max_output_tokens=max_tokens,
                    temperature=0.2,
                ),
            )
    except genai_errors.APIError as error:
        code = getattr(error, "code", 502) or 502
        if code in {401, 403}:
            raise AiProviderError("Gemini API 키 인증에 실패했습니다", status_code=401) from None
        if code == 429:
            raise AiProviderError("Gemini 요청 한도를 초과했습니다", status_code=429) from None
        raise AiProviderError(f"Gemini 호출 오류 (HTTP {code})", status_code=502) from None
    except TimeoutError:
        raise AiProviderError("Gemini 응답 시간이 초과되었습니다", status_code=504) from None
    return response.text or ""


async def _call_claude(
    *,
    provider_label: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    images: Sequence[ImageInput],
    max_tokens: int,
    timeout_seconds: float,
) -> str:
    blocks: list[dict[str, Any]] = []
    for img in images:
        blocks.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.media_type,
                    "data": base64.b64encode(img.data).decode("ascii"),
                },
            }
        )
    blocks.append({"type": "text", "text": user_prompt})
    client = AsyncAnthropic(api_key=api_key, timeout=timeout_seconds, max_retries=0)
    try:
        message = await client.messages.create(
            model=model,
            system=system_prompt,
            max_tokens=max_tokens,
            temperature=0.2,
            messages=cast(Any, [{"role": "user", "content": blocks}]),
        )
    except AnthropicAPIError as error:
        code = getattr(error, "status_code", 502) or 502
        if code in {401, 403}:
            raise AiProviderError(
                f"{provider_label} API 키 인증에 실패했습니다", status_code=401
            ) from None
        if code == 429:
            raise AiProviderError(
                f"{provider_label} 요청 한도를 초과했습니다", status_code=429
            ) from None
        raise AiProviderError(
            f"{provider_label} 호출 오류 (HTTP {code})", status_code=502
        ) from None
    except TimeoutError:
        raise AiProviderError(
            f"{provider_label} 응답 시간이 초과되었습니다", status_code=504
        ) from None
    finally:
        await client.close()

    texts = [getattr(block, "text", "") for block in message.content if getattr(block, "text", "")]
    return "\n".join(texts)


async def generate_json(
    *,
    provider: ProviderKind,
    api_key: str,
    model: str | None = None,
    system_prompt: str,
    user_prompt: str,
    images: Sequence[ImageInput] = (),
    max_tokens: int = 1200,
    timeout_seconds: float = 40.0,
) -> AiResponse:
    """선택한 AI 제공자로 구조화 JSON 응답을 생성한다."""
    if not api_key.strip():
        raise AiProviderError("AI API 키가 설정되지 않았습니다", status_code=400)
    resolved_model = (model or DEFAULT_MODELS.get(provider, "")).strip()
    if not resolved_model:
        raise AiProviderError(f"지원하지 않는 AI 제공자입니다: {provider}", status_code=400)

    if provider is ProviderKind.OPENAI:
        raw = await _call_openai(
            api_key=api_key,
            model=resolved_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            images=images,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
    elif provider is ProviderKind.GEMINI:
        raw = await _call_gemini(
            api_key=api_key,
            model=resolved_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            images=images,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
    elif provider in {ProviderKind.CLAUDE, ProviderKind.CLAUDE_EXTRA}:
        label = "Claude Extra" if provider is ProviderKind.CLAUDE_EXTRA else "Claude"
        raw = await _call_claude(
            provider_label=label,
            api_key=api_key,
            model=resolved_model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            images=images,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
    else:
        raise AiProviderError(f"AI 호출을 지원하지 않는 제공자입니다: {provider}", status_code=400)

    data = extract_json_object(raw)
    return AiResponse(text=raw, data=data, provider=provider, model=resolved_model)


async def ping_ai_provider(
    *, provider: ProviderKind, api_key: str, model: str | None = None
) -> str:
    """최소 토큰으로 AI 연결과 모델 응답을 검증한다."""
    result = await generate_json(
        provider=provider,
        api_key=api_key,
        model=model,
        system_prompt='Always reply strictly with JSON: {"ok": true}',
        user_prompt="Ping",
        max_tokens=32,
        timeout_seconds=20.0,
    )
    return result.model
