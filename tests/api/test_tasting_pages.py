"""시음 목록 커서 페이지네이션 테스트 (v2.0)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.api.test_tastings import _create_product_with_bottle


def test_tasting_cursor_pagination_walks_all_records(api_client: TestClient, prefix: str) -> None:
    setup = _create_product_with_bottle(api_client, prefix)
    bottle_id = setup["bottles"][0]["id"]
    api_client.post(f"{prefix}/bottles/{bottle_id}:open", json={})

    for day in range(1, 6):
        res = api_client.post(
            f"{prefix}/tastings",
            json={
                "bottle_id": bottle_id,
                "tasted_on": f"2026-10-0{day}",
                "poured_ml": 20,
                "rating": 6 + (day % 4),
            },
        )
        assert res.status_code == 201, res.text

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str | int] = {"bottle_id": bottle_id, "limit": 2}
        if cursor:
            params["cursor"] = cursor
        page = api_client.get(f"{prefix}/tastings", params=params)
        assert page.status_code == 200, page.text
        body = page.json()
        seen.extend(row["id"] for row in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == 5
    assert len(set(seen)) == 5


def test_tasting_list_handles_empty_history_and_validates_limit(
    api_client: TestClient, prefix: str
) -> None:
    setup = _create_product_with_bottle(api_client, prefix)
    bottle_id = setup["bottles"][0]["id"]
    assert api_client.get(f"{prefix}/tastings", params={"bottle_id": bottle_id}).json() == {
        "items": [],
        "next_cursor": None,
    }
    for limit in (0, 101):
        assert api_client.get(f"{prefix}/tastings", params={"limit": limit}).status_code == 422
