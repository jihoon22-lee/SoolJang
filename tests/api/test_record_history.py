"""선택형 상세 변경 이력과 최신 시음 정정 되돌리기의 동작 계약."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from tests.api.test_attachments import _minimal_png
from tests.api.test_import_consistency import _sheet, _upload
from tests.api.test_purchases import _post, _product_with_sku
from tests.api.test_record_integrity import _purchase_with_bottles
from tests.conftest import _database_url


def _history(client: TestClient, path: str) -> list[dict[str, Any]]:
    response = client.get(f"{path}/history", params={"detailed": True})
    assert response.status_code == 200, response.text
    return response.json()


def _revert(client: TestClient, path: str, event: dict[str, Any]) -> int:
    return client.post(
        f"{path}/history/{event['id']}/revert",
        json={"if_unmodified_since": event["record_updated_at"]},
    ).status_code


def test_purchase_and_bottle_detailed_events_keep_the_original_summary_contract(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1)
    purchase = f"{prefix}/purchases/{setup['purchase_id']}"
    bottle = f"{prefix}/bottles/{setup['bottle_ids'][0]}"
    for path in (purchase, bottle):
        assert api_client.get(f"{path}/history").json() == []
        creation = _history(api_client, path)
        assert [row["action"] for row in creation] == ["create"]
        assert creation[0]["id"] and not creation[0]["can_revert"]
        assert creation[0]["record_updated_at"] == api_client.get(path).json()["updated_at"]

    api_client.patch(purchase, json={"quantity": 2, "unit_paid_price": "0"})
    api_client.patch(purchase, json={"quantity": 2})
    both = api_client.get(f"{purchase}/bottles").json()
    second = f"{prefix}/bottles/{both[1]['id']}"
    assert _history(api_client, second)[0]["action"] == "create"
    legacy = api_client.get(f"{purchase}/history").json()
    assert len(legacy) == 1
    assert set(legacy[0]) == {"action", "at", "detail", "labels"}
    assert legacy[0]["detail"] == {"quantity": [1, 2], "unit_paid_price": [None, "0"]}
    api_client.patch(purchase, json={"quantity": 1})
    assert api_client.get(f"{second}/history").status_code == 404
    assert [row["action"] for row in _history(api_client, second)] == ["delete", "create"]

    assert api_client.delete(purchase).status_code == 204
    assert api_client.get(f"{purchase}/history").status_code == 404
    assert _history(api_client, purchase)[0]["action"] == "delete"
    assert _history(api_client, bottle)[0]["action"] == "delete"
    assert api_client.delete(f"{prefix}/products/{setup['product_id']}").status_code == 204
    for path in (purchase, bottle):
        assert api_client.get(f"{path}/history?detailed=true").status_code == 404


def test_split_history_keeps_linked_bottle_identity_and_vendor_corrections(
    api_client: TestClient, prefix: str
) -> None:
    source = _post(api_client, f"{prefix}/vendors", {"name": "첫 구매처"})
    target = _post(api_client, f"{prefix}/vendors", {"name": "통합 구매처"})
    setup = _purchase_with_bottles(api_client, prefix)
    purchase = f"{prefix}/purchases/{setup['purchase_id']}"
    api_client.patch(purchase, json={"vendor_id": source["id"]})
    api_client.post(f"{prefix}/vendors/{source['id']}/merge", json={"target_id": target["id"]})
    merged = _history(api_client, purchase)[0]
    assert merged["detail"]["vendor_id"] == [source["id"], target["id"]]
    assert merged["labels"] == {source["id"]: source["name"], target["id"]: target["name"]}
    response = api_client.post(
        f"{purchase}:split", json={"parts": [{"quantity": 1}, {"quantity": 1}]}
    )
    assert response.status_code == 200
    assert _history(api_client, purchase)[0]["action"] == "split"
    for bottle_id, part in zip(setup["bottle_ids"], response.json(), strict=True):
        created = _history(api_client, f"{prefix}/purchases/{part['id']}")[0]
        assert created["action"] == "create" and created["detail"]["source"] == "split"
        history = _history(api_client, f"{prefix}/bottles/{bottle_id}")
        assert history[0]["action"] == "split"
        assert history[0]["detail"]["purchase_id"] == [setup["purchase_id"], part["id"]]


def test_legacy_and_wishlist_creations_are_recorded_once(
    api_client: TestClient, prefix: str
) -> None:
    wish = _post(api_client, f"{prefix}/wishlist", {"name": "위시 원본"})
    response = api_client.post(f"{prefix}/wishlist/{wish['id']}/convert", json={})
    converted = response.json()["purchase_id"]
    for _ in range(2):
        _upload(api_client, prefix, "commit", _sheet("가져온 원본"))
    purchases = api_client.get(f"{prefix}/purchases").json()
    assert len(purchases) == 2
    for purchase in purchases:
        path = f"{prefix}/purchases/{purchase['id']}"
        source = "wishlist" if purchase["id"] == converted else "legacy"
        paths = [
            path,
            *(f"{prefix}/bottles/{b['id']}" for b in api_client.get(f"{path}/bottles").json()),
        ]
        for record in paths:
            events = _history(api_client, record)
            assert [e["action"] for e in events] == ["create"]
            assert events[0]["detail"]["source"] == source


def test_reverting_the_latest_tasting_edit_keeps_bottle_and_photo_unchanged(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    bottle = f"{prefix}/bottles/{bottle_id}"
    data = {"bottle_id": bottle_id, "tasted_on": "2026-12-01", "poured_ml": 30, "rating": 0}
    tasting = _post(api_client, f"{prefix}/tastings", data)
    path = f"{prefix}/tastings/{tasting['id']}"
    photo = api_client.post(
        f"{prefix}/attachments",
        files={"file": ("note.png", _minimal_png(), "image/png")},
        data={"tasting_session_id": tasting["id"], "kind": "tasting"},
    )
    assert photo.status_code == 201
    initial_bottle = api_client.get(bottle).json()
    change = {
        "note": "늦게 쓴 메모",
        "poured_ml": 50,
        "tasted_on": "2026-12-02",
        "rating": 9,
        "flavor_tags": ["꿀", "꿀", "바닐라"],
        "sensory_profile": {"body": 4},
    }
    corrected = api_client.patch(path, json=change)
    assert corrected.status_code == 200
    assert api_client.patch(path, json=change).status_code == 200
    events = _history(api_client, path)
    assert [event["action"] for event in events] == ["update", "create"]
    event = events[0]
    assert event["can_revert"] and not events[1]["can_revert"]
    assert event["detail"]["rating"] == [0, 9]
    assert event["detail"]["note"] == [None, "늦게 쓴 메모"]
    assert event["detail"]["flavor_tags"] == [[], ["꿀", "바닐라"]]
    assert event["detail"]["sensory_profile"] == [None, {"body": 4}]
    assert _revert(api_client, path, event) == 200
    assert _revert(api_client, path, event) == 409
    fresh = api_client.get(f"{prefix}/tastings").json()["items"][0]
    for key in change:
        assert fresh[key] == tasting[key]
    assert fresh["photo_attachment_id"] == photo.json()["id"]
    assert api_client.get(bottle).json() == initial_bottle
    after = _history(api_client, path)
    assert after[0]["action"] == "revert" and after[0]["detail"]["rating"] == [9, 0]
    assert not any(item["can_revert"] for item in after)


def test_only_the_latest_tasting_edit_can_be_reverted_even_with_a_fresh_timestamp(
    api_client: TestClient, prefix: str
) -> None:
    product, _ = _product_with_sku(api_client, prefix)
    data = {"product_id": product["id"], "tasted_on": "2026-12-02", "rating": 6}
    first = _post(api_client, f"{prefix}/tastings", data)
    second = _post(api_client, f"{prefix}/tastings", data)
    path = f"{prefix}/tastings/{first['id']}"
    other_path = f"{prefix}/tastings/{second['id']}"
    api_client.patch(path, json={"rating": 8})
    api_client.patch(path, json={"note": "두 번째 정정"})
    api_client.patch(other_path, json={"note": "다른 기록"})
    latest, older, created = _history(api_client, path)
    other = _history(api_client, other_path)[0]
    assert not older["can_revert"] and not created["can_revert"]
    assert _revert(api_client, path, older) == 409
    assert _revert(api_client, path, created) == 409
    assert _revert(api_client, path, {**latest, "id": other["id"]}) == 409
    assert api_client.post(f"{path}/history/{latest['id']}/revert", json={}).status_code == 422
    with ThreadPoolExecutor(max_workers=2) as executor:
        pending = [executor.submit(_revert, api_client, path, latest) for _ in range(2)]
        assert sorted(task.result(timeout=15) for task in pending) == [200, 409]
    assert [e["action"] for e in _history(api_client, path)] == [
        "revert",
        "update",
        "update",
        "create",
    ]
    assert _history(api_client, other_path)[0]["can_revert"]


def test_tasting_delete_and_restore_use_versions_and_live_parents(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    tasting = _post(
        api_client,
        f"{prefix}/tastings",
        {"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-11-01"},
    )
    path = f"{prefix}/tastings/{tasting['id']}"
    stale = {"if_unmodified_since": tasting["updated_at"]}
    edited = api_client.patch(path, json={"rating": 9}).json()
    assert api_client.delete(path, params=stale).status_code == 409
    fresh = {"if_unmodified_since": edited["updated_at"]}
    assert api_client.delete(path, params=fresh).status_code == 204
    deleted = _history(api_client, path)
    assert deleted[0]["action"] == "delete" and deleted[0]["can_restore"]
    assert not any(entry["can_revert"] for entry in deleted)
    assert _revert(api_client, path, deleted[1]) == 404
    assert api_client.post(f"{path}/restore", params=fresh).status_code == 409
    version = {"if_unmodified_since": deleted[0]["record_updated_at"]}
    assert api_client.post(f"{path}/restore", params=version).status_code == 200
    assert _history(api_client, path)[0]["action"] == "restore"
    assert api_client.delete(path).status_code == 204
    assert api_client.delete(f"{prefix}/purchases/{setup['purchase_id']}").status_code == 204
    assert api_client.get(f"{path}/history?detailed=true").status_code == 404
    assert api_client.post(f"{path}/restore").status_code == 404


def test_another_owner_cannot_view_or_revert_record_history(
    api_client: TestClient, prefix: str, api_user_id: uuid.UUID
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    tasting = _post(
        api_client,
        f"{prefix}/tastings",
        {"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-12-01"},
    )
    path = f"{prefix}/tastings/{tasting['id']}"
    api_client.patch(path, json={"note": "다른 사용자의 메모"})
    event = _history(api_client, path)[0]
    # 소유자가 바뀐 합성 기록에 대해 기존 ID만 알고 있어도 접근할 수 없다.
    url = _database_url().replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as db:
        db.execute("UPDATE product SET user_id=%s WHERE user_id=%s", (uuid.uuid4(), api_user_id))
    for hidden in (
        path,
        f"{prefix}/purchases/{setup['purchase_id']}",
        f"{prefix}/bottles/{setup['bottle_ids'][0]}",
    ):
        assert api_client.get(f"{hidden}/history?detailed=true").status_code == 404
    assert _revert(api_client, path, event) == 404


def test_revert_rejects_invalid_history_or_a_value_changed_outside_the_edit(
    api_client: TestClient, prefix: str
) -> None:
    product, _ = _product_with_sku(api_client, prefix)
    tasting = _post(
        api_client,
        f"{prefix}/tastings",
        {"product_id": product["id"], "tasted_on": "2026-11-02", "rating": 4},
    )
    path = f"{prefix}/tastings/{tasting['id']}"
    assert api_client.patch(path, json={"rating": 8}).status_code == 200
    event = _history(api_client, path)[0]
    url = _database_url().replace("postgresql+psycopg://", "postgresql://")
    for bad_detail in (
        {"product_id": [None, product["id"]]},
        {"rating": "4"},
        {"rating": [4]},
        {"rating": [4, 6]},
        {"rating": [11, 8]},
    ):
        with psycopg.connect(url) as db:
            db.execute(
                "UPDATE record_event SET detail=%s WHERE id=%s",
                (Jsonb(bad_detail), event["id"]),
            )
        assert _revert(api_client, path, event) == 409
    assert api_client.get(f"{prefix}/tastings").json()["items"][0]["rating"] == 8
    assert [e["action"] for e in _history(api_client, path)] == ["update", "create"]
