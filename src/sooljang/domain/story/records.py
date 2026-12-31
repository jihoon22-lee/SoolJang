"""이야기에 쓰는 기록과, 여러 규칙이 함께 쓰는 견줌."""

from __future__ import annotations

import datetime
import math
import uuid
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import accumulate
from statistics import fmean

from sooljang.domain.metrics import quantize_rating

#: 견줄 술이 이보다 적으면 말하지 않는다.
MIN_SAMPLE = 5
#: 우연으로 보기 어려운 차이. 표준오차의 몇 배인지로 잰다.
CLEAR = 2.0
#: 평점은 1점 단위라 흩어짐을 이보다 좁게 보지 않는다.
MIN_SPREAD = 0.5
#: 흩어짐을 믿으려면 필요한 자유도.
MIN_FREEDOM = 10
#: 좋아한 술로 보는 점수.
LIKED = 8
#: 비슷한 값으로 보는 폭. 이만큼 나누고 곱한 사이다.
SIMILAR_PRICE = 1.7
LIST_LIMIT = 30

type Path = tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StockBottle:
    """지금 가지고 있는 병 하나."""

    id: uuid.UUID
    is_open: bool = False
    opened_on: datetime.date | None = None
    remaining_ratio: float | None = None
    purchased_on: datetime.date | None = None


@dataclass(frozen=True, slots=True)
class Drink:
    """한 술에 대해 이미 알고 있는 것."""

    id: uuid.UUID
    name: str
    path: Path = ()
    cover_id: uuid.UUID | None = None
    abv: float | None = None
    rating: float | None = None
    #: 돈을 치른 구매만의 100ml 값과 한 병 값. 선물(0원)과 미기록은 넣지 않는다.
    unit_price: float | None = None
    bottle_price: float | None = None
    paid_total: Decimal = Decimal(0)
    left_value: Decimal = Decimal(0)
    finished: int = 0
    #: 맛 이름과 적은 문장. 아무것도 적지 않았으면 ``None``.
    tastes: Mapping[str, str] | None = None
    bottles: tuple[StockBottle, ...] = ()


@dataclass(frozen=True, slots=True)
class Pick:
    """고른 술과 고른 까닭."""

    drink: Drink
    reason: str
    bottle_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class Picks:
    """앞에서부터 보여 줄 술. ``total`` 은 다 보여 주지 못해도 전체 수다."""

    total: int = 0
    items: tuple[Pick, ...] = ()

    @classmethod
    def of(cls, found: Sequence[Pick]) -> Picks:
        return cls(len(found), tuple(found[:LIST_LIMIT]))


@dataclass(frozen=True, slots=True)
class Basis:
    """견준 대상."""

    name: str
    count: int
    mean: float

    def __str__(self) -> str:
        return f"비슷한 값의 {self.name} {self.count}종 평균 {points(self.mean)}"


def points(value: float) -> str:
    """7.25 → ``7.3점``, 8.0 → ``8점``. 다른 화면과 같은 반올림을 쓴다."""
    return f"{quantize_rating(Decimal(repr(value))).normalize():f}점"


def won(value: float | Decimal) -> str:
    return f"{value:,.0f}원"


def rating_of(drink: Drink) -> float:
    """평점이 없으면 0. 평점이 있는 술만 넘기거나, 높은 점수를 가릴 때만 쓴다."""
    return drink.rating if drink.rating is not None else 0.0


def mean_of(drinks: Iterable[Drink]) -> float:
    return fmean(map(rating_of, drinks))


def best_first(drink: Drink) -> tuple[float, str]:
    return -rating_of(drink), drink.name


def path_of(drink: Drink) -> Path:
    return drink.path


def root_of(drink: Drink) -> Path:
    return drink.path[:1]


def group_by(drinks: Iterable[Drink], key: Callable[[Drink], Path]) -> dict[Path, list[Drink]]:
    groups: dict[Path, list[Drink]] = defaultdict(list)
    for drink in drinks:
        groups[key(drink)].append(drink)
    return groups


def price_pairs(drinks: Iterable[Drink]) -> list[tuple[float, float]]:
    """(100ml 값, 평점)을 값 순으로 놓는다. 값을 모르는 술은 뺀다."""
    return sorted((d.unit_price, rating_of(d)) for d in drinks if d.unit_price)


