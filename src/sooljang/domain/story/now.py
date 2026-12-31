"""지금 마시면 좋은 술: 가진 병에서 고른다."""

from __future__ import annotations

import datetime
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sooljang.domain.flavor_taxonomy import opened_shelf_life_advice, resolve_flavor_group
from sooljang.domain.story.records import (
    LIKED,
    Drink,
    Pick,
    Picks,
    Shelf,
    StockBottle,
    best_first,
    rating_of,
    won,
)

#: 많이 남은 맥주로 보는 병수.
MANY_BEERS = 6

#: (묶음 안의 순서, 고른 술). 규칙에 맞지 않으면 ``None``.
type _Chosen = tuple[tuple[Any, ...], Pick] | None


@dataclass(frozen=True, slots=True)
class NowGroup:
    """같은 까닭으로 고른 술들."""

    key: str
    title: str
    note: str | None
    picks: Picks


def _to_pour(drink: Drink) -> StockBottle:
    """열어 둔 병을 먼저, 그다음 오래된 병을 고른다. 날짜를 모르는 병은 뒤로 둔다."""

    def order(bottle: StockBottle) -> tuple[bool, bool, datetime.date, str]:
        day = bottle.opened_on if bottle.is_open else bottle.purchased_on
        return not bottle.is_open, day is None, day or datetime.date.max, str(bottle.id)

    return min(drink.bottles, key=order)


def _spoken(day: datetime.date, today: datetime.date) -> str:
    """``4월 25일``. 해가 다르면 ``2025년 4월 25일``."""
    year = "" if day.year == today.year else f"{day.year}년 "
    return f"{year}{day.month}월 {day.day}일"


def _closed(drink: Drink) -> int:
    return sum(not bottle.is_open for bottle in drink.bottles)


def _soon(shelf: Shelf, drink: Drink) -> _Chosen:
    """연 날을 아는 병. 홈의 "먼저 마시면 좋은 병"과 같은 참고 기준을 쓴다."""
    found = []
    for bottle in drink.bottles:
        days = (shelf.today - bottle.opened_on).days if bottle.opened_on else 0
        advice = opened_shelf_life_advice(
            category_path=drink.path,
            days_open=days if bottle.is_open and bottle.opened_on else None,
            remaining_ratio=bottle.remaining_ratio,
            abv=drink.abv,
        )
        if advice and advice.level != "fresh":
            order = (advice.level != "drink_soon", -days, drink.name)
            found.append((order, Pick(drink, advice.label, bottle.id)))
    return min(found, key=lambda chosen: chosen[0]) if found else None


def _open_liked(shelf: Shelf, drink: Drink) -> _Chosen:
    bottle = _to_pour(drink)
    if not bottle.is_open or rating_of(drink) < LIKED:
        return None
    days = (shelf.today - bottle.opened_on).days if bottle.opened_on else -1
    reason = f"개봉 {days}일" if days > 0 else "오늘 개봉" if days == 0 else "열어 둔 병"
    return best_first(drink), Pick(drink, reason, bottle.id)


def _unrated(shelf: Shelf, drink: Drink) -> _Chosen:
    """점수가 없는 술. 한 병뿐인 새 술은 아껴 둔 것일 수 있어 권하지 않는다."""
    if drink.rating is not None or (_closed(drink) == len(drink.bottles) == 1):
        return None
    basis = shelf.basis(drink)
    count = f"{len(drink.bottles)}병"
    order = (-basis.mean if basis else 0.0, -len(drink.bottles), drink.name)
    reason = f"{count} · {basis}" if basis else count
    return order, Pick(drink, reason, _to_pour(drink).id)


def _stocked(_shelf: Shelf, drink: Drink) -> _Chosen:
    count = _closed(drink)
    if count < 2 or rating_of(drink) < LIKED:
        return None
    order = (-rating_of(drink), -count, drink.name)
    return order, Pick(drink, f"{count}병", _to_pour(drink).id)


def _many_beers(shelf: Shelf, drink: Drink) -> _Chosen:
    count, bottle = _closed(drink), _to_pour(drink)
    if count < MANY_BEERS or resolve_flavor_group(drink.path) != "beer":
        return None
    day = bottle.purchased_on
    since = f" · {_spoken(day, shelf.today)}에 산 병부터" if day else ""
    return (-count, drink.name), Pick(drink, f"{count}병{since}", bottle.id)


def _unrated_note(shelf: Shelf) -> str:
    waiting = [d for d in shelf.drinks if d.bottles and d.rating is None]
    costs = [cost for d in waiting if (cost := d.left_cost) is not None]
    known = "" if len(costs) == len(waiting) else f"값을 적은 {len(costs)}종의 "
    value = f"({known}산 값 {won(sum(costs, Decimal(0)))})" if costs else ""
    return f"점수가 없는 보유 술 {len(waiting)}종{value} 가운데 두 병 이상 있거나 열어 둔 술입니다."


def _beer_note(shelf: Shelf) -> str:
    days = [
        bottle.purchased_on
        for drink in shelf.drinks
        if resolve_flavor_group(drink.path) == "beer"
        for bottle in drink.bottles
        if not bottle.is_open
    ]
    known = [day for day in days if day]
    if not known:
        return f"안 딴 맥주는 모두 {len(days)}병입니다."
    first = _spoken(min(known), shelf.today)
    return (
        f"안 딴 맥주는 모두 {len(days)}병입니다. "
        f"산 날을 아는 {len(known)}병은 {first}부터 산 것입니다."
    )


_RULES = (
    ("soon", "먼저 비울 술", _soon, None),
    ("open", "열어 둔 좋아하는 술", _open_liked, None),
    ("unrated", "아직 점수를 남기지 않은 술", _unrated, _unrated_note),
    ("stocked", "좋아하는데 여러 병 남은 술", _stocked, None),
    ("beer", "많이 남은 맥주", _many_beers, _beer_note),
)


def now_groups(shelf: Shelf) -> tuple[NowGroup, ...]:
    """한 술은 먼저 맞은 묶음에만 나온다."""
    found: dict[str, list[tuple[tuple[Any, ...], Pick]]] = defaultdict(list)
    for drink in shelf.drinks:
        if drink.bottles:
            for key, _, choose, _ in _RULES:
                if chosen := choose(shelf, drink):
                    found[key].append(chosen)
                    break
    return tuple(
        NowGroup(
            key,
            title,
            note(shelf) if note else None,
            Picks.of([pick for _, pick in sorted(found[key], key=lambda chosen: chosen[0])]),
        )
        for key, title, _, note in _RULES
        if key in found
    )
