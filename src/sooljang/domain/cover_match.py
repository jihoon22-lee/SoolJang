"""술과 인터넷 이미지를 잇는 순수 규칙. 검색어, 후보 순위, 확실함을 계산한다.

검색 결과의 절반쯤은 다른 술이다. 이름이 붙은 페이지를 앞에 두고, 사용자에게 묻지 않고 쓸 때는
AI 판단과 출처의 이름·숫자가 함께 맞는지 본다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote, urlsplit

from sooljang.domain.search import normalize_search_text

#: 검색 제공자가 받는 검색어 길이.
QUERY_LIMIT = 300
#: 한 페이지에서 쓰는 이미지 수. 첫 장이 아닌 이미지는 관련 상품 사진일 때가 많다.
PER_PAGE = 3
#: 이름의 이 비율 이상이 출처에 있어야 확실하다고 본다.
CERTAIN_OVERLAP = 0.6
_FURNITURE = re.compile(
    r"logo|icon|sprite|banner|blank|placeholder|avatar|btn|button|spinner|loading|flag|payment"
    r"|\.(?:svg|gif)$",
    re.I,
)
_KOREAN = re.compile("[가-힣]")


def is_korean(text: str) -> bool:
    return _KOREAN.search(text) is not None


@dataclass(frozen=True, slots=True)
class Drink:
    """이미지를 찾을 때 밖으로 보낼 수 있는 제품 정보의 전부."""

    name: str
    other_names: tuple[str, ...] = ()
    #: 주종 경로. 예: `위스키 > 싱글몰트`
    kind: str = ""
    vintage: int | None = None

    @property
    def names(self) -> tuple[str, ...]:
        return (self.name, *self.other_names)

    @property
    def other_script(self) -> str | None:
        """등록해 둔 이름 가운데 다른 문자로 쓴 것. 한글과 로마자는 서로 다른 페이지를 찾는다."""
        korean = is_korean(self.name)
        return next((name for name in self.other_names if is_korean(name) != korean), None)


@dataclass(frozen=True, slots=True)
class FoundImage:
    """검색에서 나온 이미지 주소와 그 이미지가 실린 페이지."""

    image_url: str
    page_url: str
    title: str


@dataclass(frozen=True, slots=True)
class Reading:
    """AI 가 사진 한 장에서 읽은 것."""

    same: Literal["yes", "unsure", "no"]
    #: 라벨에 적힌 연도.
    year: int | None
    #: 병이나 캔 하나가 온전히 보이는지.
    whole: bool


def search_query(drink: Drink, name: str) -> str:
    korean = is_korean(name)
    name = re.sub(r"(\d+)\s*y\b", r"\1년" if korean else r"\1 years", name)
    year = str(drink.vintage or "")
    words = [name] if year in name else [name, year]
    if korean:
        path = [part.strip() for part in drink.kind.split(">")]
        words += [*reversed(path[:1] + path[1:][-1:]), "병 제품 사진"]
    else:
        words.append("bottle product photo")
    text = " ".join(" ".join(words).split())
    return text if len(text) <= QUERY_LIMIT else name[:QUERY_LIMIT].strip()


def _words(text: str) -> set[str]:
    """영문 낱말과 숫자, 한글은 두 글자씩. 띄어쓰기와 조사가 달라도 겹치는 만큼 센다."""
    text = normalize_search_text(text)
    words = set(re.findall(r"[a-z]{2,}|\d+", text))
    for run in re.findall(r"[가-힣]+", text):
        words |= {run[i : i + 2] for i in range(max(1, len(run) - 1))}
    return words


def _evidence(image: FoundImage) -> set[str]:
    address = urlsplit(image.page_url)
    return _words(f"{image.title} {unquote(address.path)} {unquote(address.query)}")


def _overlap(drink: Drink, evidence: set[str]) -> float:
    wanted = [words for name in drink.names if (words := _words(name))]
    return max((len(words & evidence) / len(words) for words in wanted), default=0.0)


def rank(drink: Drink, images: Iterable[FoundImage], *, limit: int) -> list[FoundImage]:
    """이름과 빈티지가 출처에 많이 나올수록 앞에 둔다. 사이트 장식과 같은 이미지는 뺀다."""
    pages: Counter[str] = Counter()
    scored: list[tuple[float, FoundImage]] = []
    for image in images:
        evidence = _evidence(image)
        score = _overlap(drink, evidence)
        if drink.vintage is not None and str(drink.vintage) in evidence:
            score += 0.35
        # 같은 페이지의 뒤쪽 이미지는 다른 상품일 가능성이 크다.
        scored.append((score - 0.25 * pages[image.page_url], image))
        pages[image.page_url] += 1
    kept: list[FoundImage] = []
    seen: set[str] = set()
    used: Counter[str] = Counter()
    for _, image in sorted(scored, key=lambda item: -item[0]):
        if len(kept) == limit:
            break
        if (
            image.image_url in seen
            or used[image.page_url] >= PER_PAGE
            or _FURNITURE.search(urlsplit(image.image_url).path)
        ):
            continue
        seen.add(image.image_url)
        used[image.page_url] += 1
        kept.append(image)
    return kept


def is_shown(drink: Drink, reading: Reading, image: FoundImage) -> bool:
    """이 술의 이름을 쓴 페이지에 정말 이 술의 사진이 있는지."""
    evidence = _evidence(image)
    return reading.same == "yes" and any(_named(name, evidence) for name in drink.names)


def is_certain(drink: Drink, reading: Reading, image: FoundImage) -> bool:
    """사용자에게 묻지 않고 대표 이미지로 써도 되는지."""
    if not reading.whole or not is_shown(drink, reading, image):
        return False
    return drink.vintage in (None, reading.year) or (
        reading.year is None and str(drink.vintage) in _evidence(image)
    )


def _named(name: str, evidence: set[str]) -> bool:
    """출처가 이 이름을 말하는지. 숙성 연수·배치 같은 숫자는 하나도 빠지면 안 된다."""
    words = _words(name)
    numbers = {word for word in words if word.isdigit()}
    return (
        bool(words)
        and numbers <= evidence
        and len(words & evidence) >= CERTAIN_OVERLAP * len(words)
    )
