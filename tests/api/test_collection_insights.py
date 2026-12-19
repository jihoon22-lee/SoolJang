import uuid
from decimal import Decimal
from itertools import combinations_with_replacement

import pytest
from fastapi.testclient import TestClient

from sooljang.domain.metrics import compute_effective_rating
from sooljang.domain.similarity import sensory_similarity


def test_sensory_uses_both_axis_distance_and_evidence() -> None:
    assert sensory_similarity({}, {"body": 1}) == 0
    values = [sensory_similarity({"body": 1}, {"body": i}) for i in range(1, 6)]
    assert values == [0.5, 0.375, 0.25, 0.125, 0]
    sample = {"body": 1, "acidity": 3}
    assert sensory_similarity(sample, sample) > values[0]
    for ratings in combinations_with_replacement(range(11), 4):
        expected = (Decimal(sum(ratings)) / 4).quantize(Decimal("0.1"), rounding="ROUND_HALF_UP")
        assert compute_effective_rating(None, ratings) == expected


@pytest.mark.requires_db
def test_paid_comparison_uses_per_purchase_samples_from_same_volume(
    api_client: TestClient, prefix: str
) -> None:
    prod = api_client.post(
        f"{prefix}/products",
        json={"name": "가상 술", "skus": [{"volume_ml": n} for n in [350, 700, 1000]]},
    ).json()
    skus = {s["volume_ml"]: s["id"] for s in prod["skus"]}
    vendor = api_client.post(f"{prefix}/vendors", json={"name": "비교 구매처"}).json()
    for ml, qty, paid, day in [
        (350, 1, 30000, None),
        (1000, 5, 100000, "2026-12-01"),
        (1000, 1, 80000, "2026-12-02"),
        (1000, 1, None, "2026-12-04"),
        (1000, 2, 0, "2026-12-05"),
    ]:
        res = api_client.post(
            f"{prefix}/purchases",
            json={
                "sku_id": skus[ml],
                "unit_paid_price": paid,
                "quantity": qty,
                "purchased_on": day,
                "vendor_id": vendor["id"],
            },
        )
        assert res.status_code == 201, res.text
    url = f"{prefix}/products/{prod['id']}/purchase-basis"
    r = api_client.get(url)
    assert r.status_code == 200, r.text
    small, empty, large = r.json()
    assert small["recent_date"] is None and small["min_price"] == "30000.00"
    assert empty["sample_count"] == 0 and empty["median_price"] is None
    assert large["sample_count"] == 2
    assert large["free_count"] == large["missing_count"] == 1
    assert large["median_price"] == "90000.00"
    assert large["recent_price"] == large["min_price"] == "80000.00"
    assert large["recent_date"] == "2026-12-02"
    assert large["recent_vendor"] == large["min_vendor"] == "비교 구매처"
    assert api_client.get(f"{prefix}/products/{uuid.uuid4()}/purchase-basis").status_code == 404


@pytest.mark.requires_db
def test_similar_rating_and_feedback_round_trip(api_client: TestClient, prefix: str) -> None:
    base = f"{prefix}/products"
    p1, p2 = [
        api_client.post(base, json={"name": name}).json()["id"]
        for name in ("비교 기준", "유사 후보")
    ]
    assert api_client.get(f"{base}/{p1}/similar").json() == []
    assert api_client.get(f"{base}/{uuid.uuid4()}/similar").status_code == 404
    for pid in [p1, p2]:
        for rating in (8, 8, 8, 9):
            res = api_client.post(
                f"{prefix}/tastings",
                json={
                    "product_id": pid,
                    "rating": rating,
                    "tasted_on": "2026-11-11",
                    "flavor_tags": ["꿀"],
                    "sensory_profile": {"body": 3 if pid == p1 else 4, "sweetness": 2},
                },
            )
            assert res.status_code == 201, res.text
    url = f"{base}/{p1}/similar"
    row = api_client.get(url).json()[0]
    assert row["effective_rating"] == "8.3" and row["rating_count"] == 4
    assert row["axis_differences"] == {"body": 1, "sweetness": 0}
    assert row["shared_flavors"] == ["꿀"] and row["feedback"] is None
    for candidate, code in [(p1, 422), (str(uuid.uuid4()), 404)]:
        assert (
            api_client.put(f"{url}/{candidate}/feedback", json={"feedback": "helpful"}).status_code
            == code
        )
    for feedback in ("helpful", "helpful", "irrelevant", None, None):
        res = api_client.put(f"{url}/{p2}/feedback", json={"feedback": feedback})
        assert res.status_code == 200, res.text
        assert res.json() == {
            "feedback": feedback,
            "helpful": int(feedback == "helpful"),
            "irrelevant": int(feedback == "irrelevant"),
        }
        assert api_client.get(url).json()[0]["feedback"] == feedback
