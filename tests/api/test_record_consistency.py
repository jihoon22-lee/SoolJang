"""기록을 수정·복구하는 사이에 원본이 달라진 경우의 회귀 테스트."""

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.api.test_record_integrity import _purchase_with_bottles
from tests.conftest import _database_url


def test_shrink_rechecks_the_bottle_opened_while_waiting(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    path = f"{prefix}/purchases/{setup['purchase_id']}"
    opened_id = setup["bottle_ids"][1]
    url = _database_url().replace("postgresql+psycopg://", "postgresql://")
    with ThreadPoolExecutor(max_workers=1) as executor, psycopg.connect(url) as opening:
        # 개봉 처리 중인 병을 이전 상태로 판단해 삭제하는 경합을 두 세션으로 재현한다.
        opening.execute(
            "UPDATE bottle SET status='open', opened_on='2026-12-01', remaining_ml=700 WHERE id=%s",
            (opened_id,),
        )
        pending = executor.submit(api_client.patch, path, json={"quantity": 1})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            waiting = opening.execute(
                "SELECT EXISTS(SELECT FROM pg_stat_activity WHERE pg_backend_pid() "
                "= ANY(pg_blocking_pids(pid)))"
            ).fetchone()
            if waiting and waiting[0]:
                break
            opening.execute("SELECT pg_stat_clear_snapshot()")
            time.sleep(0.02)
        else:
            pytest.fail("수량 변경이 개봉 처리 중인 병 행을 기다리지 않았습니다")
        opening.commit()
        response = pending.result(timeout=10)
    assert response.status_code == 200, response.text
    assert response.json()["quantity"] == response.json()["bottle_count"] == 1
    assert [b["id"] for b in api_client.get(f"{path}/bottles").json()] == [opened_id]
    assert api_client.get(f"{prefix}/bottles/{opened_id}").json()["status"] == "open"


def test_bottle_volume_always_matches_its_purchase_even_when_one_product_has_multiple_skus(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1, volume_ml=350)
    sku = api_client.post(
        f"{prefix}/products/{setup['product_id']}/skus", json={"volume_ml": 1000}
    ).json()
    purchase = api_client.post(f"{prefix}/purchases", json={"sku_id": sku["id"]}).json()
    listed = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]
    path = f"{prefix}/bottles/{listed['id']}"
    for data in (
        listed,
        api_client.get(path).json(),
        api_client.post(f"{path}:open", json={}).json(),
    ):
        assert data["volume_ml"] == 1000 and data["sku_id"] == sku["id"]
    all_bottles = api_client.get(f"{prefix}/bottles").json()
    assert {b["sku_id"]: b["volume_ml"] for b in all_bottles} == {
        setup["sku_id"]: 350,
        sku["id"]: 1000,
    }


