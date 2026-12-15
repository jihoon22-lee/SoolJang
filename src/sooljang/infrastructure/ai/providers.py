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
from anthropic import APITimeoutError as AnthropicTimeoutError
from anthropic import AsyncAnthropic
from google import genai
from google.genai import errors as genai_errors
from openai import APIError as OpenAIAPIError
from openai import APITimeoutError as OpenAITimeoutError
from openai import AsyncOpenAI

from sooljang.infrastructure.database.models.ai_settings import DEFAULT_MODELS, ProviderKind

RECOMMENDED_MODELS: dict[ProviderKind, tuple[str, ...]] = {
    ProviderKind.OPENAI: (
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-6.2-astra",
        "gpt-6.1-sol",
        "gpt-5.6-luna",
        "gpt-5.1",
    ),
    ProviderKind.GEMINI: (
        "gemini-4-hydrogen",
        "gemini-3.5-flash-lite",
        "gemini-4-argon",
        "gemini-4-neon",
        "gemini-4-carbon",
    ),
    ProviderKind.CLAUDE: (
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
        "claude-sonnet-4-6",
    ),
    ProviderKind.CLAUDE_EXTRA: (
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
        "claude-sonnet-4-6",
    ),
}

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_SECRET_TOKEN_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{12,}|Bearer\s+\S+)",
    re.IGNORECASE,
)

_OPENAI_ALLOWED_PREFIXES = ("gpt-", "o1", "o3", "o4", "chatgpt-")
_OPENAI_EXCLUDED_SUBSTRINGS = (
    "audio",
    "realtime",
    "tts",
    "whisper",
    "transcribe",
    "image",
    "dall-e",
    "embedding",
    "moderation",
    "sora",
    "video",
    "babbage",
    "davinci",
    "instruct",
    "diarize",
    "search-preview",
)
_GEMINI_EXCLUDED_SUBSTRINGS = (
    "embedding",
    "imagen",
    "veo",
    "lyria",
    "tts",
    "transcribe",
    "live",
    "image",
    "decision",
    "robotics",
    "aqa",
    "bison",
    "gecko",
    "nano-banana",
    "omni",
    "gemini-1.",
    "gemini-2.0",
)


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


def _safe_error_detail(error: BaseException) -> str:
    """프로바이더 예외에서 키·토큰을 제거한 짧은 오류 사유만 추출한다."""
    raw = ""
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        nested = body.get("error")
        if isinstance(nested, dict) and isinstance(nested.get("message"), str):
            raw = nested["message"]
        elif isinstance(body.get("message"), str):
            raw = body["message"]
    if not raw:
        msg = getattr(error, "message", None)
        if isinstance(msg, str):
            raw = msg
    if not raw:
        raw = str(error)
    sanitized = _SECRET_TOKEN_RE.sub("[redacted]", " ".join(raw.split())).strip()
    return sanitized[:160]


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


