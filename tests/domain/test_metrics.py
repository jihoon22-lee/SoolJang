"""v2.0 파생 지표 계산 단위 테스트 (NULL 제외, 실구매가 100ml 기준, 10점 통합 평점)."""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytest

from sooljang.domain.metrics import (
    BottleRecord,
    BottleState,
    PurchaseLot,
    compute_effective_rating,
    compute_price_metrics,
    compute_product_metrics,
    compute_value_for_money,
    tally_bottles,
)


def test_null_price_is_excluded_from_average_while_zero_is_included() -> None:
    lots = [
        PurchaseLot(
            quantity=1,
            volume_ml=700,
            unit_list_price=Decimal("100000"),
            unit_paid_price=Decimal("80000"),
        ),
        PurchaseLot(quantity=1, volume_ml=700, unit_list_price=None, unit_paid_price=None),
    ]
    metrics = compute_price_metrics(lots)
    assert metrics.purchased_count == 2
    assert metrics.paid_quantity == 1
    assert metrics.avg_paid_price == Decimal("80000.00")
    assert metrics.avg_list_price == Decimal("100000.00")
    # 100ml당 기본 가격 = 실구매가 기준 (80000 / 7 = 11428.57)
    assert metrics.price_per_100ml == Decimal("11428.57")
    assert metrics.price_per_100ml_paid == Decimal("11428.57")
    assert metrics.price_per_100ml_list == Decimal("14285.71")

    # 명시적 0원(선물)은 평균 분모에 포함된다.
    with_gift = [
        PurchaseLot(quantity=1, volume_ml=700, unit_paid_price=Decimal("80000")),
        PurchaseLot(quantity=1, volume_ml=700, unit_paid_price=Decimal("0")),
    ]
    gift_metrics = compute_price_metrics(with_gift)
    assert gift_metrics.paid_quantity == 2
    assert gift_metrics.avg_paid_price == Decimal("40000.00")
    assert gift_metrics.price_per_100ml == Decimal("5714.29")


def test_all_null_prices_return_none_metrics() -> None:
    metrics = compute_price_metrics([PurchaseLot(quantity=2, volume_ml=750)])
    assert metrics.purchased_count == 2
    assert metrics.paid_total is None
    assert metrics.avg_paid_price is None
    assert metrics.price_per_100ml is None
    assert metrics.discount_rate is None
    assert metrics.has_prices is False


def test_discount_rate_requires_both_positive_list_and_non_null_paid() -> None:
    lots = [
        PurchaseLot(
            quantity=1,
            volume_ml=700,
            unit_list_price=Decimal("100000"),
            unit_paid_price=Decimal("75000"),
        ),
        PurchaseLot(
            quantity=1, volume_ml=700, unit_list_price=Decimal("100000"), unit_paid_price=None
        ),
    ]
    metrics = compute_price_metrics(lots)
    assert metrics.discount_rate == Decimal("0.2500")


def test_effective_rating_prefers_manual_override_and_falls_back_to_tastings() -> None:
    assert compute_effective_rating(9, [6, 7]) == Decimal("9.0")
    assert compute_effective_rating(None, [7, 8, 9]) == Decimal("8.0")
    assert compute_effective_rating(None, [7, 8]) == Decimal("7.5")
    assert compute_effective_rating(None, []) is None


def test_value_for_money_uses_paid_price_per_100ml() -> None:
    vfm = compute_value_for_money(Decimal("8.0"), Decimal("10000.00"))
    assert vfm == Decimal("8.0000")
    assert compute_value_for_money(None, Decimal("10000.00")) is None
    assert compute_value_for_money(Decimal("8.0"), Decimal("0.00")) is None


def test_product_metrics_inventory_value_and_finish_days() -> None:
    lots = [
        PurchaseLot(
            quantity=2,
            volume_ml=700,
            unit_paid_price=Decimal("60000"),
            purchase_id="p1",
            sku_id="s1",
        ),
        PurchaseLot(
            quantity=1,
            volume_ml=1000,
            unit_paid_price=Decimal("100000"),
            purchase_id="p2",
            sku_id="s2",
        ),
    ]
    bottles = [
        BottleRecord(
            status=BottleState.FINISHED,
            opened_on=datetime.date(2026, 1, 1),
            finished_on=datetime.date(2026, 1, 31),
            purchase_id="p1",
        ),
        BottleRecord(
            status=BottleState.OPEN, opened_on=datetime.date(2026, 2, 1), purchase_id="p1"
        ),
        BottleRecord(status=BottleState.UNOPENED, purchase_id="p2"),
    ]
    pm = compute_product_metrics(lots, bottles)
    assert pm.in_stock_count == 2
    assert pm.consumed_count == 1
    assert pm.inventory_value_at_cost == Decimal("160000.00")
    assert pm.average_days_to_finish == Decimal("30.0")
    assert pm.consistency_warnings == ()
    assert tally_bottles(bottles).disposed == 0


def test_invalid_lot_raises() -> None:
    with pytest.raises(ValueError):
        PurchaseLot(quantity=0, volume_ml=700)
    with pytest.raises(ValueError):
        PurchaseLot(quantity=1, volume_ml=0)