def test_deleted_purchase_hides_and_blocks_its_deleted_tasting(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    path = f"{prefix}/tastings"
    tasting = api_client.post(
        path, json={"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-12-01", "rating": 9}
    ).json()
    assert api_client.delete(f"{path}/{tasting['id']}").status_code == 204
    assert api_client.delete(f"{prefix}/purchases/{setup['purchase_id']}").status_code == 204
    assert api_client.get(f"{path}/deleted").json() == []
    assert api_client.post(f"{path}/{tasting['id']}/restore").status_code == 404
    assert api_client.get(f"{path}/summary").json()["session_count"] == 0
    assert api_client.get(f"{prefix}/exports/collection").json()["tastings"] == []


def test_restoring_non_bottle_tastings_preserves_product_and_sku(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    path = f"{prefix}/tastings"
    ids = []
    for key in ("product_id", "sku_id"):
        tasting = api_client.post(
            path, json={key: setup[key], "tasted_on": "2026-12-01", "rating": 0}
        ).json()
        ids.append(tasting["id"])
        assert api_client.delete(f"{path}/{tasting['id']}").status_code == 204

    pages = [
        api_client.get(f"{path}/deleted", params={"limit": 1, "offset": i}).json() for i in range(3)
    ]
    assert [[t["id"] for t in page] for page in pages] == [[ids[1]], [ids[0]], []]
    for tasting_id, sku_id in zip(ids, [None, setup["sku_id"]], strict=True):
        restored = api_client.post(f"{path}/{tasting_id}/restore")
        assert restored.status_code == 200
        assert restored.json()["sku_id"] == sku_id
        assert restored.json()["product_id"] == setup["product_id"]
        assert restored.json()["rating"] == 0
        assert api_client.post(f"{path}/{tasting_id}/restore").status_code == 404


def test_unknown_remaining_is_not_replaced_with_capacity_on_a_new_pour(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    api_client.post(f"{path}:finish", json={"finished_on": "2026-11-30"})
    reopened = api_client.post(f"{path}:reopen").json()
    assert reopened["remaining_ml"] is None
    tasting = {"bottle_id": bottle_id, "tasted_on": "2026-12-01", "poured_ml": 50}
    assert api_client.post(f"{prefix}/tastings", json=tasting).status_code == 201
    assert api_client.get(path).json()["remaining_ml"] is None
    impossible = api_client.post(f"{prefix}/tastings", json={**tasting, "poured_ml": 701})
    assert impossible.status_code == 409
    assert api_client.get(path).json()["remaining_ml"] is None
    assert api_client.get(f"{prefix}/tastings/summary").json()["total_poured_ml"] == 50


def test_past_tasting_on_an_empty_bottle_cannot_exceed_its_actual_volume(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1, volume_ml=350)
    larger = api_client.post(
        f"{prefix}/products/{setup['product_id']}/skus", json={"volume_ml": 1000}
    ).json()
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    endpoint = f"{prefix}/tastings"
    when = "2026-11-03"
    data = {"bottle_id": bottle_id, "tasted_on": when, "poured_ml": 351}
    assert api_client.post(endpoint, json=data).status_code == 409
    assert api_client.get(path).json()["status"] == "unopened"
    finished = api_client.post(f"{path}:finish", json={"finished_on": when}).json()
    previous = api_client.get(f"{path}/history").json()
    for payload in (data, {**data, "sku_id": larger["id"], "tasted_on": "2026-11-01"}):
        rejected = api_client.post(endpoint, json=payload)
        assert rejected.status_code == 409
        assert "350ml" in rejected.json()["detail"]
    assert api_client.get(path).json() == finished
    assert api_client.get(f"{path}/history").json() == previous
    assert api_client.get(f"{endpoint}/summary").json()["session_count"] == 0
    valid = api_client.post(endpoint, json={**data, "poured_ml": 350})
    assert valid.status_code == 201
    assert api_client.get(path).json()["remaining_ml"] == 0
    edit = f"{endpoint}/{valid.json()['id']}"
    assert api_client.patch(edit, json={"poured_ml": 351}).status_code == 422
    assert api_client.get(f"{endpoint}/summary").json()["total_poured_ml"] == 350


def test_untracked_purchase_keeps_no_bottles_when_resized_until_explicit_split(
    api_client: TestClient, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "수량만 등록", "skus": [{"volume_ml": 350}]}
    ).json()
    untracked = api_client.post(
        f"{prefix}/purchases",
        json={"sku_id": product["skus"][0]["id"], "quantity": 3, "create_bottles": False},
    ).json()
    path = f"{prefix}/purchases/{untracked['id']}"
    for quantity in (2, 4):
        updated = api_client.patch(path, json={"quantity": quantity})
        assert updated.status_code == 200
        assert updated.json()["quantity"] == quantity and updated.json()["bottle_count"] == 0
        assert api_client.get(f"{path}/bottles").json() == []
        summary = api_client.get(f"{prefix}/stats/summary").json()
        assert summary["purchased_count"] == quantity and summary["in_stock_count"] == 0
    changes = api_client.get(f"{path}/history").json()
    assert [row["detail"] for row in changes] == [{"quantity": [2, 4]}, {"quantity": [3, 2]}]
    split = api_client.post(f"{path}:split", json={"parts": [{"quantity": 1}, {"quantity": 3}]})
    assert split.status_code == 200
    assert [part["bottle_count"] for part in split.json()] == [1, 3]


def test_partial_tracking_removes_only_untracked_quantity_before_any_live_bottle(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=2)
    path = f"{prefix}/purchases/{setup['purchase_id']}"
    tasted_id, untouched_id = setup["bottle_ids"]
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": tasted_id, "tasted_on": "2026-11-01", "poured_ml": 25},
    ).json()
    # 과거 버전이 수량 5개 중 2개만 개별 병으로 관리하던 사례.
    url = _database_url().replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as db:
        db.execute("UPDATE purchase SET quantity=5 WHERE id=%s", (setup["purchase_id"],))
    for quantity, tracked in ((4, 2), (6, 4), (4, 4), (2, 2)):
        response = api_client.patch(path, json={"quantity": quantity})
        assert response.status_code == 200
        assert response.json()["bottle_count"] == tracked
        bottles = api_client.get(f"{path}/bottles").json()
        assert [b["id"] for b in bottles[:2]] == [tasted_id, untouched_id]
        assert bottles[0]["remaining_ml"] == 675
    assert api_client.post(f"{prefix}/bottles/{untouched_id}:open", json={}).status_code == 200
    assert api_client.patch(path, json={"quantity": 1}).status_code == 409
    assert api_client.get(path).json()["quantity"] == 2
    assert [row["id"] for row in api_client.get(f"{prefix}/tastings").json()["items"]] == [
        tasting["id"]
    ]


def test_backdated_last_pour_uses_the_latest_active_tasting_date(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    for day, poured in (("10", 650), ("13", None), ("06", 50)):
        response = api_client.post(
            f"{prefix}/tastings",
            json={"bottle_id": bottle_id, "tasted_on": f"2026-12-{day}", "poured_ml": poured},
        )
        assert response.status_code == 201, response.text
        if day == "13":
            assert (
                api_client.delete(f"{prefix}/tastings/{response.json()['id']}").status_code == 204
            )
    data = api_client.get(path).json()
    assert (data["opened_on"], data["finished_on"]) == ("2026-12-06", "2026-12-10")
    assert (data["status"], data["remaining_ml"]) == ("finished", 0)
    assert api_client.get(f"{prefix}/tastings/summary").json()["total_poured_ml"] == 700


def test_stale_tasting_and_remaining_edits_do_not_overwrite_another_device(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    bottle_path = f"{prefix}/bottles/{bottle_id}"
    first = api_client.post(
        f"{bottle_path}:open", json={"opened_on": "2026-11-30", "remaining_ml": 350}
    ).json()
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": bottle_id, "tasted_on": "2026-12-01", "poured_ml": 30, "rating": 5},
    ).json()
    stale = api_client.post(
        f"{bottle_path}:remaining",
        json={"remaining_ml": 350, "if_unmodified_since": first["updated_at"]},
    )
    assert stale.status_code == 409
    assert stale.json()["type"].endswith("/stale-version")
    current = api_client.get(bottle_path).json()
    assert current["remaining_ml"] == 320
    saved = api_client.post(
        f"{bottle_path}:remaining",
        json={"remaining_ml": 310, "if_unmodified_since": current["updated_at"]},
    )
    assert saved.status_code == 200 and saved.json()["remaining_ml"] == 310
    path = f"{prefix}/tastings/{tasting['id']}"
    version = {"if_unmodified_since": tasting["updated_at"]}
    first_edit = api_client.patch(path, json={**version, "rating": 8, "flavor_tags": ["바닐라"]})
    assert first_edit.status_code == 200
    assert (
        api_client.patch(path, json={**version, "rating": 5, "note": "늦은 수정"}).status_code
        == 409
    )
    fresh = api_client.patch(
        path, json={"if_unmodified_since": first_edit.json()["updated_at"], "note": "새 메모"}
    )
    assert fresh.status_code == 200
    assert fresh.json()["rating"] == 8 and fresh.json()["flavor_tags"] == ["바닐라"]
    assert fresh.json()["note"] == "새 메모"
    assert api_client.get(bottle_path).json()["remaining_ml"] == 310


def test_purchase_and_product_edits_compare_the_version_that_was_displayed(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    purchase = f"{prefix}/purchases/{setup['purchase_id']}"
    product = f"{prefix}/products/{setup['product_id']}"
    for path, first, second in [
        (purchase, {"unit_paid_price": "40000"}, {"quantity": 4}),
        (product, {"tag_names": ["내 태그"]}, {"note": "오래된 메모"}),
    ]:
        initial = api_client.get(path)
        assert initial.status_code == 200
        version = {"if_unmodified_since": initial.json()["updated_at"]}
        saved = api_client.patch(path, json=first | version)
        assert saved.status_code == 200
        assert saved.json()["updated_at"] != initial.json()["updated_at"]
        assert api_client.patch(path, json=second | version).status_code == 409
    assert api_client.get(purchase).json()["quantity"] == 2
    assert api_client.get(product).json()["note"] is None
    assert api_client.delete(purchase).status_code == 204
    assert api_client.get(purchase).status_code == 404


def test_ending_a_bottle_cannot_precede_an_active_tasting(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    assert api_client.post(f"{path}:remaining", json={"remaining_ml": 100}).status_code == 409
    assert api_client.post(f"{path}:reopen").status_code == 409
    api_client.post(f"{path}:open", json={"opened_on": "2026-12-01"})
    assert api_client.post(f"{path}:reopen").status_code == 409
    tasting = api_client.post(
        f"{prefix}/tastings", json={"bottle_id": bottle_id, "tasted_on": "2026-12-10"}
    ).json()
    assert api_client.post(f"{path}:unopen").status_code == 409
    for action, field in (("finish", "finished_on"), ("gift", "on"), ("sell", "on")):
        early = api_client.post(f"{path}:{action}", json={field: "2026-12-06"})
        assert early.status_code == 409 and "마지막 시음일" in early.json()["detail"]
    assert api_client.post(f"{path}:finish", json={"finished_on": "2026-12-11"}).status_code == 200
    for action in ("finish", "gift"):
        assert api_client.post(f"{path}:{action}", json={}).status_code == 409
    assert (
        api_client.post(
            f"{prefix}/tastings", json={"bottle_id": bottle_id, "tasted_on": "2026-12-12"}
        ).status_code
        == 409
    )
    edit = f"{prefix}/tastings/{tasting['id']}"
    assert api_client.patch(edit, json={"tasted_on": None}).status_code == 422
    for day in ("2026-11-30", "2026-12-12"):
        assert api_client.patch(edit, json={"tasted_on": day}).status_code == 409
    assert api_client.patch(edit, json={"tasted_on": "2026-12-05"}).status_code == 200
    assert api_client.patch(edit, json={"flavor_tags": None}).json()["flavor_tags"] == []
    assert api_client.get(path).json()["finished_on"] == "2026-12-11"


def test_restoring_a_tasting_after_reversing_open_requires_review(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    tasting = api_client.post(
        f"{prefix}/tastings", json={"bottle_id": bottle_id, "tasted_on": "2026-12-05"}
    ).json()
    edit = f"{prefix}/tastings/{tasting['id']}"
    assert api_client.delete(edit).status_code == 204
    assert api_client.delete(edit).status_code == 404
    assert api_client.patch(edit, json={"note": "이미 삭제됨"}).status_code == 404
    assert api_client.post(f"{path}:unopen").status_code == 200
    assert not api_client.get(f"{edit}/history?detailed=true").json()[0]["can_restore"]
    assert api_client.post(f"{edit}/restore").status_code == 409
    api_client.post(f"{path}:open", json={"opened_on": "2026-12-06"})
    assert not api_client.get(f"{edit}/history?detailed=true").json()[0]["can_restore"]
    assert api_client.post(f"{edit}/restore").status_code == 409
    assert api_client.post(f"{path}:unopen").status_code == 200
    api_client.post(f"{path}:open", json={"opened_on": "2026-12-01"})
    assert api_client.get(f"{edit}/history?detailed=true").json()[0]["can_restore"]
    assert api_client.post(f"{edit}/restore").status_code == 200


def test_tasting_range_filters_and_disposed_bottle_preserve_the_valid_session(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    bottle_id = setup["bottle_ids"][0]
    path = f"{prefix}/bottles/{bottle_id}"
    record = {"bottle_id": bottle_id, "tasted_on": "2026-12-05", "poured_ml": 30}
    assert api_client.post(f"{prefix}/tastings", json=record).status_code == 201
    assert api_client.post(f"{path}:gift", json={"on": "2026-12-01"}).status_code == 409
    assert api_client.post(f"{path}:gift", json={"on": "2026-12-10"}).status_code == 200
    assert api_client.post(f"{path}:sell", json={"on": "2026-12-11"}).status_code == 409
    assert api_client.post(f"{prefix}/tastings", json=record).status_code == 409
    params = {
        "product_id": setup["product_id"],
        "sku_id": setup["sku_id"],
        "tasted_on_min": "2026-12-01",
        "tasted_on_max": "2026-12-10",
    }
    summary = f"{prefix}/tastings/summary"
    assert api_client.get(summary, params=params).json()["session_count"] == 1
    assert (
        api_client.get(summary, params=params | {"tasted_on_min": "2026-12-20"}).status_code == 422
    )
    query = {"product_id": setup["product_id"], "in_stock": False}
    assert api_client.get(f"{prefix}/bottles", params=query).json()[0]["id"] == bottle_id
