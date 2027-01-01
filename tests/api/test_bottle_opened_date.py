"""이미 열린 병의 개봉일을 적고, 고치고, 모르는 날로 되돌린다."""

import datetime
import uuid
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from sooljang.clock import local_today
from tests.conftest import _database_url


def _bottle(client: TestClient, prefix: str, name: str) -> str:
    product = client.post(
        f"{prefix}/products", json={"name": name, "skus": [{"volume_ml": 700}]}
    ).json()
    purchase = client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 1}
    ).json()
    return client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]["id"]


def _open_bottle(
    client: TestClient, prefix: str, opened_on: str | None = None, *, name: str = "합성 위스키"
) -> dict[str, Any]:
    """열린 병 하나. 날짜를 주지 않으면 연 날을 모르는 병이다."""
    bottle = _bottle(client, prefix, name)
    path = f"{prefix}/bottles/{bottle}"
    if opened_on is None:
        # 안 딴 채 보냈던 병을 되돌리면 연 날을 모르는 열린 병이 된다.
        client.post(f"{path}:gift", json={})
        response = client.post(f"{path}:reopen")
    else:
        response = client.post(f"{path}:open", json={"opened_on": opened_on})
    assert response.status_code == 200, response.text
    assert response.json()["opened_on"] == opened_on
    return {"id": bottle, "path": path, "row": response.json()}


def _pour(client: TestClient, prefix: str, bottle_id: str, day: str) -> str:
    response = client.post(f"{prefix}/tastings", json={"bottle_id": bottle_id, "tasted_on": day})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _events(client: TestClient, path: str) -> list[tuple[str, Any]]:
    """개봉일을 고친 이력만 최근 것부터."""
    rows = client.get(f"{path}/history").json()
    return [(row["action"], row["detail"]) for row in rows if row["action"] == "update"]


def test_opened_date_can_be_written_corrected_and_cleared_later(
    api_client: TestClient, prefix: str
) -> None:
    bottle = _open_bottle(api_client, prefix)
    seen = bottle["row"]
    for day in ("2026-12-20", "2026-12-18", None):
        response = api_client.post(
            f"{bottle['path']}:opened-on",
            json={"opened_on": day, "if_unmodified_since": seen["updated_at"]},
        )
        assert response.status_code == 200, response.text
        saved = response.json()
        assert saved["opened_on"] == day
        # 날짜만 바뀐다.
        assert saved["updated_at"] != seen["updated_at"]
        for kept in ("status", "remaining_ml", "finished_on", "storage_location_id"):
            assert saved[kept] == seen[kept]
        assert api_client.get(bottle["path"]).json() == saved
        seen = saved

    assert _events(api_client, bottle["path"]) == [
        ("update", {"opened_on": ["2026-12-18", None]}),
        ("update", {"opened_on": ["2026-12-20", "2026-12-18"]}),
        ("update", {"opened_on": [None, "2026-12-20"]}),
    ]


def test_opened_date_cannot_be_later_than_the_first_tasting(
    api_client: TestClient, prefix: str
) -> None:
    bottle = _open_bottle(api_client, prefix, "2026-11-01")
    _pour(api_client, prefix, bottle["id"], "2026-12-10")
    first = _pour(api_client, prefix, bottle["id"], "2026-12-05")
    url = f"{bottle['path']}:opened-on"

    late = api_client.post(url, json={"opened_on": "2026-12-06"})
    assert late.status_code == 422
    assert "2026년 12월 5일" in late.json()["detail"]
    assert api_client.get(bottle["path"]).json()["opened_on"] == "2026-11-01"
    # 연 날 바로 마신 병은 두 날짜가 같다.
    assert api_client.post(url, json={"opened_on": "2026-12-05"}).status_code == 200

    # 지운 시음은 막지 않는다. 대신 그 시음은 개봉일보다 앞서게 되어 되살릴 수 없다.
    assert api_client.delete(f"{prefix}/tastings/{first}").status_code == 204
    assert api_client.post(url, json={"opened_on": "2026-12-06"}).status_code == 200
    assert api_client.post(f"{prefix}/tastings/{first}/restore").status_code == 409
    assert api_client.post(url, json={"opened_on": None}).status_code == 200
    assert api_client.post(f"{prefix}/tastings/{first}/restore").status_code == 200


