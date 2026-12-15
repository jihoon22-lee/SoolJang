"""확인된 이름을 연결하는 순수 검색 규칙. 제품 동일성 판정에는 사용하지 않는다."""

import json
import re
import unicodedata
from functools import lru_cache
from importlib.resources import files
from typing import TypedDict


class BrandAliases(TypedDict):
    canonical: str
    aliases: list[str]
    scope: str
    source_url: str
    checked_on: str


ALIASES: list[BrandAliases] = json.loads(
    files("sooljang.domain").joinpath("search_aliases.json").read_text(encoding="utf-8")
)
_CHOSUNG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def normalize_search_text(value: str) -> str:
    """Unicode·악센트·구두점·숙성 표기를 검색용으로만 정규화한다."""
    value = unicodedata.normalize("NFKC", value).lower()
    decomposed: list[str] = []
    latin_base = False
    for character in unicodedata.normalize("NFD", value):
        is_mark = unicodedata.category(character).startswith("M")
        if not is_mark:
            latin_base = "LATIN" in unicodedata.name(character, "")
        if not (is_mark and latin_base):
            decomposed.append(character)
    value = "".join(decomposed)
    value = unicodedata.normalize("NFC", value)
    value = re.sub(r"(\d+)\s*(?:years?\s*old|years?|yo|yr|y|년)(?![a-z])", r"\1", value)
    # `0.7l병`처럼 한글이 붙어도 바꾸되, `batch 1l2` 같은 판본 표기(뒤에 숫자·밑줄)는 그대로 둔다.
    value = re.sub(r"(\d+(?:\.\d+)?)\s*l(?![a-z0-9_])", lambda m: f"{_liters_to_ml(m[1])}ml", value)
    value = re.sub(r"[^\w\s]", " ", value).replace("_", " ")
    return " ".join(value.split())


def _liters_to_ml(liters: str) -> str:
    """ "1.1" → "1100". 웹 `search.ts::litersToMl`과 같은 문자열 이동 규칙이다(부동소수 없음)."""
    whole, _, fraction = liters.partition(".")
    padded = fraction.ljust(3, "0")
    integer = (whole + padded[:3]).lstrip("0") or "0"
    rest = padded[3:].rstrip("0")
    return f"{integer}.{rest}" if rest else integer


def _alias_pattern(alias: str) -> re.Pattern[str]:
    needle = r"\s*".join(re.escape(part) for part in normalize_search_text(alias).split())
    return re.compile(r"(?<![a-z가-힣])" + needle + r"(?![a-z가-힣])")


# Compile the immutable dictionary once, not for every product/keystroke.
_ALIAS_RULES = tuple(
    (_alias_pattern(alias), normalize_search_text(entry["canonical"]))
    for entry in ALIASES
    for alias in sorted(entry["aliases"], key=len, reverse=True)
)


@lru_cache(maxsize=4096)
def _canonical(value: str) -> str:
    value = normalize_search_text(value)
    for pattern, canonical in _ALIAS_RULES:
        value = pattern.sub(canonical, value)
    return value


