"""이야기 규칙 테스트에 쓰는 짧은 기록 만들기."""

import datetime
import uuid
from collections.abc import Sequence
from typing import Any

from sooljang.domain.story import Drink, StockBottle, Story, tell_story

TODAY = datetime.date(2026, 6, 15)


def drink(name: str, *path: str, **known: Any) -> Drink:
    return Drink(uuid.uuid5(uuid.NAMESPACE_OID, name), name, path, **known)


def drinks(ratings: Sequence[float | None], *path: str, **known: Any) -> list[Drink]:
    """한 종류에 평점만 다른 술들."""
    return [
        drink(f"{path[-1] if path else '무제'} {i:02d}", *path, rating=rating, **known)
        for i, rating in enumerate(ratings)
    ]


def bottle(number: int, **known: Any) -> StockBottle:
    return StockBottle(uuid.UUID(int=number), **known)


def story(*records: Drink | Sequence[Drink]) -> Story:
    flat = [d for record in records for d in ([record] if isinstance(record, Drink) else record)]
    return tell_story(flat, categories={}, today=TODAY)
