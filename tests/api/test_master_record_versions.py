"""보관 장소·태그·규격·병 상태가 바뀐 뒤 도착한 요청을 실제 API로 검증한다."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from tests.api.test_record_integrity import _purchase_with_bottles


@pytest.mark.parametrize("resource", ["tags", "storage-locations"])
def test_concurrent_names_are_unique_and_invalid_edits_are_rejected(
    api_client: TestClient, prefix: str, resource: str
) -> None:
    path = f"{prefix}/{resource}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(lambda _: api_client.post(path, json={"name": " 공통 "}), range(2)))
    assert sorted(r.status_code for r in replies) == [201, 409]
    target = next(r.json()["id"] for r in replies if r.status_code == 201)
    url = f"{path}/{target}"
    assert api_client.post(path, json={"name": "   "}).status_code == 422
    assert api_client.post(path, json={"name": "두 번째"}).status_code == 201
    assert api_client.patch(url, json={"name": "두 번째"}).status_code == 409
    assert api_client.patch(url, json={"name": "   "}).status_code == 422
    if resource == "storage-locations":
        assert api_client.patch(url, json={"name": None}).status_code == 422
        assert api_client.patch(url, json={"kind": None}).status_code == 422
    else:
        assert api_client.patch(url, json={"name": "###"}).status_code == 422
    assert api_client.patch(url, json={"name": "변경"}).json()["name"] == "변경"
    assert api_client.delete(url).status_code == 204
    assert api_client.patch(url, json={"name": "복귀"}).status_code == 404
    assert api_client.delete(url).status_code == 404


def test_changing_master_data_keeps_counts_and_does_not_leave_stale_bottle_links(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    product = f"{prefix}/products/{setup['product_id']}"
    tag = api_client.post(f"{prefix}/tags", json={"name": "라임", "color": "green"}).json()
    assert api_client.patch(product, json={"tag_names": ["라임"]}).status_code == 200
    tag_url = f"{prefix}/tags/{tag['id']}"
    changed = api_client.patch(tag_url, json={"color": None}).json()
    assert changed["product_count"] == 1 and changed["color"] is None
    assert api_client.delete(tag_url).status_code == 204
    assert api_client.get(product).json()["tags"] == []
    loc = api_client.post(f"{prefix}/storage-locations", json={"name": "선반"}).json()
    loc_url = f"{prefix}/storage-locations/{loc['id']}"
    path = f"{prefix}/bottles/{setup['bottle_ids'][0]}"
    assert (
        api_client.patch(
            f"{path}/location", json={"storage_location_id": str(uuid.uuid4())}
        ).status_code
        == 404
    )
    body = {"storage_location_id": loc["id"]}
    assert api_client.patch(f"{path}/location", json=body).status_code == 200
    assert api_client.patch(f"{path}/location", json=body).status_code == 200
    assert api_client.patch(loc_url, json={"note": "여름"}).json()["in_stock_count"] == 1
    assert api_client.delete(loc_url).status_code == 204
    assert api_client.get(path).json()["storage_location_id"] is None
    assert api_client.patch(f"{path}/location", json=body).status_code == 404
    history = api_client.get(f"{path}/history?detailed=true").json()
    assert sum(event["action"] == "move" for event in history) == 2


def test_stale_tabs_cannot_change_bottle_state_or_delete_a_revised_purchase(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle = f"{prefix}/bottles/{setup['bottle_ids'][0]}"
    first = api_client.get(bottle).json()
    version = {"if_unmodified_since": first["updated_at"]}
    opened = api_client.post(f"{bottle}:open", json=version)
    assert opened.status_code == 200 and opened.json()["updated_at"] != first["updated_at"]
    for action in ("open", "finish", "gift", "sell", "reopen", "unopen"):
        path = f"{bottle}:{action}"
        result = (
            api_client.post(path, params=version)
            if action in ("reopen", "unopen")
            else api_client.post(path, json=version)
        )
        assert result.status_code == 409 and "stale-version" in result.text, result.text
    assert api_client.patch(f"{bottle}/location", json=version).status_code == 409
    assert api_client.get(bottle).json()["status"] == "open"
    purchase = f"{prefix}/purchases/{setup['purchase_id']}"
    product = f"{prefix}/products/{setup['product_id']}"
    for path, patch in ((purchase, {"unit_paid_price": "25000"}), (product, {"note": "새 메모"})):
        revision = {"if_unmodified_since": api_client.get(path).json()["updated_at"]}
        assert api_client.patch(path, json=patch).status_code == 200
        assert api_client.delete(path, params=revision).status_code == 409
        if path == purchase:
            parts = {"parts": [{"quantity": 1}, {"quantity": 1}]}
            assert api_client.post(f"{path}:split", json=parts | revision).status_code == 409
        else:
            assert api_client.patch(f"{path}/cover", json=revision).status_code == 409
    assert api_client.get(product).json()["note"] == "새 메모"
    assert api_client.get(purchase).json()["quantity"] == 2


def test_stale_sku_may_not_overwrite_or_remove_the_new_volume(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    sku = api_client.post(
        f"{prefix}/products/{setup['product_id']}/skus", json={"volume_ml": 350}
    ).json()
    path = f"{prefix}/skus/{sku['id']}"
    version = {"if_unmodified_since": sku["updated_at"]}
    fresh = api_client.patch(path, json=version | {"volume_ml": 400})
    assert fresh.status_code == 200, fresh.text
    assert api_client.patch(path, json=version | {"volume_ml": 500}).status_code == 409
    assert api_client.delete(path, params=version).status_code == 409
    assert (
        api_client.delete(
            path, params={"if_unmodified_since": fresh.json()["updated_at"]}
        ).status_code
        == 204
    )