def _chosung(value: str) -> str:
    return "".join(
        _CHOSUNG[(ord(c) - 0xAC00) // 588] if 0xAC00 <= ord(c) <= 0xD7A3 else c for c in value
    )


def _is_chosung_token(token: str) -> bool:
    return bool(token) and all(c in _CHOSUNG for c in token)


@lru_cache(maxsize=4096)
def _chosung_candidates(name: str) -> tuple[str, ...]:
    values = [name]
    canonical = _canonical(name)
    for entry in ALIASES:
        key = normalize_search_text(str(entry["canonical"]))
        if key in canonical:
            values.extend(canonical.replace(key, str(alias)) for alias in entry["aliases"])
    return tuple(_chosung(v).replace(" ", "") for v in values)


# 한글 별칭(공백 제거). 입력 중인 앞부분("발렌", "글렌리")을 별칭 전체로 채워 볼 때 쓴다.
_KOREAN_ALIASES = tuple(
    sorted(
        {
            normalize_search_text(alias).replace(" ", "")
            for entry in ALIASES
            for alias in entry["aliases"]
            if re.search(r"[가-힣]", alias)
        }
    )
)


@lru_cache(maxsize=256)
def _alias_prefix_completions(query: str) -> tuple[str, ...]:
    """질의 끝의 한글 두 글자 이상이 별칭의 앞부분이면 그 별칭으로 채운 질의들(웹과 같은 규칙).

    제품마다 다시 계산하지 않게 질의별로 기억한다. 끝 글자는 뒤에서 한 번만 훑는다(정규식
    역추적으로 긴 입력에서 제곱 시간이 들지 않게).
    """
    compact = normalize_search_text(query).replace(" ", "")
    start = len(compact)
    while start > 0 and "가" <= compact[start - 1] <= "힣":
        start -= 1
    if len(compact) - start < 2:
        return ()
    head, typed = compact[:start], compact[start:]
    return tuple(
        head + alias for alias in _KOREAN_ALIASES if alias != typed and alias.startswith(typed)
    )


def matches_query(name: str, query: str) -> bool:
    """별칭·초성·토큰 순서 무관 검색을 지원하되 숫자와 판본 토큰을 버리지 않는다."""
    if not query.strip():
        return True
    if _matches_exactly(name, query):
        return True
    return any(_matches_exactly(name, completed) for completed in _alias_prefix_completions(query))


def _matches_exactly(name: str, query: str) -> bool:
    stripped = query.strip()
    if _is_chosung_token(stripped):
        return any(stripped in cand for cand in _chosung_candidates(name))

    raw_tokens = stripped.split()
    chosung_tokens = [tok for tok in raw_tokens if _is_chosung_token(tok)]
    if chosung_tokens:
        cands = _chosung_candidates(name)
        if not all(any(tok in cand for cand in cands) for tok in chosung_tokens):
            return False
        rest = " ".join(tok for tok in raw_tokens if not _is_chosung_token(tok))
        return not rest or _matches_exactly(name, rest)

    haystack, needle = _canonical(name), _canonical(query)
    # 질의의 숫자는 정규화한 이름의 숫자와 통째로 맞아야 한다. 이름 원문의 소수("… 0.7L"의 "0.7")도
    # 인정하되 소수 전체로만 본다 — "0"·"7" 조각으로 나누면 "7"이 700ml에 걸린다.
    haystack_numbers = set(re.findall(r"\d+", haystack))
    raw_numbers = set(re.findall(r"\d+(?:\.\d+)?", name.lower())) | haystack_numbers
    if not (
        set(re.findall(r"\d+", needle)) <= haystack_numbers
        # 정규화는 "0.7"을 "0 7"로 나누므로 소수는 질의 원문에서 읽는다.
        or set(re.findall(r"\d+(?:\.\d+)?", query.lower())) <= raw_numbers
    ):
        return False
    if stripped.lower() in name.lower():
        return True
    compact_haystack = haystack.replace(" ", "")
    if needle.replace(" ", "") in compact_haystack:
        return True
    needle_tokens = needle.split()
    if len(needle_tokens) > 1:
        return all(tok in compact_haystack for tok in needle_tokens)
    return False


def expand_search_queries(query: str) -> list[str]:
    """원 질의와 확인한 이름의 반대 언어 표기, 최대 2개. 알 수 없는 이름은 추측하지 않는다."""
    original = query.strip()
    if not original:
        return []
    for entry in ALIASES:
        for alias in sorted(entry["aliases"], key=len, reverse=True):
            target = entry["canonical"] if re.search(r"[가-힣]", alias) else entry["aliases"][0]
            # Only replace the known brand span. Edition, units and punctuation stay verbatim.
            needle = r"\s*".join(re.escape(part) for part in alias.split())
            needle = needle.replace("’", "['’]")
            expanded = re.sub(
                r"(?<![a-z가-힣])" + needle + r"(?![a-z가-힣])",
                target,
                original,
                flags=re.IGNORECASE,
            )
            if expanded != original:
                return [original, expanded]
    return [original]
