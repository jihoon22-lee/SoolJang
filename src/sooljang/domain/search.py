"""확인된 이름을 연결하는 순수 검색 규칙. 제품 동일성 판정에는 사용하지 않는다."""

import json
import re
import unicodedata
from dataclasses import dataclass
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


# 긴 이름부터 한 번에 치환한다. 같은 브랜드를 매 제품마다 수백 번 스캔하지 않는다.
_CANONICAL_ALIASES = tuple(
    (normalize_search_text(entry["canonical"]), tuple(entry["aliases"])) for entry in ALIASES
)
_ALIAS_BY_KEY = {
    normalize_search_text(alias).replace(" ", ""): canonical
    for canonical, aliases in _CANONICAL_ALIASES
    for alias in aliases
}
_PATTERNS = sorted(
    {
        r"\s*".join(re.escape(token) for token in normalize_search_text(alias).split())
        for _, aliases in _CANONICAL_ALIASES
        for alias in aliases
    },
    key=lambda pattern: (-len(pattern), pattern),
)
_ALIAS_PATTERN = re.compile(r"(?<![a-z가-힣])(?:" + "|".join(_PATTERNS) + r")(?![a-z가-힣])")
_CHOSUNG_DIGIT = re.compile(r"(?<=[ㄱ-ㅎ])(?=\d)|(?<=\d)(?=[ㄱ-ㅎ])")


@lru_cache(maxsize=32768)
def _canonical(value: str) -> str:
    return _ALIAS_PATTERN.sub(
        lambda match: _ALIAS_BY_KEY[match[0].replace(" ", "")], normalize_search_text(value)
    )


def _chosung(value: str) -> str:
    return "".join(
        _CHOSUNG[(ord(c) - 0xAC00) // 588] if 0xAC00 <= ord(c) <= 0xD7A3 else c for c in value
    )


def _is_chosung_token(token: str) -> bool:
    return bool(token) and all(c in _CHOSUNG for c in token)


@lru_cache(maxsize=16384)
def _chosung_candidates(name: str) -> tuple[str, ...]:
    values = [name]
    canonical = _canonical(name)
    for key, aliases in _CANONICAL_ALIASES:
        if key in canonical:
            values.extend(canonical.replace(key, alias) for alias in aliases)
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


@dataclass(frozen=True, slots=True)
class _SearchText:
    text: str
    compact: str
    numbers: frozenset[str]
    decimals: frozenset[str]


@lru_cache(maxsize=32768)
def _prepared(value: str) -> _SearchText:
    text = _canonical(value)
    return _SearchText(
        text,
        text.replace(" ", ""),
        frozenset(re.findall(r"\d+", text)),
        frozenset(re.findall(r"\d+(?:\.\d+)?", value)),
    )


@lru_cache(maxsize=512)
def _query_parts(query: str) -> tuple[tuple[str, ...], str]:
    parts = _CHOSUNG_DIGIT.sub(" ", query).split()
    initials = tuple(tok for tok in parts if _is_chosung_token(tok))
    return initials, " ".join(tok for tok in parts if not _is_chosung_token(tok))


def matches_query(name: str, query: str) -> bool:
    """제품명·별칭·초성에 일치하면서 숫자와 판본 토큰을 모두 보존한다."""
    if not query.strip():
        return True
    return _matches_exactly(name, query) or any(
        _matches_exactly(name, completed) for completed in _alias_prefix_completions(query)
    )


def _matches_exactly(name: str, query: str) -> bool:
    initials, rest = _query_parts(query)
    if initials:
        cands = _chosung_candidates(name)
        if not all(any(tok in cand for cand in cands) for tok in initials):
            return False
        if not rest:
            return True
    needle = _prepared(rest)
    haystack = _prepared(name)
    # 숫자는 분절된 부분 문자열로 검색하지 않는다. 원문 소수는 소수 전체도 허용한다.
    if not (
        needle.numbers <= haystack.numbers
        or needle.decimals <= (haystack.decimals | haystack.numbers)
    ):
        return False
    if rest.lower() in name.lower():
        return True
    if not needle.compact:
        return False
    if needle.compact in haystack.compact:
        return True
    tokens = needle.text.split()
    return len(tokens) > 1 and all(token in haystack.compact for token in tokens)


def search_rank(name: str, aliases: tuple[str, ...], query: str) -> int | None:
    """정확한 제품명, 접두사, 별칭, 부분 일치 순으로 후보를 정렬할 때 쓴다."""
    needle = query.strip().casefold()
    text = name.casefold()
    if text == needle:
        return 0
    direct = matches_query(name, query)
    if direct and text.startswith(needle):
        return 1
    if any(alias.casefold() == needle for alias in aliases):
        return 2
    if direct and _prepared(name).compact.startswith(_prepared(query).compact):
        return 2
    if any(matches_query(alias, query) for alias in aliases):
        return 3
    return 4 if direct else None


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