def _extract_openai_response_text(response: Any) -> str:
    output_text = getattr(response, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text
    chunks: list[str] = []
    for item in getattr(response, "output", None) or ():
        for part in getattr(item, "content", None) or ():
            text = getattr(part, "text", None)
            if isinstance(text, str) and text:
                chunks.append(text)
    return "\n".join(chunks)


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
    content: list[dict[str, Any]] = [{"type": "input_text", "text": user_prompt}]
    for img in images:
        b64 = base64.b64encode(img.data).decode("ascii")
        content.append(
            {
                "type": "input_image",
                "image_url": f"data:{img.media_type};base64,{b64}",
            }
        )
    client = AsyncOpenAI(api_key=api_key, timeout=timeout_seconds, max_retries=0)
    try:
        # Responses API 는 GPT-4o / GPT-4.1 / GPT-5.x / GPT-6.x / o-series 를 모두 지원하며,
        # temperature 를 생략해야 reasoning 모델의 HTTP 400 오류를 피할 수 있다.
        response = await client.responses.create(
            model=model,
            instructions=system_prompt,
            input=cast(Any, [{"role": "user", "content": content}]),
            text=cast(Any, {"format": {"type": "json_object"}}),
            max_output_tokens=max(max_tokens, 1024),
            store=False,
        )
    except OpenAITimeoutError, TimeoutError:
        raise AiProviderError("OpenAI 응답 시간이 초과되었습니다", status_code=504) from None
    except OpenAIAPIError as error:
        code = getattr(error, "status_code", 502) or 502
        if code in {401, 403}:
            raise AiProviderError("OpenAI API 키 인증에 실패했습니다", status_code=401) from None
        if code == 429:
            raise AiProviderError("OpenAI 요청 한도를 초과했습니다", status_code=429) from None
        detail = _safe_error_detail(error)
        suffix = f": {detail}" if detail else ""
        raise AiProviderError(f"OpenAI 호출 오류 (HTTP {code}){suffix}", status_code=502) from None
    finally:
        await client.close()

    return _extract_openai_response_text(response)


def _extract_gemini_interaction_text(interaction: Any) -> str:
    output_text = getattr(interaction, "output_text", None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text
    chunks: list[str] = []
    for step in getattr(interaction, "steps", None) or ():
        if getattr(step, "type", None) != "model_output":
            continue
        for part in getattr(step, "content", None) or ():
            if getattr(part, "type", "text") == "text":
                text = getattr(part, "text", None)
                if isinstance(text, str) and text:
                    chunks.append(text)
    return "\n".join(chunks)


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
    del max_tokens  # Gemini 4 는 입력·thinking·출력이 1M 윈도를 공유하므로 작은 상한을 두지 않는다.
    interaction_input: Any
    if images:
        items: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for img in images:
            items.append(
                {
                    "type": "image",
                    "data": base64.b64encode(img.data).decode("ascii"),
                    "mime_type": img.media_type,
                }
            )
        interaction_input = items
    else:
        interaction_input = user_prompt

    create_kwargs: dict[str, Any] = {
        "model": model,
        "system_instruction": system_prompt,
        "input": interaction_input,
        "response_format": {"type": "text", "mime_type": "application/json"},
        "store": False,
    }
    if model.startswith(("gemini-4-", "gemini-3.")):
        create_kwargs["generation_config"] = {"thinking_level": "low"}

    client = genai.Client(
        api_key=api_key,
        http_options={"retry_options": {"attempts": 1}},
    )
    try:
        async with asyncio.timeout(timeout_seconds):
            interaction = await client.aio.interactions.create(
                timeout=timeout_seconds, **create_kwargs
            )
    except TimeoutError:
        raise AiProviderError("Gemini 응답 시간이 초과되었습니다", status_code=504) from None
    except Exception as error:
        if isinstance(error, AiProviderError):
            raise
        if "timeout" in type(error).__name__.lower():
            raise AiProviderError("Gemini 응답 시간이 초과되었습니다", status_code=504) from None
        code = getattr(error, "status_code", None) or getattr(error, "code", None)
        status = int(code) if isinstance(code, int) else 502
        detail = _safe_error_detail(error)
        suffix = f": {detail}" if detail else ""
        if status in {401, 403}:
            raise AiProviderError("Gemini API 키 인증에 실패했습니다", status_code=401) from None
        if status == 429:
            raise AiProviderError(
                f"Gemini 요청 한도를 초과했습니다{suffix}", status_code=429
            ) from None
        if code is None and not isinstance(error, genai_errors.APIError):
            raise AiProviderError(f"Gemini 호출 오류{suffix}", status_code=502) from None
        raise AiProviderError(
            f"Gemini 호출 오류 (HTTP {status}){suffix}", status_code=502
        ) from None
    finally:
        aclose = getattr(getattr(client, "aio", None), "aclose", None)
        if callable(aclose):
            await aclose()
    return _extract_gemini_interaction_text(interaction)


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
        # Claude 5.5 는 adaptive thinking 이 기본이며 temperature 전달 시 400 오류를 낸다.
        message = await client.messages.create(
            model=model,
            system=system_prompt,
            max_tokens=max(max_tokens, 1024),
            messages=cast(Any, [{"role": "user", "content": blocks}]),
        )
    except AnthropicTimeoutError, TimeoutError:
        raise AiProviderError(
            f"{provider_label} 응답 시간이 초과되었습니다", status_code=504
        ) from None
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
        detail = _safe_error_detail(error)
        suffix = f": {detail}" if detail else ""
        raise AiProviderError(
            f"{provider_label} 호출 오류 (HTTP {code}){suffix}", status_code=502
        ) from None
    finally:
        await client.close()

    texts = [
        getattr(block, "text", "")
        for block in message.content
        if getattr(block, "type", "text") == "text" and getattr(block, "text", "")
    ]
    return "\n".join(texts)


def _merge_ordered_models(provider: ProviderKind, live_ids: Sequence[str]) -> list[str]:
    """추천 모델을 상단에 우선 배치하고, 나머지는 최신 이름순으로 중복 없이 정렬한다."""
    recommended = list(RECOMMENDED_MODELS.get(provider, ()))
    live_set = {m.strip() for m in live_ids if m and m.strip()}
    if not live_set:
        return recommended
    ordered: list[str] = [m for m in recommended if m in live_set]
    extras = sorted(live_set - set(ordered), reverse=True)
    return ordered + extras


async def list_provider_models(
    *,
    provider: ProviderKind,
    api_key: str,
    timeout_seconds: float = 15.0,
) -> list[str]:
    """제공자 Models API 에서 현재 계정으로 호출 가능한 텍스트·멀티모달 모델 ID 목록을 조회한다."""
    if not api_key.strip():
        raise AiProviderError("AI API 키가 설정되지 않았습니다", status_code=400)

    if provider is ProviderKind.OPENAI:
        client = AsyncOpenAI(api_key=api_key, timeout=timeout_seconds, max_retries=0)
        try:
            page = await client.models.list()
            raw_ids: list[str] = []
            for item in getattr(page, "data", page) or ():
                mid = str(getattr(item, "id", "") or "").strip()
                lower = mid.lower()
                if not lower.startswith(_OPENAI_ALLOWED_PREFIXES):
                    continue
                if any(bad in lower for bad in _OPENAI_EXCLUDED_SUBSTRINGS):
                    continue
                raw_ids.append(mid)
            return _merge_ordered_models(provider, raw_ids)
        except OpenAITimeoutError, TimeoutError:
            raise AiProviderError(
                "OpenAI 모델 목록 조회 시간이 초과되었습니다", status_code=504
            ) from None
        except OpenAIAPIError as error:
            code = getattr(error, "status_code", 502) or 502
            if code in {401, 403}:
                raise AiProviderError(
                    "OpenAI API 키 인증에 실패했습니다", status_code=401
                ) from None
            detail = _safe_error_detail(error)
            suffix = f": {detail}" if detail else ""
            raise AiProviderError(
                f"OpenAI 모델 목록 조회 실패 (HTTP {code}){suffix}", status_code=502
            ) from None
        finally:
            await client.close()

    if provider is ProviderKind.GEMINI:
        client = genai.Client(api_key=api_key)
        try:
            raw_ids = []
            async with asyncio.timeout(timeout_seconds):
                pager = await client.aio.models.list()
                async for item in pager:
                    name = str(getattr(item, "name", "") or "").strip()
                    mid = name.removeprefix("models/")
                    lower = mid.lower()
                    if not (lower.startswith("gemini-") or lower.startswith("gemma-")):
                        continue
                    if any(bad in lower for bad in _GEMINI_EXCLUDED_SUBSTRINGS):
                        continue
                    raw_ids.append(mid)
            return _merge_ordered_models(provider, raw_ids)
        except genai_errors.APIError as error:
            code = getattr(error, "code", 502) or 502
            if code in {401, 403}:
                raise AiProviderError(
                    "Gemini API 키 인증에 실패했습니다", status_code=401
                ) from None
            detail = _safe_error_detail(error)
            suffix = f": {detail}" if detail else ""
            raise AiProviderError(
                f"Gemini 모델 목록 조회 실패 (HTTP {code}){suffix}", status_code=502
            ) from None
        except TimeoutError:
            raise AiProviderError(
                "Gemini 모델 목록 조회 시간이 초과되었습니다", status_code=504
            ) from None
        finally:
            aclose = getattr(getattr(client, "aio", None), "aclose", None)
            if callable(aclose):
                await aclose()

    if provider in {ProviderKind.CLAUDE, ProviderKind.CLAUDE_EXTRA}:
        label = "Claude Extra" if provider is ProviderKind.CLAUDE_EXTRA else "Claude"
        client = AsyncAnthropic(api_key=api_key, timeout=timeout_seconds, max_retries=0)
        try:
            page = await client.models.list(limit=100)
            raw_ids = [
                str(getattr(item, "id", "") or "").strip()
                for item in getattr(page, "data", page) or ()
                if str(getattr(item, "id", "") or "").strip()
            ]
            return _merge_ordered_models(provider, raw_ids)
        except AnthropicTimeoutError, TimeoutError:
            raise AiProviderError(
                f"{label} 모델 목록 조회 시간이 초과되었습니다", status_code=504
            ) from None
        except AnthropicAPIError as error:
            code = getattr(error, "status_code", 502) or 502
            if code in {401, 403}:
                raise AiProviderError(
                    f"{label} API 키 인증에 실패했습니다", status_code=401
                ) from None
            detail = _safe_error_detail(error)
            suffix = f": {detail}" if detail else ""
            raise AiProviderError(
                f"{label} 모델 목록 조회 실패 (HTTP {code}){suffix}", status_code=502
            ) from None
        finally:
            await client.close()

    raise AiProviderError(
        f"AI 모델 목록 조회를 지원하지 않는 제공자입니다: {provider}",
        status_code=400,
    )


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
    """최신 reasoning 모델을 포함해 AI 연결과 모델 응답을 검증한다."""
    result = await generate_json(
        provider=provider,
        api_key=api_key,
        model=model,
        system_prompt='Always reply strictly with JSON: {"ok": true}',
        user_prompt='Reply with {"ok": true} in JSON.',
        max_tokens=1024,
        timeout_seconds=30.0,
    )
    return result.model
