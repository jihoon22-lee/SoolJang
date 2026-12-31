"""내 취향: 종류·맛·값에 따라 점수가 어떻게 갈렸는지."""

from __future__ import annotations

import math
import uuid
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from statistics import fmean
from typing import Literal

from sooljang.domain.story.records import (
    MIN_FREEDOM,
    MIN_SAMPLE,
    MIN_SPREAD,
    Drink,
    Path,
    Pick,
    Shelf,
    best_first,
    group_by,
    mean_of,
    path_of,
    price_pairs,
    rating_of,
    root_of,
    stand_out,
)

#: 한 종류에서 유독 자주 적은 맛으로 보는 최소 횟수와 몫의 차이.
OWN_WORD_COUNT = 3
OWN_WORD_GAP = 0.15
#: 값에 따른 기울기가 우연으로 보기 어려운 정도. 표준오차의 몇 배인지로 잰다.
CLEAR = 2.0
#: 값과 점수는 한 주종에서 이만큼 견줄 수 있고 값이 이만큼 벌어졌을 때만 본다.
PRICE_SAMPLE = 20
PRICE_RANGE = 2.0
#: 같은 종류에서 값이 두 배여도, 표의 가장 싼 칸과 비싼 칸 사이에서도 점수가 이만큼 오르지 않으면
#: 값을 더 줘도 점수가 높지 않았다고 본다.
SMALL_GAIN = 0.5


@dataclass(frozen=True, slots=True)
class TypeTaste:
    """한 종류에 준 점수."""

    name: str
    path: Path
    category_id: uuid.UUID | None
    count: int
    mean: float
    #: 0~10점을 준 술의 수.
    scores: tuple[int, ...]
    stance: Literal["high", "low", "even"]
    #: 다른 종류보다 유독 자주 적은 맛.
    words: tuple[str, ...]
    favorites: tuple[Drink, ...]


@dataclass(frozen=True, slots=True)
class WordTaste:
    """같은 종류의 다른 술과 점수가 갈린 맛."""

    word: str
    count: int
    #: 같은 종류의 다른 술과의 평균 차이.
    gap: float
    picks: tuple[Pick, ...]


@dataclass(frozen=True, slots=True)
class PriceStep:
    """값으로 나눈 한 칸. 100ml 값이며 끝이 열려 있으면 ``None``."""

    low: float | None
    high: float | None
    count: int
    mean: float


@dataclass(frozen=True, slots=True)
class PriceTaste:
    """한 주종에서 값과 점수의 관계."""

    name: str
    path: Path
    category_id: uuid.UUID | None
    verdict: Literal["rises", "flat", "by_type"]
    sentence: str
    steps: tuple[PriceStep, ...]


def _own_words(shelf: Shelf) -> dict[Path, tuple[str, ...]]:
    """종류마다 다른 종류보다 유독 자주 적은 맛."""
    noted = [d for d in shelf.drinks if d.tastes is not None]
    everywhere = Counter(word for d in noted for word in d.tastes or ())
    found = {}
    for path, drinks in shelf.known_types(noted).items():
        here = Counter(word for d in drinks for word in d.tastes or ())
        extra = {
            word: count / len(drinks) - everywhere[word] / len(noted)
            for word, count in here.items()
            if count >= OWN_WORD_COUNT
        }
        words: dict[str, str] = {}
        for _, word in sorted((-gap, word) for word, gap in extra.items() if gap >= OWN_WORD_GAP):
            # "탄산"과 "약한 탄산"처럼 엇갈리는 말은 더 두드러진 하나만 든다.
            words.setdefault(word.removeprefix("약한 "), word)
        found[path] = tuple(words.values())[:3]
    return found


def type_tastes(shelf: Shelf) -> tuple[TypeTaste, ...]:
    words = _own_words(shelf)
    gaps = {path: shelf.gap([(drinks, shelf.rated)]) for path, drinks in shelf.types.items()}
    clear = stand_out({path: gap for path, gap in gaps.items() if gap})
    found = []
    for path, drinks in shelf.types.items():
        gap = clear[path].size if path in clear else 0.0
        scores = Counter(math.floor(rating_of(d) + 0.5) for d in drinks)
        found.append(
            TypeTaste(
                name=shelf.name_of(path),
                path=path,
                category_id=shelf.categories.get(path),
                count=len(drinks),
                mean=mean_of(drinks),
                scores=tuple(scores[score] for score in range(11)),
                stance="even" if abs(gap) < MIN_SPREAD else "high" if gap > 0 else "low",
                words=words.get(path, ()),
                favorites=tuple(sorted(drinks, key=best_first)[:3]),
            )
        )
    return tuple(sorted(found, key=lambda t: (-t.mean, t.name)))


