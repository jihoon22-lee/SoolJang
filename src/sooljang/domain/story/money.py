"""돈값: 비슷한 값끼리 견준 술과 종류, 다시 살 만한 술, 쓴 돈과 남은 술."""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

from sooljang.domain.story.records import (
    LIKED,
    Drink,
    Gap,
    Path,
    Pick,
    Picks,
    Shelf,
    best_first,
    group_by,
    mean_of,
    points,
    rating_of,
    root_of,
    stand_out,
    won,
)

#: 돈값을 이야기할 만한 점수 차이와, 돈값을 했다고 말할 최소 점수.
WORTH_GAP = 1.5
WORTH_RATING = 7
#: 한 병 값이 비슷한 술끼리 묶는 경계(원)와, 그 안에서 말할 만한 종류의 점수 차이.
BANDS = (0, 5_000, 15_000, 30_000, 60_000, 100_000, 200_000, math.inf)
BAND_GAP = 1.0
#: 지출에서 따로 보여 줄 주종의 최소 몫과, 남은 몫을 견줘 말할 만한 차이.
SMALL_SHARE = Decimal("0.03")
LEFT_GAP = Decimal("0.3")
UNCATEGORIZED = "주종 미지정"


@dataclass(frozen=True, slots=True)
class Spending:
    """한 주종에 쓴 돈과 아직 남은 병의 산 값."""

    name: str
    path: Path
    category_id: uuid.UUID | None
    paid: Decimal
    left: Decimal

    @property
    def left_share(self) -> Decimal:
        return self.left / self.paid


def worth_picks(shelf: Shelf) -> tuple[int, Picks, Picks]:
    """비슷한 값의 술보다 점수가 높았던 술과 낮았던 술. 앞의 수는 견줄 수 있었던 술이다."""
    compared = [
        (rating_of(d) - basis.mean, d, Pick(d, str(basis)))
        for d in shelf.rated
        if (basis := shelf.basis(d))
    ]
    compared.sort(key=lambda found: (-found[0], *best_first(found[1])))
    good = [p for gap, d, p in compared if gap >= WORTH_GAP and rating_of(d) >= WORTH_RATING]
    poor = [p for gap, _, p in reversed(compared) if gap <= -WORTH_GAP]
    return len(compared), Picks.of(good), Picks.of(poor)


def _short(value: float) -> str:
    """15000 → ``1만 5천``."""
    man, rest = divmod(int(value), 10_000)
    parts = [f"{man}만" if man else "", f"{rest // 1000}천" if rest else ""]
    return " ".join(filter(None, parts))


def _band_name(low: float, high: float) -> str:
    if not low:
        return f"한 병 {_short(high)} 원 아래"
    if math.isinf(high):
        return f"한 병 {_short(low)} 원 이상"
    return f"한 병 {_short(low)}~{_short(high)} 원"


def same_money(shelf: Shelf) -> tuple[str, ...]:
    """한 병 값이 비슷한 술 가운데 유독 점수가 높거나 낮았던 종류."""
    gaps: dict[tuple[float, float, Path], Gap] = {}
    means: dict[tuple[float, float, Path], float] = {}
    for low, high in pairwise(BANDS):
        band = [d for d in shelf.rated if d.bottle_price and low <= d.bottle_price < high]
        for path, drinks in shelf.known_types(band).items():
            if gap := shelf.gap([(drinks, band)]):
                gaps[low, high, path], means[low, high, path] = gap, mean_of(drinks)
    clear = {key: gap for key, gap in stand_out(gaps).items() if abs(gap.size) >= BAND_GAP}
    said = []
    for low, high in pairwise(BANDS):
        here = [
            (gap.size, shelf.name_of(key[-1]), points(means[key]), points(means[key] - gap.size))
            for key, gap in clear.items()
            if key[:2] == (low, high)
        ]
        best = max((g for g in here if g[0] > 0), default=None)
        worst = min((g for g in here if g[0] < 0), default=None)
        where = _band_name(low, high)
        if best and worst:
            said.append(
                f"{where}이면 {best[1]} 평균이 {best[2]}으로 높았고, "
                f"{worst[1]} 평균은 {worst[2]}이었습니다."
            )
        elif only := best or worst:
            _, name, mean, other = only
            said.append(
                f"{where}이면 {name} 평균이 {mean}으로, "
                f"같은 값의 다른 술 {other}보다 {'높' if best else '낮'}았습니다."
            )
    return tuple(said)


def rebuy_picks(drinks: Iterable[Drink]) -> Picks:
    """좋아했고 다 마셔서 지금은 없는 술."""
    found = [d for d in drinks if rating_of(d) >= LIKED and d.finished and not d.bottles]
    found.sort(key=lambda d: (-rating_of(d), -d.finished, d.name))
    return Picks.of(
        [
            Pick(
                d,
                f"{d.finished}병 마심"
                + (f" · 한 병 {won(d.bottle_price)}" if d.bottle_price else ""),
            )
            for d in found
        ]
    )


def spending_by_category(shelf: Shelf) -> tuple[tuple[Spending, ...], str | None]:
    """주종마다 쓴 돈과 남은 병의 산 값. 몫이 작은 주종은 하나로 묶는다."""
    rows = []
    for root, drinks in group_by(shelf.drinks, root_of).items():
        paid = sum((d.paid_total for d in drinks), Decimal(0))
        left = sum((d.left_cost or Decimal(0) for d in drinks), Decimal(0))
        if paid > 0:
            name = root[0] if root else UNCATEGORIZED
            rows.append(Spending(name, root, shelf.categories.get(root), paid, left))
    rows.sort(key=lambda row: (-row.paid, row.name))
    total = sum((row.paid for row in rows), Decimal(0))
    small = [row for row in rows if row.paid < total * SMALL_SHARE]
    if len(small) > 1:
        paid = sum((row.paid for row in small), Decimal(0))
        left = sum((row.left for row in small), Decimal(0))
        rows = [row for row in rows if row not in small]
        rows.append(Spending("기타", (), None, paid, left))
    note = None
    if named := [row for row in rows if row.path]:
        most = max(named, key=lambda row: row.left_share)
        least = min(named, key=lambda row: row.left_share)
        if most.left_share - least.left_share >= LEFT_GAP:
            note = (
                f"가장 많이 남은 주종은 {most.name}({most.left_share:.0%}), "
                f"가장 적게 남은 주종은 {least.name}({least.left_share:.0%})입니다."
            )
    return tuple(rows), note
