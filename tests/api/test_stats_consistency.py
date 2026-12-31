"""통계의 날짜 범위, 모수, 가격·평점 누락 및 병 상태 회귀."""

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from tests.api.test_purchases import _post
from tests.api.test_stats_v2 import _add_purchase, _seed_category, _seed_product, _seed_vendor


def _pivot(client: TestClient, prefix: str, metric: str, **filters: Any) -> list[dict[str, Any]]:
    data = {"row_dimension": "category", "metric": metric, **filters}
    response = client.post(f"{prefix}/stats/pivot", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def test_reversed_periods_are_rejected_on_every_stats_endpoint(
    api_client: TestClient, prefix: str
) -> None:
    for path in ("by-category", "timeseries", "insights"):
        response = api_client.get(
            f"{prefix}/stats/{path}", params={"date_from": "2026-05-01", "date_to": "2026-04-30"}
        )
        assert response.status_code == 422, (path, response.text)
    payload = {
        "row_dimension": "category",
        "metric": "paid_total",
        "purchased_on_min": "2026-05-01",
        "purchased_on_max": "2026-04-30",
    }
    assert api_client.post(f"{prefix}/stats/pivot", json=payload).status_code == 422


def test_bounded_category_sums_equal_insights_pivot_and_monthly_spending(
    api_client: TestClient, prefix: str
) -> None:
    parent = _seed_category(api_client, prefix, name="증류주")
    child = _post(api_client, f"{prefix}/categories", {"name": "위스키", "parent_id": parent})
    leaf = _post(api_client, f"{prefix}/categories", {"name": "몰트", "parent_id": child["id"]})
    whisky = _seed_product(
        api_client, prefix, name="두 규격", category_id=leaf["id"], rating=8, volume_ml=500
    )
    other_sku = _post(api_client, f"{prefix}/products/{whisky['id']}/skus", {"volume_ml": 250})
    excluded = _seed_product(api_client, prefix, name="기간 외", category_id=parent, rating=1)
    unlabeled = _seed_product(api_client, prefix, name="주종 없음", rating=0)
    vendor = _seed_vendor(api_client, prefix, name="주류점")
    _seed_product(api_client, prefix, name="미구매", category_id=child["id"], rating=5)
    dated = []
    for sku_id, day, qty, price in (
        (whisky["skus"][0]["id"], "2026-04-30", 2, "2000.35"),
        (whisky["skus"][0]["id"], "2026-05-01", 1, "0"),
        (other_sku["id"], "2026-05-01", 1, None),
        (other_sku["id"], "2026-04-29", 1, "3000"),
        (whisky["skus"][0]["id"], "2026-05-02", 3, "5000"),
        (excluded["skus"][0]["id"], None, 2, "11000"),
        (unlabeled["skus"][0]["id"], "2026-05-01", 1, "400.22"),
    ):
        dated.append(
            _add_purchase(
                api_client,
                prefix,
                sku_id=sku_id,
                quantity=qty,
                purchased_on=day,
                vendor_id=vendor,
                unit_paid_price=price,
                unit_list_price="3000",
            )
        )
    first = api_client.get(f"{prefix}/purchases/{dated[0]['id']}/bottles").json()[0]
    assert api_client.post(f"{prefix}/bottles/{first['id']}:finish", json={}).status_code == 200
    period = {"date_from": "2026-04-30", "date_to": "2026-05-01"}
    stats = f"{prefix}/stats"
    data = api_client.get(f"{stats}/insights", params=period).json()
    series = api_client.get(f"{stats}/timeseries", params=period).json()
    categories = api_client.get(f"{stats}/by-category", params=period).json()
    by_id = {row["category_id"]: row for row in categories}
    assert set(by_id) == {parent, None}
    category = by_id[parent]
    assert category["product_count"] == 1
    assert category["bottle_count"] == 4
    assert category["in_stock_count"] == 3
    assert category["consumed_count"] == 1
    assert category["total_spend"] == "4000.70"
    assert category["inventory_value_at_cost"] == "2667.13"
    assert category["avg_rating"] == "8.0000"
    assert category["avg_price_per_100ml"] == "266.71"
    assert category["discount_rate"] == "0.5555"
    assert by_id[None]["avg_rating"] == "0.0000"
    assert data["purchases_count"] == 4 and data["bottles_bought"] == 5
    assert data["monthly_series"] == series
    assert [row["month"] for row in series] == ["2026-04", "2026-05"]
    assert sum(Decimal(row["paid_total"]) for row in series) == Decimal("4400.92")
    assert sum(Decimal(row["total_spend"]) for row in categories) == Decimal(data["spend_total"])
    children = api_client.get(
        f"{stats}/by-category", params={**period, "include_children": True}
    ).json()
    assert {row["category_id"] for row in children} == {parent, child["id"], leaf["id"], None}
    assert all(
        row["total_spend"] == "4000.70" for row in children if row["category_id"] is not None
    )
    for field in period:
        params = {field: period[field]}
        groups = api_client.get(f"{stats}/by-category", params=params).json()
        insight = api_client.get(f"{stats}/insights", params=params).json()
        assert sum(group["bottle_count"] for group in groups) == insight["bottles_bought"]
        assert sum(Decimal(group["total_spend"]) for group in groups) == Decimal(
            insight["spend_total"]
        )
    filters = {
        "category_id": child["id"],
        "vendor_id": vendor,
        "column_dimension": "vendor",
        "purchased_on_min": period["date_from"],
        "purchased_on_max": period["date_to"],
    }
    [pivot] = _pivot(api_client, prefix, "paid_total", **filters)
    assert pivot["row_key"] == parent and pivot["column_label"] == "주류점"
    assert pivot["value"] == category["total_spend"]
    assert pivot["bottle_count"] == category["bottle_count"]
    assert _pivot(api_client, prefix, "discount_rate", **filters)[0]["value"] == "0.5555"
    assert _pivot(api_client, prefix, "list_total", **filters)[0]["value"] == "12000.00"
    all_time = api_client.get(f"{stats}/insights").json()
    assert all_time["purchases_count"] == 7 and all_time["spend_total"] == "44400.92"
    assert api_client.get(f"{stats}/summary").json()["paid_total"] == all_time["spend_total"]
    assert all_time["monthly_series"] == api_client.get(f"{stats}/timeseries").json()


def test_monthly_aggregates_count_zero_ratings_free_and_unknown_values_separately(
    api_client: TestClient, prefix: str
) -> None:
    product = _seed_product(api_client, prefix, name="월별 기록")
    for month, price in ((1, "0"), (2, None), (4, "3300")):
        _add_purchase(
            api_client,
            prefix,
            sku_id=product["skus"][0]["id"],
            purchased_on=f"2026-{month:02d}-01",
            unit_paid_price=price,
        )
    other = _seed_product(api_client, prefix, name="기록 없음")
    _add_purchase(api_client, prefix, sku_id=other["skus"][0]["id"])
    for day, rating, poured in (
        ("2026-02-28", 9, 10),
        ("2026-03-13", 0, 20),
        ("2026-03-26", None, None),
        ("2026-03-31", 5, 40),
        ("2026-04-01", 2, 50),
    ):
        _post(
            api_client,
            f"{prefix}/tastings",
            {"product_id": product["id"], "tasted_on": day, "rating": rating, "poured_ml": poured},
        )
    period = {"date_from": "2026-01-01", "date_to": "2026-03-31"}
    stats = f"{prefix}/stats"
    data = api_client.get(f"{stats}/insights", params=period).json()
    series = api_client.get(f"{stats}/timeseries", params=period).json()
    assert series == data["monthly_series"]
    assert [item["paid_total"] for item in series] == ["0.00", None, None]
    assert [item["bottle_count"] for item in series] == [1, 1, 0]
    assert [item["tasting_count"] for item in series] == [0, 1, 3]
    assert [item["poured_ml"] for item in series] == [0, 10, 60]
    assert data["avg_tasting_rating"] == "4.7" and data["poured_ml_total"] == 70
    assert data["spend_total"] == "0.00"
    assert data["missing_price_purchases_count"] == 2
    assert data["unpriced_purchases_count"] == 1
    assert data["unrated_in_stock_count"] == 1
    assert data["rated_tastings_count"] == 3 and data["undated_purchases_count"] == 1
    one_day = {"date_from": "2026-02-01", "date_to": "2026-02-01"}
    day = api_client.get(f"{stats}/insights", params=one_day).json()
    assert day["spend_total"] is None and day["avg_tasting_rating"] is None
    assert day["unrated_in_stock_count"] == 1 and day["missing_price_purchases_count"] == 2
    assert day["unpriced_purchases_count"] == 1
    january = {"date_from": "2026-01-01", "date_to": "2026-01-31"}
    gift = api_client.get(f"{stats}/insights", params=january).json()
    assert gift["purchases_count"] == 1 and gift["unpriced_purchases_count"] == 0
    everything = api_client.get(f"{stats}/insights").json()
    assert everything["unpriced_purchases_count"] == everything["missing_price_purchases_count"]
    assert api_client.get(f"{stats}/by-category", params=one_day).json()[0]["total_spend"] is None
    assert api_client.get(f"{stats}/by-category", params={"date_from": "2027-01-01"}).json() == []


def test_months_without_records_are_filled_within_the_period(
    api_client: TestClient, prefix: str
) -> None:
    product = _seed_product(api_client, prefix, name="띄엄띄엄 산 술")

    def months(**period: str) -> list[tuple[str, int]]:
        series = api_client.get(f"{prefix}/stats/timeseries", params=period).json()
        return [(point["month"], point["bottle_count"]) for point in series]

    assert months(date_from="2026-01-01") == []
    for day in ("2025-11-20", "2026-02-03"):
        _add_purchase(api_client, prefix, sku_id=product["skus"][0]["id"], purchased_on=day)
    # 기간을 정하지 않으면 처음 적은 달부터 마지막으로 적은 달까지다.
    assert months() == [("2025-11", 1), ("2025-12", 0), ("2026-01", 0), ("2026-02", 1)]
    assert months(date_from="2026-01-15", date_to="2026-04-30") == [
        ("2026-01", 0),
        ("2026-02", 1),
        ("2026-03", 0),
        ("2026-04", 0),
    ]
    # 십 년 넘게 거슬러 적어도 빈 달을 빼지 않는다.
    _add_purchase(api_client, prefix, sku_id=product["skus"][0]["id"], purchased_on="2003-02-03")
    long = months()
    assert (long[0], long[1], long[-1]) == (("2003-02", 1), ("2003-03", 0), ("2026-02", 1))
    assert len(long) == 23 * 12 + 1
    # 잘못 적은 먼 옛날 날짜가 섞이면 빈 달을 채우지 않는다.
    _add_purchase(api_client, prefix, sku_id=product["skus"][0]["id"], purchased_on="0926-02-03")
    assert months() == [("0926-02", 1), ("2003-02", 1), ("2025-11", 1), ("2026-02", 1)]


def test_pivot_ratings_count_each_drink_once_and_value_needs_both_inputs(
    api_client: TestClient, prefix: str
) -> None:
    for name, rating, price, qty, expected in (
        ("평점만", 7, None, 2, None),
        ("가격만", None, "70000", 3, None),
        ("선물", 0, "0", 1, None),
        ("모두 기록", 8, "70000", 3, "5.3333"),
    ):
        product = _seed_product(api_client, prefix, name=name, rating=rating)
        _add_purchase(
            api_client, prefix, sku_id=product["skus"][0]["id"], quantity=qty, unit_paid_price=price
        )
        [group] = _pivot(api_client, prefix, "value_for_money")
        assert group["value"] == expected
    assert group["bottle_count"] == 9
    # 병수와 상관없이 평점 7·0·8점의 평균이다.
    assert _pivot(api_client, prefix, "avg_rating")[0]["value"] == "5.0"
    assert _pivot(api_client, prefix, "avg_price_per_100ml")[0]["value"] == "8571.43"
    assert _pivot(api_client, prefix, "discount_rate")[0]["value"] is None
    assert _pivot(api_client, prefix, "list_total")[0]["value"] is None


def test_rebuy_requires_finished_stock_and_effective_eight_even_with_tastings(
    api_client: TestClient, prefix: str
) -> None:
    for name, rating, status in (
        ("기준 미달", 7, "finish"),
        ("다 마심", 8, "finish"),
        ("선물함", 9, "gift"),
        ("판매함", 9, "sell"),
        ("재고 보유", 10, "open"),
        ("시음만", 10, None),
        ("시음 평균", None, "finish"),
    ):
        item = _seed_product(api_client, prefix, name=name, rating=rating)
        for score in (7, 9):
            _post(
                api_client,
                f"{prefix}/tastings",
                {"product_id": item["id"], "tasted_on": "2026-03-23", "rating": score},
            )
        if status is None:
            continue
        purchase = _add_purchase(
            api_client,
            prefix,
            sku_id=item["skus"][0]["id"],
            unit_paid_price="1" if name == "다 마심" else None,
        )
        bottle = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]
        assert (
            api_client.post(f"{prefix}/bottles/{bottle['id']}:{status}", json={}).status_code == 200
        )
    rebuy = api_client.get(f"{prefix}/stats/story").json()["rebuy"]
    assert rebuy["total"] == 2
    assert [
        (item["drink"]["name"], item["drink"]["rating"], item["reason"]) for item in rebuy["items"]
    ] == [("다 마심", "8.0", "1병 마심 · 한 병 1원"), ("시음 평균", "8.0", "1병 마심")]
