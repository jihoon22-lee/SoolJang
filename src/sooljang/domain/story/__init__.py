"""적어 둔 기록에서 할 말을 고른다. 견줄 기록이 적으면 말하지 않는다.

평점·산 값·글·병이라는 이미 있는 사실을 서로 견줄 뿐이고, 까닭이나 음용 기한을 단정하지
않는다(D246). 저장하지 않고 볼 때마다 계산한다. 가격 비교에는 돈을 치른 구매만 쓴다.
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sooljang.domain.story.money import (
    Spending,
    rebuy_picks,
    same_money,
    spending_by_category,
    worth_picks,
)
from sooljang.domain.story.now import NowGroup, now_groups
from sooljang.domain.story.records import (
    LIKED,
    Drink,
    Path,
    Pick,
    Picks,
    Shelf,
    StockBottle,
    mean_of,
    rating_of,
)
from sooljang.domain.story.taste import (
    PriceTaste,
    TypeTaste,
    WordTaste,
    price_tastes,
    taste_sentences,
    type_tastes,
    word_tastes,
)

__all__ = ["Drink", "Path", "Pick", "Picks", "StockBottle", "Story", "tell_story"]


@dataclass(frozen=True, slots=True)
class Story:
    rated_count: int
    liked_count: int
    mean: float | None
    #: 이어서 읽는 문장들. 말할 만한 것이 없으면 비어 있다.
    taste: tuple[str, ...]
    types: tuple[TypeTaste, ...]
    words: tuple[WordTaste, ...]
    prices: tuple[PriceTaste, ...]
    #: 비슷한 값의 술과 견줄 수 있었던 술의 수.
    compared_count: int
    worth: Picks
    unworth: Picks
    rebuy: Picks
    same_money: tuple[str, ...]
    now: tuple[NowGroup, ...]
    spending: tuple[Spending, ...]
    spending_note: str | None


def tell_story(
    drinks: Sequence[Drink], *, categories: Mapping[Path, uuid.UUID], today: datetime.date
) -> Story:
    """기록 전체에서 취향·돈값·지금 마실 술을 고른다."""
    shelf = Shelf(drinks, categories, today)
    types, words, prices = type_tastes(shelf), word_tastes(shelf), price_tastes(shelf)
    compared, worth, unworth = worth_picks(shelf)
    spending, spending_note = spending_by_category(shelf)
    return Story(
        rated_count=len(shelf.rated),
        liked_count=sum(rating_of(d) >= LIKED for d in shelf.rated),
        mean=mean_of(shelf.rated) if shelf.rated else None,
        taste=taste_sentences(types, words, prices),
        types=types,
        words=words,
        prices=prices,
        compared_count=compared,
        worth=worth,
        unworth=unworth,
        rebuy=rebuy_picks(drinks),
        same_money=same_money(shelf),
        now=now_groups(shelf),
        spending=spending,
        spending_note=spending_note,
    )