def test_opened_date_cannot_be_in_the_future(api_client: TestClient, prefix: str) -> None:
    bottle = _open_bottle(api_client, prefix)
    today = local_today()
    url = f"{bottle['path']}:opened-on"

    tomorrow = api_client.post(
        url, json={"opened_on": (today + datetime.timedelta(days=1)).isoformat()}
    )
    assert tomorrow.status_code == 422
    assert "오늘" in tomorrow.json()["detail"]
    assert api_client.get(bottle["path"]).json() == bottle["row"]
    assert api_client.post(url, json={"opened_on": today.isoformat()}).status_code == 200


def test_saving_the_same_opened_date_leaves_no_trace(api_client: TestClient, prefix: str) -> None:
    for name, day in (("아는 날", "2026-12-20"), ("모르는 날", None)):
        bottle = _open_bottle(api_client, prefix, day, name=name)
        response = api_client.post(f"{bottle['path']}:opened-on", json={"opened_on": day})
        assert response.status_code == 200, response.text
        assert response.json() == bottle["row"]
        assert _events(api_client, bottle["path"]) == []


@pytest.mark.parametrize("action", [None, "finish", "gift", "sell"])
def test_only_an_open_bottle_takes_an_opened_date(
    api_client: TestClient, prefix: str, action: str | None
) -> None:
    path = f"{prefix}/bottles/{_bottle(api_client, prefix, '합성 위스키')}"
    if action:
        assert api_client.post(f"{path}:{action}", json={}).status_code == 200
    before = api_client.get(path).json()

    response = api_client.post(f"{path}:opened-on", json={"opened_on": "2026-12-20"})

    assert response.status_code == 409, response.text
    assert "stale-version" not in response.text
    assert api_client.get(path).json() == before


def test_opened_date_needs_an_explicit_value_and_the_version_on_screen(
    api_client: TestClient, prefix: str
) -> None:
    bottle = _open_bottle(api_client, prefix, "2026-12-20")
    url = f"{bottle['path']}:opened-on"
    # 빠뜨린 값을 모르는 날로 여기면 적어 둔 날짜가 사라진다.
    for body in ({}, {"opened_on": ""}, {"opened_on": "2026-12"}):
        assert api_client.post(url, json=body).status_code == 422

    assert (
        api_client.post(f"{bottle['path']}:remaining", json={"remaining_ml": 300}).status_code
        == 200
    )
    stale = api_client.post(
        url, json={"opened_on": None, "if_unmodified_since": bottle["row"]["updated_at"]}
    )
    assert stale.status_code == 409 and "stale-version" in stale.text
    assert api_client.get(bottle["path"]).json()["opened_on"] == "2026-12-20"


def test_opened_date_of_another_owner_is_out_of_reach(
    api_client: TestClient, prefix: str, api_user_id: uuid.UUID
) -> None:
    bottle = _open_bottle(api_client, prefix, "2026-12-20")
    url = f"{bottle['path']}:opened-on"
    body = {"opened_on": "2026-12-01"}
    assert (
        api_client.post(f"{prefix}/bottles/{uuid.uuid4()}:opened-on", json=body).status_code == 404
    )
    with psycopg.connect(
        _database_url().replace("postgresql+psycopg://", "postgresql://"), autocommit=True
    ) as db:
        db.execute("UPDATE product SET user_id=%s WHERE user_id=%s", (uuid.uuid4(), api_user_id))
        assert api_client.post(url, json=body).status_code == 404
        api_client.cookies.clear()
        assert api_client.post(url, json=body).status_code == 401
        row = db.execute("SELECT opened_on FROM bottle WHERE id=%s", (bottle["id"],)).fetchone()
    assert row == (datetime.date(2026, 12, 20),)


def test_written_opened_date_moves_the_bottle_up_and_gives_advice(
    api_client: TestClient, prefix: str
) -> None:
    written = _open_bottle(api_client, prefix, name="나중에 적을 술")
    dated = _open_bottle(api_client, prefix, "2026-06-01", name="날짜를 아는 술")

    def listed(path: str, **params: str) -> list[dict[str, Any]]:
        return api_client.get(f"{prefix}/bottles/{path}", params=params).json()

    assert [row["id"] for row in listed("drinkable", status="open")] == [
        dated["id"],
        written["id"],
    ]
    api_client.post(f"{written['path']}:opened-on", json={"opened_on": "2026-07-01"})
    assert [row["id"] for row in listed("drinkable", status="open")] == [
        written["id"],
        dated["id"],
    ]
    days = {row["id"]: row["days_open"] for row in listed("drink-soon")}
    assert days[written["id"]] == (local_today() - datetime.date(2026, 7, 1)).days
