"""빠른 시음 첫 화면은 제한하고 검색·개봉병 우선순위는 전체에서 계산한다."""

import uuid

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.requires_db


def test_pages_search_and_preselection_include_bottles_beyond_first_hundred(
    api_client: TestClient,
    prefix: str,
) -> None:
    def buy(name: str, n: int) -> list[str]:
        prod = api_client.post(
            f"{prefix}/products", json={"name": name, "skus": [{"volume_ml": 700}]}
        ).json()
        purchase = api_client.post(
            f"{prefix}/purchases", json={"sku_id": prod["skus"][0]["id"], "quantity": n}
        ).json()
        return [
            item["id"]
            for item in api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
        ]

    first = buy("A 위스키", 102)
    last = buy("Glenlivet 18", 2)
    url = f"{prefix}/bottles/drinkable"
    response = api_client.get(url)
    assert response.status_code == 200, response.text
    assert len(response.content) < 80000
    rows = response.json()
    assert [row["id"] for row in rows] == first[:100]
    page = api_client.get(url, params={"after_id": rows[-1]["id"]})
    assert page.status_code == 200, page.text
    assert [row["id"] for row in page.json()] == first[100:] + last
    assert [row["id"] for row in api_client.get(url, params={"q": "글렌리벳 18"}).json()] == last
    assert api_client.get(url, params={"q": "글렌리벳 12"}).json() == []
    assert api_client.get(url, params={"after_id": str(uuid.uuid4())}).status_code == 422
    assert api_client.get(url, params={"bottle_id": last[-1]}).json()[0]["id"] == last[-1]
    assert api_client.get(url, params={"limit": 101}).status_code == 422
    assert api_client.get(url, params={"status": "finished"}).status_code == 422
    assert api_client.get(url, params={"status": "open"}).json() == []
    assert (
        api_client.post(
            f"{prefix}/bottles/{last[-1]}:open", json={"opened_on": "2025-01-01"}
        ).status_code
        == 200
    )
    assert api_client.get(url, params={"limit": 1}).json()[0]["id"] == last[-1]
    assert api_client.get(f"{prefix}/bottles/drink-soon").json()[0]["id"] == last[-1]
    assert (
        api_client.get(url, params={"status": "unopened", "after_id": last[-1]}).status_code == 422
    )


def test_one_product_lists_its_open_bottles_before_the_oldest_unopened_one(
    api_client: TestClient, prefix: str
) -> None:
    def product(name: str) -> dict[str, str]:
        row = api_client.post(
            f"{prefix}/products", json={"name": name, "skus": [{"volume_ml": 500}]}
        ).json()
        return {"id": row["id"], "sku": row["skus"][0]["id"]}

    def buy(sku_id: str, day: str) -> list[str]:
        purchase = api_client.post(
            f"{prefix}/purchases", json={"sku_id": sku_id, "quantity": 2, "purchased_on": day}
        ).json()
        rows = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
        return [row["id"] for row in rows]

    beer, other = product("합성 맥주"), product("다른 술")
    newer, older = buy(beer["sku"], "2026-12-10"), buy(beer["sku"], "2026-11-10")
    buy(other["sku"], "2026-10-01")
    assert api_client.post(f"{prefix}/bottles/{newer[1]}:open", json={}).status_code == 200

    url = f"{prefix}/bottles/drinkable"
    rows = api_client.get(url, params={"product_id": beer["id"]}).json()
    assert [row["id"] for row in rows] == [newer[1], *older, newer[0]]
    assert {row["product_id"] for row in rows} == {beer["id"]}
    assert api_client.get(url, params={"product_id": str(uuid.uuid4())}).json() == []


def test_open_bottles_follow_the_last_day_they_were_opened_or_poured(
    api_client: TestClient, prefix: str
) -> None:
    def open_bottle(name: str, opened_on: str | None) -> str:
        prod = api_client.post(
            f"{prefix}/products", json={"name": name, "skus": [{"volume_ml": 700}]}
        ).json()
        purchase = api_client.post(
            f"{prefix}/purchases", json={"sku_id": prod["skus"][0]["id"], "quantity": 1}
        ).json()
        bottle = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]["id"]
        # 안 딴 채 보냈던 병을 되돌리면 연 날을 모르는 열린 병이 된다.
        steps = (
            [("open", {"opened_on": opened_on})] if opened_on else [("gift", {}), ("reopen", {})]
        )
        for action, body in steps:
            response = api_client.post(f"{prefix}/bottles/{bottle}:{action}", json=body)
            assert response.status_code == 200, response.text
        assert response.json()["opened_on"] == opened_on
        return bottle

    def pour(bottle: str, day: str) -> str:
        response = api_client.post(
            f"{prefix}/tastings", json={"bottle_id": bottle, "tasted_on": day, "poured_ml": 30}
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def listed(**params: str | int) -> list[str]:
        rows = api_client.get(
            f"{prefix}/bottles/drinkable", params={"status": "open", **params}
        ).json()
        return [row["id"] for row in rows]

    untouched = open_bottle("가", None)
    poured_later = open_bottle("나", "2026-01-05")
    opened_lately = open_bottle("다", "2026-12-20")
    unknown_but_poured = open_bottle("라", None)
    pour(poured_later, "2026-12-10")
    pour(unknown_but_poured, "2026-11-01")
    last = pour(unknown_but_poured, "2026-12-30")

    order = [unknown_but_poured, opened_lately, poured_later, untouched]
    assert listed() == order
    # 한 쪽씩 이어 읽어도 같은 순서다.
    pages = [listed(limit=1)[0]]
    while page := listed(limit=1, after_id=pages[-1]):
        pages += page
    assert pages == order
    # 먼저 마실 병은 자기 기준으로 다시 줄을 서고, 기준이 모두 같은 병끼리만 이 순서를 따른다.
    soon = [row["id"] for row in api_client.get(f"{prefix}/bottles/drink-soon").json()]
    assert soon[-2:] == [unknown_but_poured, untouched]

    # 지운 기록은 순서에 쓰지 않는다.
    assert api_client.delete(f"{prefix}/tastings/{last}").status_code in {200, 204}
    assert listed() == [opened_lately, poured_later, unknown_but_poured, untouched]