def word_tastes(shelf: Shelf) -> tuple[WordTaste, ...]:
    """맛에 따라 점수가 갈렸는지 본다.

    좋아하는 종류에 자주 적는 맛이라고 그 맛을 좋아하는 것은 아니다. 글을 적은 술만 두고, 같은
    종류 안에서 그 맛을 적은 술과 적지 않은 술을 견준다.
    """
    noted = shelf.by_type(d for d in shelf.rated if d.tastes is not None)
    by_word: dict[str, dict[Path, list[Drink]]] = defaultdict(lambda: defaultdict(list))
    for path, drinks in noted.items():
        for drink in drinks:
            for word in drink.tastes or ():
                by_word[word][path].append(drink)
    # 종류 전체가 적은 맛은 견줄 술이 없다.
    compared = {
        word: [(some, noted[path]) for path, some in groups.items() if some != noted[path]]
        for word, groups in by_word.items()
    }
    gaps = {word: shelf.gap(pairs) for word, pairs in compared.items()}
    found = []
    for word, gap in stand_out({word: gap for word, gap in gaps.items() if gap}).items():
        drinks = [drink for some, _ in compared[word] for drink in some]
        ranked = sorted(drinks, key=best_first, reverse=gap.size < 0)
        picks = tuple(Pick(d, (d.tastes or {}).get(word, "")) for d in ranked[:MIN_SAMPLE])
        found.append(WordTaste(word, len(drinks), gap.size, picks))
    return tuple(sorted(found, key=lambda w: (-w.gap, w.word)))


@dataclass(frozen=True, slots=True)
class _Slope:
    """값이 두 배일 때 점수가 얼마나 달랐는지."""

    count: int
    change: float
    error: float

    @property
    def rises(self) -> bool:
        return self.change > CLEAR * self.error

    @property
    def unclear(self) -> bool:
        return abs(self.change) <= CLEAR * self.error

    @property
    def most(self) -> float:
        return self.change + CLEAR * self.error


def _slope(groups: Iterable[Sequence[tuple[float, float]]]) -> _Slope | None:
    """묶음마다 평균을 뺀 (값, 평점)에 직선 하나를 맞춘다."""
    xs: list[float] = []
    ys: list[float] = []
    kinds = 0
    for pairs in groups:
        if len(pairs) >= MIN_SAMPLE:
            kinds += 1
            center = fmean(math.log2(price) for price, _ in pairs)
            middle = fmean(rating for _, rating in pairs)
            xs += [math.log2(price) - center for price, _ in pairs]
            ys += [rating - middle for _, rating in pairs]
    width, freedom = sum(x * x for x in xs), len(xs) - kinds - 1
    if width <= 0 or freedom < MIN_FREEDOM:
        return None
    change = sum(x * y for x, y in zip(xs, ys, strict=True)) / width
    noise = sum((y - change * x) ** 2 for x, y in zip(xs, ys, strict=True)) / freedom
    return _Slope(len(xs), change, max(MIN_SPREAD, math.sqrt(noise)) / math.sqrt(width))


def _round_limit(last: float, following: float) -> float:
    """두 칸 사이에서 가장 어림한 값. 어느 술도 칸을 옮기지 않는다."""
    for unit in (100_000, 50_000, 10_000, 5_000, 1_000, 500, 100, 50, 10):
        limit = float(math.ceil(last / unit) * unit)
        if limit < following:
            return limit
    return last


