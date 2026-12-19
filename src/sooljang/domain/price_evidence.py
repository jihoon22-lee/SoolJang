"""검색 문서에서 제품·판본·용량·단일 판매 조건이 확인되는 원화 표기만 추출한다."""

import re
import unicodedata
from decimal import Decimal

from sooljang.domain.search import matches_query

_VOLUME = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(ml|l|밀리리터|리터)(?![a-z])", re.I)
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d{1,10})(?:\.\d+)?"
_PRICE = re.compile(
    rf"(?<![\d.,])(?:(?:₩|krw)\s*)?({_NUMBER})(?:\s*[~∼–-]\s*({_NUMBER}))?\s*(만\s*)?원"
    rf"|(?:₩|krw)\s*({_NUMBER})(?![\d.,])",
    re.I,
)
_CONDITIONAL = re.compile(
    r"세트|묶음|패키지|한정판|직구|면세|회원|쿠폰|적립|카드|할인|특가|행사|배송비|잔당|바틀\s*셰어"
    r"|\d+\s*(?:개|병|입|팩|\+|[x×]\s*\d)|\b(?:set|gift|bundle|duty\s*free|pack|each|off)\b",
    re.I,
)
_EDITION = re.compile(
    r"(?<!\d)(?:19\d{2}|20\d{2})(?!\d)|(?:\d+(?:\.\d+)?)\s*(?:년|yo|years?|%)"
    r"|(?:배치|batch|cask|캐스크|no\.)\s*[#:]?\s*[\da-z-]+",
    re.I,
)
_VARIANT = re.compile(
    r"(?<![a-z])(?:limited|reserve|special|single\s*cask|double\s*oak|cask\s*strength)\b"
    r"|리저브|스페셜|싱글\s*캐스크|캐스크\s*스트렝스|더블\s*오크",
    re.I,
)
_PRICE_CLAIM = re.compile(
    r"(?:가격|시세|구매|판매가|저렴|특가|할인|가성비|원대|₩|krw|\d\s*만?\s*원)", re.I
)


def non_price_summary(text: str | None) -> str | None:
    """모델의 금액·행동 권고가 검증 상태 표시 밖으로 새지 않게 한다."""
    if not text:
        return None
    pieces = re.split(r"(?<=[.!?])\s+|\n+", text)
    return " ".join(p for p in pieces if not _PRICE_CLAIM.search(p)).strip() or None


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).lower()


def _volumes(value: str) -> set[Decimal]:
    return {
        Decimal(n) * (1000 if unit in {"l", "리터"} else 1) for n, unit in _VOLUME.findall(value)
    }


def _editions(value: str) -> set[str]:
    return {
        re.sub(r"\s+", "", token)
        for pattern in (_EDITION, _VARIANT)
        for token in pattern.findall(value)
    }


def document_prices(
    query: str, title: str, excerpt: str, volume_ml: int | None
) -> tuple[Decimal, ...]:
    """본문과 제목의 조건을 한 문서 안에서 검증한다. 독립된 가격이 여러 개면 제외한다."""
    query = _normalize(query)
    title = _normalize(title)
    text = title + " " + _normalize(excerpt)
    if _CONDITIONAL.search(text):
        return ()
    requested = _volumes(query)
    if volume_ml is not None:
        requested.add(Decimal(volume_ml))
    volumes = _volumes(text)
    if len(volumes) > 1 or len(requested) > 1 or (requested and volumes != requested):
        return ()
    name = _VOLUME.sub(" ", query).strip()
    if not name or not matches_query(_PRICE.sub(" ", _VOLUME.sub(" ", title)), name):
        return ()
    # 질의에 없는 연산·빈티지·배치를 가격 근거로 오인하지 않는다.
    provided = _editions(_PRICE.sub(" ", _VOLUME.sub(" ", text)))
    expected = _editions(name)
    if any(e for e in provided - expected if not e.endswith("%")) or expected - provided:
        return ()
    if any(e.endswith("%") for e in expected) and provided != expected:
        return ()
    amounts = list(_PRICE.finditer(text))
    if len(amounts) != 1:
        return ()
    first, last, unit, prefix = amounts[0].groups()
    prices = {
        Decimal(number.replace(",", "")) * (10000 if unit else 1)
        for number in (first, last, prefix)
        if number
    }
    if not prices or min(prices) <= 0 or max(prices) > Decimal("999999999999"):
        return ()
    return tuple(sorted(prices))
