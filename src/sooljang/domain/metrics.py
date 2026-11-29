"""파생 지표 계산 (v2.0).

v2.0 핵심 규칙:
1. NULL 은 가격 미기록이다(평균·100ml당 가격 모수에서 제외). 0원만 명시적 무료/선물로 합산.
2. 기본 `price_per_100ml`·가성비는 실구매가 기준이다. 정가 기준은 `price_per_100ml_list` 로 제공.
3. 대표 평점(`effective_rating`)은 수동 총평(`personal_rating`)이 있으면 그 값을,
   없으면 시음 세션 평균을 사용한다(10점 만점).
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

MONEY_QUANT = Decimal("0.01")
RATIO_QUANT = Decimal("0.0001")
RATING_QUANT = Decimal("0.1")
ML_PER_UNIT = Decimal(100)


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def krw_from_foreign(foreign_amount: Decimal, fx_rate: Decimal) -> Decimal:
    """외화 단가와 환율로 원화 금액을 환산한다."""
    return quantize_money(foreign_amount * fx_rate)


def quantize_ratio(value: Decimal) -> Decimal:
    return value.quantize(RATIO_QUANT, rounding=ROUND_HALF_UP)


def quantize_rating(value: Decimal) -> Decimal:
    return value.quantize(RATING_QUANT, rounding=ROUND_HALF_UP)


class BottleState:
    """병 상태 문자열. 도메인은 ORM enum 에 의존하지 않는다."""

    UNOPENED = "unopened"
    OPEN = "open"
    FINISHED = "finished"
    GIFTED = "gifted"
    SOLD = "sold"


IN_STOCK_STATES = frozenset({BottleState.UNOPENED, BottleState.OPEN})
DISPOSED_STATES = frozenset({BottleState.GIFTED, BottleState.SOLD})


@dataclass(frozen=True, slots=True)
class PurchaseLot:
    """구매 건 하나의 금액·수량과 그 규격의 용량."""

    quantity: int
    volume_ml: int
    unit_list_price: Decimal | None = None
    unit_paid_price: Decimal | None = None
    purchase_id: str | None = None
    sku_id: str | None = None

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError(f"구매 병수는 양수여야 합니다: {self.quantity}")
        if self.volume_ml <= 0:
            raise ValueError(f"용량은 양수여야 합니다: {self.volume_ml}")

    @property
    def list_total(self) -> Decimal | None:
        """정가 총액. 정가가 미기록(None)이면 None."""
        if self.unit_list_price is None:
            return None
        return self.unit_list_price * Decimal(self.quantity)

    @property
    def paid_total(self) -> Decimal | None:
        """실구매 총액. 실구매가가 미기록(None)이면 None."""
        if self.unit_paid_price is None:
            return None
        return self.unit_paid_price * Decimal(self.quantity)

    @property
    def total_volume_ml(self) -> int:
        return self.volume_ml * self.quantity


@dataclass(frozen=True, slots=True)
class BottleRecord:
    """병 하나의 상태와 날짜."""

    status: str
    opened_on: datetime.date | None = None
    finished_on: datetime.date | None = None
    purchase_id: str | None = None

    @property
    def in_stock(self) -> bool:
        return self.status in IN_STOCK_STATES

    @property
    def days_to_finish(self) -> int | None:
        if self.opened_on is None or self.finished_on is None:
            return None
        return (self.finished_on - self.opened_on).days


@dataclass(frozen=True, slots=True)
class BottleTally:
    """상태별 병수 집계."""

    unopened: int = 0
    open: int = 0
    finished: int = 0
    gifted: int = 0
    sold: int = 0

    @property
    def in_stock(self) -> int:
        return self.unopened + self.open

    @property
    def disposed(self) -> int:
        return self.gifted + self.sold

    @property
    def total(self) -> int:
        return self.in_stock + self.finished + self.disposed


def tally_bottles(bottles: Iterable[BottleRecord]) -> BottleTally:
    counts = dict.fromkeys(
        (
            BottleState.UNOPENED,
            BottleState.OPEN,
            BottleState.FINISHED,
            BottleState.GIFTED,
            BottleState.SOLD,
        ),
        0,
    )
    for bottle in bottles:
        if bottle.status in counts:
            counts[bottle.status] += 1
    return BottleTally(
        unopened=counts[BottleState.UNOPENED],
        open=counts[BottleState.OPEN],
        finished=counts[BottleState.FINISHED],
        gifted=counts[BottleState.GIFTED],
        sold=counts[BottleState.SOLD],
    )


@dataclass(frozen=True, slots=True)
class PriceMetrics:
    """금액 관련 파생 지표 (v2.0: NULL 제외, 실구매가 기준 100ml 단가)."""

    purchased_count: int
    priced_quantity: int
    paid_quantity: int
    list_total: Decimal | None
    paid_total: Decimal | None
    avg_list_price: Decimal | None
    avg_paid_price: Decimal | None
    #: 기본 100ml당 가격 = 실구매가 기준.
    price_per_100ml: Decimal | None
    #: 호환 별칭 (실구매가 기준, `price_per_100ml` 과 동일).
    price_per_100ml_paid: Decimal | None
    #: 보조 100ml당 가격 = 정가 기준.
    price_per_100ml_list: Decimal | None
    discount_rate: Decimal | None
    total_volume_ml: int

    @property
    def has_prices(self) -> bool:
        return self.avg_list_price is not None or self.avg_paid_price is not None


def _weighted_total(lots: Sequence[PurchaseLot], *, paid: bool) -> tuple[Decimal | None, int, int]:
    """값이 기록된(NOT NULL) 구매만 합산한다. 0원은 포함하고 None은 모수에서 제외한다."""
    amount = Decimal(0)
    quantity = 0
    volume = 0
    found = False
    for lot in lots:
        total = lot.paid_total if paid else lot.list_total
        if total is None:
            continue
        found = True
        amount += total
        quantity += lot.quantity
        volume += lot.total_volume_ml
    return (amount if found else None), quantity, volume


def compute_price_metrics(lots: Sequence[PurchaseLot]) -> PriceMetrics:
    purchased = sum(lot.quantity for lot in lots)
    total_volume = sum(lot.total_volume_ml for lot in lots)

    list_total, list_quantity, list_volume = _weighted_total(lots, paid=False)
    paid_total, paid_quantity, paid_volume = _weighted_total(lots, paid=True)

    avg_list = (
        quantize_money(list_total / Decimal(list_quantity))
        if list_total is not None and list_quantity > 0
        else None
    )
    avg_paid = (
        quantize_money(paid_total / Decimal(paid_quantity))
        if paid_total is not None and paid_quantity > 0
        else None
    )

    per_100ml_list = (
        quantize_money(list_total * ML_PER_UNIT / Decimal(list_volume))
        if list_total is not None and list_volume > 0
        else None
    )
    per_100ml_paid = (
        quantize_money(paid_total * ML_PER_UNIT / Decimal(paid_volume))
        if paid_total is not None and paid_volume > 0
        else None
    )

    discount = _discount_rate(lots)

    return PriceMetrics(
        purchased_count=purchased,
        priced_quantity=list_quantity,
        paid_quantity=paid_quantity,
        list_total=list_total,
        paid_total=paid_total,
        avg_list_price=avg_list,
        avg_paid_price=avg_paid,
        price_per_100ml=per_100ml_paid,
        price_per_100ml_paid=per_100ml_paid,
        price_per_100ml_list=per_100ml_list,
        discount_rate=discount,
        total_volume_ml=total_volume,
    )


def _discount_rate(lots: Sequence[PurchaseLot]) -> Decimal | None:
    """정가(>0)와 실구매가(NOT NULL)가 모두 기록된 구매만으로 할인율을 계산한다."""
    list_amount = Decimal(0)
    paid_amount = Decimal(0)
    found = False
    for lot in lots:
        if lot.list_total is None or lot.list_total <= 0 or lot.paid_total is None:
            continue
        found = True
        list_amount += lot.list_total
        paid_amount += lot.paid_total
    if not found or list_amount == 0:
        return None
    return quantize_ratio(Decimal(1) - paid_amount / list_amount)


def compute_effective_rating(
    personal_rating: int | None, tasting_ratings: Sequence[int]
) -> Decimal | None:
    """제품 대표 평점(10점 만점). 수동 총평이 있으면 우선, 없으면 시음 평점 평균."""
    if personal_rating is not None:
        return quantize_rating(Decimal(personal_rating))
    if not tasting_ratings:
        return None
    avg = sum((Decimal(r) for r in tasting_ratings), Decimal(0)) / Decimal(len(tasting_ratings))
    return quantize_rating(avg)


def compute_value_for_money(
    rating: Decimal | None, price_per_100ml_paid: Decimal | None
) -> Decimal | None:
    """가성비 지수: 실구매가 기준 100ml당 1만원 대비 평점."""
    if rating is None or price_per_100ml_paid is None or price_per_100ml_paid <= 0:
        return None
    return quantize_ratio(rating / (price_per_100ml_paid / Decimal(10_000)))


@dataclass(frozen=True, slots=True)
class ProductMetrics:
    """제품 하나의 전체 파생 지표."""

    prices: PriceMetrics
    bottles: BottleTally
    inventory_value_at_cost: Decimal | None
    average_days_to_finish: Decimal | None
    consistency_warnings: tuple[str, ...] = field(default=())

    @property
    def in_stock_count(self) -> int:
        return self.bottles.in_stock

    @property
    def consumed_count(self) -> int:
        return self.bottles.finished


def _inventory_value_at_cost(
    lots: Sequence[PurchaseLot], bottles: Sequence[BottleRecord]
) -> Decimal | None:
    """SKU별 실구매 원가(기록된 구매만)를 확정해 보유 병수에 곱한다."""
    if not lots:
        return None
    if all(lot.purchase_id is None and lot.sku_id is None for lot in lots) and all(
        bottle.purchase_id is None for bottle in bottles
    ):
        if len({lot.volume_ml for lot in lots}) != 1:
            raise ValueError("여러 규격의 원가를 계산하려면 구매·SKU 연결이 필요합니다")
        priced_lots = [lot for lot in lots if lot.paid_total is not None]
        if not priced_lots:
            return None
        return quantize_money(
            sum((lot.paid_total or Decimal(0) for lot in priced_lots), Decimal(0))
            * Decimal(tally_bottles(bottles).in_stock)
            / Decimal(sum(lot.quantity for lot in priced_lots))
        )

    purchases: dict[str, str] = {}
    amounts: dict[str, Decimal] = {}
    quantities: dict[str, int] = {}
    for lot in lots:
        if lot.purchase_id is None or lot.sku_id is None:
            raise ValueError("여러 규격의 원가를 계산하려면 구매·SKU 연결이 필요합니다")
        if lot.purchase_id in purchases:
            raise ValueError(f"중복된 구매 건 ID 입니다: {lot.purchase_id}")
        purchases[lot.purchase_id] = lot.sku_id
        if lot.paid_total is not None:
            amounts[lot.sku_id] = amounts.get(lot.sku_id, Decimal(0)) + lot.paid_total
            quantities[lot.sku_id] = quantities.get(lot.sku_id, 0) + lot.quantity

    in_stock_by_sku: dict[str, int] = {}
    for bottle in bottles:
        if bottle.purchase_id is None or bottle.purchase_id not in purchases:
            raise ValueError("병이 어느 구매 건에 속하는지 확인할 수 없습니다")
        if not bottle.in_stock:
            continue
        sku_id = purchases[bottle.purchase_id]
        in_stock_by_sku[sku_id] = in_stock_by_sku.get(sku_id, 0) + 1

    if not quantities:
        return None
    total = Decimal(0)
    any_valued = False
    for sku_id, count in in_stock_by_sku.items():
        if sku_id in quantities and quantities[sku_id] > 0:
            any_valued = True
            total += quantize_money(amounts[sku_id] * Decimal(count) / Decimal(quantities[sku_id]))
    if not any_valued and in_stock_by_sku:
        return None
    return quantize_money(total)


def compute_product_metrics(
    lots: Sequence[PurchaseLot], bottles: Sequence[BottleRecord]
) -> ProductMetrics:
    prices = compute_price_metrics(lots)
    tally = tally_bottles(bottles)

    inv_value = _inventory_value_at_cost(lots, bottles)
    finish_days = [b.days_to_finish for b in bottles if b.days_to_finish is not None]
    avg_finish = (
        quantize_rating(Decimal(sum(finish_days)) / Decimal(len(finish_days)))
        if finish_days
        else None
    )

    warnings: list[str] = []
    if prices.purchased_count != tally.total:
        warnings.append(
            f"구매 병수({prices.purchased_count})와 개별 병 합계({tally.total})가 다릅니다"
        )

    return ProductMetrics(
        prices=prices,
        bottles=tally,
        inventory_value_at_cost=inv_value,
        average_days_to_finish=avg_finish,
        consistency_warnings=tuple(warnings),
    )