def _spread(groups: Iterable[Sequence[Drink]]) -> float | None:
    """종류마다 평균을 뺀 평점의 표준편차. 종류를 가리지 않고 하나로 묶어 잰다."""
    squares, freedom = 0.0, 0
    for drinks in groups:
        center = mean_of(drinks)
        squares += sum((rating_of(d) - center) ** 2 for d in drinks)
        freedom += len(drinks) - 1
    return max(MIN_SPREAD, math.sqrt(squares / freedom)) if freedom >= MIN_FREEDOM else None


class _Ladder:
    """한 묶음의 평점을 값 순으로 쌓은 합. 술마다 다시 훑지 않고 평균을 구한다."""

    def __init__(self, drinks: Sequence[Drink]) -> None:
        self.count = len(drinks)
        self.total = sum(map(rating_of, drinks))
        pairs = price_pairs(drinks)
        self._prices = [price for price, _ in pairs]
        self._sums = [0.0, *accumulate(rating for _, rating in pairs)]

    def near(self, drink: Drink) -> tuple[int, float] | None:
        """값이 비슷한 다른 술의 수와 평균."""
        if not drink.unit_price:
            return None
        first = bisect_left(self._prices, drink.unit_price / SIMILAR_PRICE)
        last = bisect_right(self._prices, drink.unit_price * SIMILAR_PRICE)
        count, total = last - first, self._sums[last] - self._sums[first]
        if drink.rating is not None:  # 자기 자신은 견줄 대상이 아니다.
            count, total = count - 1, total - drink.rating
        return (count, total / count) if count >= MIN_SAMPLE else None


class Shelf:
    """규칙마다 다시 묶지 않도록 한 번만 나눠 둔 기록."""

    def __init__(
        self, drinks: Sequence[Drink], categories: Mapping[Path, uuid.UUID], today: datetime.date
    ) -> None:
        self.drinks = drinks
        self.categories = categories
        self.today = today
        self.rated = [d for d in drinks if d.rating is not None]
        by_type = group_by((d for d in self.rated if d.path), path_of)
        self.spread = _spread(by_type.values())
        # 하위 종류를 나눠 쓰는 주종에 바로 적은 술은 어떤 종류인지 알 수 없어 종류로 세지 않는다.
        self._vague = {path[:depth] for path in by_type for depth in range(1, len(path))}
        self.types = self.known_types(self.rated)
        under: dict[Path, list[Drink]] = defaultdict(list)
        for drink in self.rated:
            for depth in range(1, len(drink.path) + 1):
                under[drink.path[:depth]].append(drink)
        self._ladders = {path: _Ladder(found) for path, found in under.items()}

    def known_types(self, drinks: Iterable[Drink]) -> dict[Path, list[Drink]]:
        """말할 만큼 모인 종류만 나눈다."""
        return {
            path: found
            for path, found in group_by(drinks, path_of).items()
            if path and path not in self._vague and len(found) >= MIN_SAMPLE
        }

    def gap(self, some: Sequence[Drink], everyone: Sequence[Drink]) -> tuple[float, float] | None:
        """``some`` 과 나머지의 평균 차이, 나머지의 평균. 우연으로 볼 만하면 ``None``."""
        rest = len(everyone) - len(some)
        if self.spread is None or min(len(some), rest) < MIN_SAMPLE:
            return None
        other = (sum(map(rating_of, everyone)) - sum(map(rating_of, some))) / rest
        gap = mean_of(some) - other
        error = self.spread * math.sqrt(1 / len(some) + 1 / rest)
        return (gap, other) if abs(gap) >= CLEAR * error else None

    def basis(self, drink: Drink) -> Basis | None:
        """같은 종류에서, 모자라면 한 단계 위에서 비슷한 값의 술을 찾는다."""
        for path in (drink.path, drink.path[:-1]):
            ladder = self._ladders.get(path)
            if ladder and (found := ladder.near(drink)):
                return Basis(path[-1], *found)
        return None

    def beyond_type(self, drink: Drink) -> float | None:
        """같은 종류의 다른 술보다 얼마나 더 줬는지. 모자라면 위 단계와 견준다."""
        for depth in range(len(drink.path), 0, -1):
            ladder = self._ladders[drink.path[:depth]]
            if ladder.count > MIN_SAMPLE:
                own = rating_of(drink)
                return own - (ladder.total - own) / (ladder.count - 1)
        return None
