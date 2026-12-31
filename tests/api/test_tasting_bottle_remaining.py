"""시음 한 건과 병에 남은 양은 같은 저장으로 함께 바뀐다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.requires_db


def _bottle(api_client: TestClient, prefix: str, name: str = "합성 위스키") -> str:
    product = api_client.post(
        f"{prefix}/products", json={"name": name, "skus": [{"volume_ml": 700}]}
    ).json()
    purchase = api_client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 1}
    ).json()
    return api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]["id"]


def _forget_remaining(api_client: TestClient, prefix: str, bottle_id: str) -> None:
    """예전 자료처럼 열려 있지만 잔량을 모르는 병으로 만든다."""
    path = f"{prefix}/bottles/{bottle_id}"
    api_client.post(f"{path}:open", json={"opened_on": "2026-12-01"})
    api_client.post(f"{path}:finish", json={"finished_on": "2026-12-02"})
    reopened = api_client.post(f"{path}:reopen").json()
    assert (reopened["status"], reopened["remaining_ml"]) == ("open", None)


def _taste(
    api_client: TestClient, prefix: str, bottle_id: str, *, key: str | None = None, **body: Any
) -> Any:
    return api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": bottle_id, "tasted_on": "2026-12-20", **body},
        headers={"Idempotency-Key": key} if key else {},
    )


def _state(api_client: TestClient, prefix: str, bottle_id: str) -> tuple[Any, ...]:
    row = api_client.get(f"{prefix}/bottles/{bottle_id}").json()
    return row["status"], row["remaining_ml"], row["finished_on"]


def test_emptying_an_unmeasured_bottle_is_saved_with_the_tasting(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    _forget_remaining(api_client, prefix, bottle_id)

    first = _taste(api_client, prefix, bottle_id, key="last-glass", rating=8, bottle_remaining_ml=0)
    assert first.status_code == 201, first.text
    assert first.json()["poured_ml"] is None
    assert _state(api_client, prefix, bottle_id) == ("finished", 0, "2026-12-20")

    again = _taste(api_client, prefix, bottle_id, key="last-glass", rating=8, bottle_remaining_ml=0)
    assert again.json() == first.json()
    assert _taste(api_client, prefix, bottle_id, key="last-glass", rating=8).status_code == 409
    assert api_client.get(f"{prefix}/tastings/summary").json()["session_count"] == 1

    latest = api_client.get(f"{prefix}/bottles/{bottle_id}/history").json()[0]
    assert latest["action"] == "tasting"
    assert latest["detail"]["status"] == ["open", "finished"]


def test_emptying_wins_over_a_remaining_amount_that_was_only_a_guess(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    api_client.post(f"{prefix}/bottles/{bottle_id}:open", json={"remaining_ml": 100})

    assert _taste(api_client, prefix, bottle_id, poured_ml=150).status_code == 409
    assert (
        _taste(api_client, prefix, bottle_id, poured_ml=701, bottle_remaining_ml=0).status_code
        == 409
    )
    saved = _taste(api_client, prefix, bottle_id, poured_ml=150, bottle_remaining_ml=0)
    assert saved.status_code == 201, saved.text
    assert _state(api_client, prefix, bottle_id)[:2] == ("finished", 0)


def test_unopened_bottle_shared_with_others_can_be_emptied_in_one_record(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    saved = _taste(api_client, prefix, bottle_id, poured_ml=180, bottle_remaining_ml=0)
    assert saved.status_code == 201, saved.text
    row = api_client.get(f"{prefix}/bottles/{bottle_id}").json()
    assert (row["status"], row["opened_on"], row["finished_on"]) == (
        "finished",
        "2026-12-20",
        "2026-12-20",
    )


def test_left_amount_fills_in_a_bottle_whose_remaining_was_unknown(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    _forget_remaining(api_client, prefix, bottle_id)

    # 따른 양과 남은 양의 합이 병 용량을 넘으면 둘 중 하나가 틀렸다.
    assert (
        _taste(api_client, prefix, bottle_id, poured_ml=300, bottle_remaining_ml=525).status_code
        == 409
    )
    assert _taste(api_client, prefix, bottle_id, bottle_remaining_ml=701).status_code == 409
    assert _state(api_client, prefix, bottle_id) == ("open", None, None)

    saved = _taste(api_client, prefix, bottle_id, poured_ml=30, bottle_remaining_ml=350)
    assert saved.status_code == 201, saved.text
    assert _state(api_client, prefix, bottle_id) == ("open", 350, None)
    # 이제는 아는 값이므로 다음 잔부터 마신 만큼 줄어든다.
    assert _taste(api_client, prefix, bottle_id, poured_ml=50).status_code == 201
    assert _state(api_client, prefix, bottle_id) == ("open", 300, None)


def test_left_amount_is_refused_where_the_app_already_knows_better(
    api_client: TestClient, prefix: str
) -> None:
    unopened, measured, finished = (_bottle(api_client, prefix, f"합성 {n}") for n in "가나다")
    api_client.post(f"{prefix}/bottles/{measured}:open", json={"remaining_ml": 400})
    api_client.post(f"{prefix}/bottles/{finished}:finish", json={"finished_on": "2026-12-25"})

    for bottle_id in (unopened, measured, finished):
        before = api_client.get(f"{prefix}/bottles/{bottle_id}").json()
        refused = _taste(api_client, prefix, bottle_id, poured_ml=30, bottle_remaining_ml=200)
        assert refused.status_code == 409, refused.text
        assert api_client.get(f"{prefix}/bottles/{bottle_id}").json() == before
    assert api_client.get(f"{prefix}/tastings/summary").json()["session_count"] == 0

    # 이미 비운 병에 지난 시음을 더할 때의 0은 달라질 것이 없다.
    late = _taste(api_client, prefix, finished, poured_ml=30, bottle_remaining_ml=0)
    assert late.status_code == 201, late.text
    assert _state(api_client, prefix, finished) == ("finished", 0, "2026-12-25")


def test_backdated_emptying_ends_on_the_latest_tasting_day(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    assert _taste(api_client, prefix, bottle_id, poured_ml=30).status_code == 201
    late = _taste(api_client, prefix, bottle_id, tasted_on="2026-12-10", bottle_remaining_ml=0)
    assert late.status_code == 201, late.text
    row = api_client.get(f"{prefix}/bottles/{bottle_id}").json()
    assert (row["opened_on"], row["finished_on"]) == ("2026-12-10", "2026-12-20")


@pytest.mark.parametrize("left", [0, 100])
def test_left_amount_needs_a_bottle(api_client: TestClient, prefix: str, left: int) -> None:
    product = api_client.post(f"{prefix}/products", json={"name": "바에서 마신 술"}).json()
    body = {"product_id": product["id"], "tasted_on": "2026-12-20", "bottle_remaining_ml": left}
    refused = api_client.post(f"{prefix}/tastings", json=body)
    assert refused.status_code == 422, refused.text
    assert "병" in refused.json()["detail"]
    assert api_client.get(f"{prefix}/tastings/summary").json()["session_count"] == 0


def test_left_amount_is_not_part_of_correcting_a_tasting(
    api_client: TestClient, prefix: str
) -> None:
    bottle_id = _bottle(api_client, prefix)
    saved = _taste(api_client, prefix, bottle_id, poured_ml=30).json()
    changed = api_client.patch(
        f"{prefix}/tastings/{saved['id']}", json={"note": "고침", "bottle_remaining_ml": 0}
    )
    assert changed.status_code == 200, changed.text
    assert _state(api_client, prefix, bottle_id) == ("open", 670, None)
