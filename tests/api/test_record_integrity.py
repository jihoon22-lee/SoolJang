"""기록 무결성 경계 (v2.0): 시음 연결 구매 삭제 거부, 개봉 잔량, 30일 시음 휴지통·복구."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


def _purchase_with_bottles(
    client: TestClient, prefix: str, *, quantity: int = 2, volume_ml: int = 700
) -> dict[str, Any]:
    product = client.post(
        f"{prefix}/products", json={"name": "무결성 위스키", "skus": [{"volume_ml": volume_ml}]}
    )
    assert product.status_code == 201, product.text
    sku_id = product.json()["skus"][0]["id"]
    purchase = client.post(f"{prefix}/purchases", json={"sku_id": sku_id, "quantity": quantity})
    assert purchase.status_code == 201, purchase.text
    bottles = client.get(f"{prefix}/purchases/{purchase.json()['id']}/bottles").json()
    return {
        "product_id": product.json()["id"],
        "sku_id": sku_id,
        "purchase_id": purchase.json()["id"],
        "bottle_ids": [bottle["id"] for bottle in bottles],
    }


def test_purchase_with_tasted_bottle_cannot_be_deleted_and_keeps_bottles(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix)
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-10-01", "poured_ml": 30},
    )
    assert tasting.status_code == 201, tasting.text

    response = api_client.delete(f"{prefix}/purchases/{setup['purchase_id']}")

    assert response.status_code == 409, response.text
    assert "시음 기록이 있는 병 1개" in response.json()["detail"]
    bottles = api_client.get(f"{prefix}/purchases/{setup['purchase_id']}/bottles").json()
    assert len(bottles) == 2


def test_purchase_whose_tastings_were_deleted_can_still_be_deleted(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1)
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-10-01"},
    ).json()
    assert api_client.delete(f"{prefix}/tastings/{tasting['id']}").status_code == 204
    assert api_client.delete(f"{prefix}/purchases/{setup['purchase_id']}").status_code == 204


def test_open_rejects_zero_or_more_than_volume_remaining(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1, volume_ml=700)
    bottle_id = setup["bottle_ids"][0]

    for remaining in (0, 701):
        response = api_client.post(
            f"{prefix}/bottles/{bottle_id}:open", json={"remaining_ml": remaining}
        )
        assert response.status_code in {409, 422}, response.text
        assert api_client.get(f"{prefix}/bottles/{bottle_id}").json()["status"] == "unopened"

    opened = api_client.post(f"{prefix}/bottles/{bottle_id}:open", json={"remaining_ml": 700})
    assert opened.status_code == 200, opened.text
    assert opened.json()["remaining_ml"] == 700


def test_category_delete_cannot_reassign_products_to_itself(
    api_client: TestClient, prefix: str
) -> None:
    category = api_client.post(f"{prefix}/categories", json={"name": "자기 재배정 주종"}).json()
    product = api_client.post(
        f"{prefix}/products", json={"name": "주종 소속 술", "category_id": category["id"]}
    )
    assert product.status_code == 201, product.text

    response = api_client.delete(
        f"{prefix}/categories/{category['id']}",
        params={"strategy": "reassign", "target_id": category["id"]},
    )

    assert response.status_code in {409, 422}, response.text
    detail = api_client.get(f"{prefix}/products/{product.json()['id']}").json()
    assert detail["category_id"] == category["id"]


def test_recently_deleted_tastings_lists_restorable_records_until_restored(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1)
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-10-01", "rating": 8},
    ).json()
    assert api_client.get(f"{prefix}/tastings/deleted").json() == []
    assert api_client.delete(f"{prefix}/tastings/{tasting['id']}").status_code == 204

    listed = api_client.get(f"{prefix}/tastings/deleted").json()
    assert [item["id"] for item in listed] == [tasting["id"]]
    assert listed[0]["product_name"] == "무결성 위스키"

    restored = api_client.post(f"{prefix}/tastings/{tasting['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert api_client.get(f"{prefix}/tastings/deleted").json() == []


def test_recently_deleted_tastings_hides_records_of_deleted_products(
    api_client: TestClient, prefix: str
) -> None:
    setup = _purchase_with_bottles(api_client, prefix, quantity=1)
    tasting = api_client.post(
        f"{prefix}/tastings",
        json={"bottle_id": setup["bottle_ids"][0], "tasted_on": "2026-10-01"},
    ).json()
    assert api_client.delete(f"{prefix}/tastings/{tasting['id']}").status_code == 204
    assert api_client.delete(f"{prefix}/products/{setup['product_id']}").status_code == 204
    assert api_client.get(f"{prefix}/tastings/deleted").json() == []


def test_purchase_delete_locks_purchase_before_its_bottles(
    api_client: TestClient, prefix: str
) -> None:
    import time
    from concurrent.futures import ThreadPoolExecutor

    import psycopg

    from sooljang.config import get_settings

    setup = _purchase_with_bottles(api_client, prefix, quantity=1)
    url = str(get_settings().database_url).replace("postgresql+psycopg://", "postgresql://")
    with (
        ThreadPoolExecutor(1) as pool,
        psycopg.connect(url) as resize,
        psycopg.connect(url, autocommit=True) as probe,
    ):
        resize.execute("SELECT id FROM purchase WHERE id = %s FOR UPDATE", (setup["purchase_id"],))
        pending = pool.submit(api_client.delete, f"{prefix}/purchases/{setup['purchase_id']}")
        time.sleep(0.6)
        assert not pending.done(), "삭제가 구매 행 잠금을 기다리지 않았다"
        probe.execute(
            "SELECT id FROM bottle WHERE purchase_id = %s FOR UPDATE NOWAIT",
            (setup["purchase_id"],),
        )
        resize.commit()
        response = pending.result(timeout=30)

    assert response.status_code == 204, response.text