def _price_steps(pairs: Sequence[tuple[float, float]]) -> tuple[PriceStep, ...]:
    """값 순으로 세 칸, 모자라면 두 칸. 같은 값은 한 칸에 둔다."""
    prices = [price for price, _ in pairs]
    for parts in (3, 2):
        cuts = [prices[len(prices) * part // parts - 1] for part in range(1, parts)]
        edges = [0, *(bisect_right(prices, cut) for cut in cuts), len(prices)]
        if all(end - start >= MIN_SAMPLE for start, end in pairwise(edges)):
            limits = [_round_limit(prices[edge - 1], prices[edge]) for edge in edges[1:-1]]
            return tuple(
                PriceStep(low, high, end - start, fmean(rating for _, rating in pairs[start:end]))
                for (low, high), (start, end) in zip(
                    pairwise([None, *limits, None]), pairwise(edges), strict=True
                )
            )
    return ()


def price_tastes(shelf: Shelf) -> tuple[PriceTaste, ...]:
    """비싼 술에 점수를 더 줬는지 주종마다 본다.

    비싼 종류를 좋아하는 것과 비싼 병을 좋아하는 것은 다르다. 종류의 평균을 뺀 기울기로 가린다.
    """
    found = []
    for root, drinks in group_by((d for d in shelf.rated if d.path), root_of).items():
        pairs = price_pairs(drinks)
        inside = _slope(map(price_pairs, group_by(drinks, path_of).values()))
        overall = _slope([pairs])
        if inside is None or overall is None or inside.count < PRICE_SAMPLE:
            continue
        steps = _price_steps(pairs)
        if not steps or pairs[len(pairs) * 9 // 10][0] < pairs[len(pairs) // 10][0] * PRICE_RANGE:
            continue
        climb = steps[-1].mean - steps[0].mean
        climbs = overall.rises and climb >= 1
        verdict: Literal["rises", "flat", "by_type"]
        if climbs and inside.rises:
            verdict, said = "rises", "비쌀수록 점수가 높았습니다."
        elif climbs and inside.unclear:
            verdict = "by_type"
            said = "비싼 술의 점수가 높았지만, 같은 종류끼리 견주면 차이가 뚜렷하지 않습니다."
        elif overall.rises or inside.rises:
            continue
        elif max(inside.most, climb) < SMALL_GAIN:
            verdict, said = "flat", "값을 더 줘도 점수가 높지 않았습니다."
        else:
            continue
        name = root[0]
        category_id = shelf.categories.get(root)
        found.append(PriceTaste(name, root, category_id, verdict, f"{name}에서는 {said}", steps))
    order = ("rises", "flat", "by_type")
    return tuple(sorted(found, key=lambda p: (order.index(p.verdict), p.name)))


def taste_sentences(
    types: Sequence[TypeTaste], words: Sequence[WordTaste], prices: Sequence[PriceTaste]
) -> tuple[str, ...]:
    """근거가 있는 말만 이어 쓴다. 한 자리에 이름은 셋까지만 든다."""
    said = []
    liked = ", ".join([t.name for t in types if t.stance == "high"][:3])
    harsh = ", ".join([t.name for t in reversed(types) if t.stance == "low"][:3])
    if liked and harsh:
        said.append(f"{liked}에 점수를 후하게 주고, {harsh}에는 박하게 줬습니다.")
    elif liked:
        said.append(f"{liked}에 점수를 후하게 줬습니다.")
    elif harsh:
        said.append(f"{harsh}에는 점수를 박하게 줬습니다.")
    elif len(types) > 1:
        said.append("어느 종류에 점수를 더 주는지는 아직 뚜렷하지 않습니다.")

    more = ", ".join([w.word for w in words if w.gap > 0][:3])
    less = ", ".join([w.word for w in reversed(words) if w.gap < 0][:3])
    sides = [f"{side} 준 맛은 {names}" for side, names in (("더", more), ("덜", less)) if names]
    if sides:
        said.append(f"같은 종류의 다른 술보다 점수를 {'이고, '.join(sides)}입니다.")

    rising = ", ".join(p.name for p in prices if p.verdict == "rises")
    flat = ", ".join(p.name for p in prices if p.verdict == "flat")
    level = f"{flat}에서는 값을 더 줘도 점수가 높지 않았습니다."
    if rising:
        ending = f"고, {level}" if flat else "습니다."
        said.append(f"{rising}에서는 비쌀수록 점수가 높았{ending}")
    elif flat:
        said.append(level)
    return tuple(said)
