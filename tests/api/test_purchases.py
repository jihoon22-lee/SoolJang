"""구매처·구매 건 API 테스트.

`:split` 이 핵심이다. 레거시 임포트는 한 행을 합성 구매 건 하나로 만들 수밖에 없는데
실제로는 28행이 여러 구매처를 한 셀에 담고 있었다. 사용자가 나중에 쪼갤 수 있어야 임포트한
데이터가 정확해진다.
"""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient


def _post(client: TestClient, path: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _product_with_sku(
    client: TestClient, prefix: str, *, name: str = "테스트 술", volume_ml: int = 700
) -> tuple[dict[str, Any], str]:
    product = _post(
        client, f"{prefix}/products", {"name": name, "skus": [{"volume_ml": volume_ml}]}
    )
    return product, product["skus"][0]["id"]


def _vendor(client: TestClient, prefix: str, name: str, kind: str = "mart") -> dict[str, Any]:
    return _post(client, f"{prefix}/vendors", {"name": name, "kind": kind})


# --- 구매처 -----------------------------------------------------------------


def test_create_and_list_vendors(api_client: TestClient, prefix: str) -> None:
    _vendor(api_client, prefix, "가상마트 1호점")
    _vendor(api_client, prefix, "가상면세점", "duty_free")

    response = api_client.get(f"{prefix}/vendors")

    assert response.status_code == 200
    names = [item["name"] for item in response.json()]
    assert names == ["가상마트 1호점", "가상면세점"]


def test_vendor_purchase_count(api_client: TestClient, prefix: str) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    vendor = _vendor(api_client, prefix, "가상마트")
    for _ in range(2):
        _post(
            api_client,
            f"{prefix}/purchases",
            {"sku_id": sku_id, "vendor_id": vendor["id"], "quantity": 1},
        )

    listed = api_client.get(f"{prefix}/vendors").json()

    assert listed[0]["purchase_count"] == 2


def test_duplicate_vendor_name_returns_conflict(api_client: TestClient, prefix: str) -> None:
    _vendor(api_client, prefix, "가상마트")

    response = api_client.post(f"{prefix}/vendors", json={"name": "가상마트"})

    assert response.status_code == 409
    assert response.json()["type"].endswith("/conflict")


def test_vendor_in_use_cannot_be_deleted(api_client: TestClient, prefix: str) -> None:
    """구매처를 NULL 로 만들면 '어디서 샀는지 모름' 과 구분할 수 없게 된다."""
    _, sku_id = _product_with_sku(api_client, prefix)
    vendor = _vendor(api_client, prefix, "사용 중")
    _post(
        api_client,
        f"{prefix}/purchases",
        {"sku_id": sku_id, "vendor_id": vendor["id"], "quantity": 1},
    )

    response = api_client.delete(f"{prefix}/vendors/{vendor['id']}")

    assert response.status_code == 409
    assert "구매 건" in response.json()["detail"]


def test_unused_vendor_can_be_deleted(api_client: TestClient, prefix: str) -> None:
    vendor = _vendor(api_client, prefix, "미사용")

    assert api_client.delete(f"{prefix}/vendors/{vendor['id']}").status_code == 204
    assert api_client.get(f"{prefix}/vendors").json() == []


def test_update_vendor_kind(api_client: TestClient, prefix: str) -> None:
    vendor = _vendor(api_client, prefix, "가상샵")

    response = api_client.patch(f"{prefix}/vendors/{vendor['id']}", json={"kind": "bottle_shop"})

    assert response.status_code == 200
    assert response.json()["kind"] == "bottle_shop"


def test_merge_vendor_reassigns_purchases_and_deletes_source(
    api_client: TestClient, prefix: str
) -> None:
    source = _vendor(api_client, prefix, "합칠 구매처")
    target = _vendor(api_client, prefix, "남길 구매처")
    _, sku_id = _product_with_sku(api_client, prefix)
    _post(
        api_client,
        f"{prefix}/purchases",
        {"sku_id": sku_id, "vendor_id": source["id"], "quantity": 2},
    )

    response = api_client.post(
        f"{prefix}/vendors/{source['id']}/merge",
        json={"target_id": target["id"]},
    )

    assert response.status_code == 200, response.text
    listed = api_client.get(f"{prefix}/vendors").json()
    assert [vendor["name"] for vendor in listed] == ["남길 구매처"]
    # 원본의 구매 건 1건이 대상으로 옮겨진다.
    assert listed[0]["purchase_count"] == 1


def test_merge_vendor_rejects_self(api_client: TestClient, prefix: str) -> None:
    vendor = _vendor(api_client, prefix, "혼자 있는 구매처")

    response = api_client.post(
        f"{prefix}/vendors/{vendor['id']}/merge", json={"target_id": vendor["id"]}
    )

    assert response.status_code == 409


# --- 구매 건 ----------------------------------------------------------------


def test_same_product_records_multiple_purchases(api_client: TestClient, prefix: str) -> None:
    """엑셀에서 불가능했던 기록. 이 프로젝트의 존재 이유다."""
    product, sku_id = _product_with_sku(api_client, prefix)
    mart = _vendor(api_client, prefix, "가상마트")
    shop = _vendor(api_client, prefix, "가상보틀샵", "bottle_shop")

    _post(
        api_client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "vendor_id": mart["id"],
            "quantity": 2,
            "unit_list_price": "120000",
            "unit_paid_price": "100000",
            "purchased_on": "2026-03-01",
        },
    )
    _post(
        api_client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "vendor_id": shop["id"],
            "quantity": 1,
            "unit_list_price": "130000",
            "unit_paid_price": "128000",
            "purchased_on": "2026-06-15",
        },
    )

    purchases = api_client.get(f"{prefix}/purchases", params={"product_id": product["id"]}).json()

    assert len(purchases) == 2
    assert {item["vendor_name"] for item in purchases} == {"가상마트", "가상보틀샵"}
    assert {item["unit_paid_price"] for item in purchases} == {"100000.00", "128000.00"}
    # 총액은 단가에서 복원된다.
    totals = {item["paid_total"] for item in purchases}
    assert totals == {"200000.00", "128000.00"}


def test_equal_purchase_dates_and_import_times_do_not_repeat_or_skip_rows_across_pages(
    api_client: TestClient, prefix: str
) -> None:
    from sqlalchemy import text

    from sooljang.infrastructure.database.session import get_session_factory

    _, sku_id = _product_with_sku(api_client, prefix)
    url = f"{prefix}/purchases"
    payload = {"sku_id": sku_id, "quantity": 1, "purchased_on": "2026-06-15"}
    ids = [_post(api_client, url, payload)["id"] for _ in range(7)]

    async def same_import_time() -> None:
        async with get_session_factory().begin() as session:
            await session.execute(
                text("UPDATE purchase SET created_at = now() WHERE sku_id = :sku"),
                {"sku": sku_id},
            )

    assert api_client.portal is not None
    api_client.portal.call(same_import_time)
    for size in (2, 3):
        collected = []
        for offset in range(0, len(ids), size):
            page = api_client.get(url, params={"offset": offset, "limit": size})
            assert page.status_code == 200
            collected.extend(row["id"] for row in page.json())
        assert collected == sorted(ids, reverse=True)


def test_bottles_are_created_per_quantity(api_client: TestClient, prefix: str) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 3})
    assert isinstance(purchase["created_at"], str)
    listed = api_client.get(f"{prefix}/purchases").json()
    assert listed[0]["created_at"] == purchase["created_at"]

    bottles = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()

    assert [bottle["label_no"] for bottle in bottles] == [1, 2, 3]
    assert all(bottle["status"] == "unopened" for bottle in bottles)
    assert purchase["bottle_count"] == 3


def test_create_bottles_can_be_disabled(api_client: TestClient, prefix: str) -> None:
    """임포트는 상태별 개수를 직접 지정하므로 자동 생성을 끌 수 있어야 한다."""
    _, sku_id = _product_with_sku(api_client, prefix)

    purchase = _post(
        api_client,
        f"{prefix}/purchases",
        {"sku_id": sku_id, "quantity": 3, "create_bottles": False},
    )

    assert purchase["bottle_count"] == 0


def test_foreign_purchase_requires_fx_rate(api_client: TestClient, prefix: str) -> None:
    """환율 없이 외화 가격만 저장하면 원화 환산을 재현할 수 없다."""
    _, sku_id = _product_with_sku(api_client, prefix)

    response = (
        api_client.post(
            f"{prefix}/purchases",
            {"sku_id": sku_id, "quantity": 1, "currency": "USD", "foreign_unit_price": "46.67"},
        )
        if False
        else api_client.post(
            f"{prefix}/purchases",
            json={
                "sku_id": sku_id,
                "quantity": 1,
                "currency": "USD",
                "foreign_unit_price": "46.67",
            },
        )
    )

    assert response.status_code == 422
    assert response.json()["type"].endswith("/validation")


def test_foreign_purchase_with_rate_is_accepted(api_client: TestClient, prefix: str) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)

    purchase = _post(
        api_client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "quantity": 1,
            "currency": "usd",
            "foreign_unit_price": "46.67",
            "fx_rate": "1431.9",
            "unit_paid_price": "66815.79",
        },
    )

    # 통화 코드는 대문자로 정규화한다.
    assert purchase["currency"] == "USD"
    assert purchase["fx_rate"] == "1431.900000"


def test_foreign_purchase_without_won_price_stores_converted_price(
    api_client: TestClient, prefix: str
) -> None:
    """원화 실구매가를 비우면 외화 단가 × 환율을 저장한다(미상으로 남기지 않는다)."""
    _, sku_id = _product_with_sku(api_client, prefix)

    purchase = _post(
        api_client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "quantity": 1,
            "currency": "JPY",
            "foreign_unit_price": "5980",
            "fx_rate": "9.12",
        },
    )

    assert purchase["unit_paid_price"] == "54537.60"


@pytest.mark.parametrize(
    ("foreign", "rate"),
    [
        ("1e20", "1e10"),
        ("1e999999", "1e999999"),
        ("9999999999", "1000"),
        # 저장 자릿수로 반올림하면 열 범위를 넘는 값.
        ("999999999999.999", "1"),
        ("1", "99999999.9999999"),
    ],
)
def test_foreign_conversion_too_large_to_store_is_rejected(
    api_client: TestClient, prefix: str, foreign: str, rate: str
) -> None:
    """환산값이 저장 범위를 넘으면 500이 아니라 입력 오류로 끝난다."""
    _, sku_id = _product_with_sku(api_client, prefix)

    response = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": sku_id,
            "quantity": 1,
            "currency": "USD",
            "foreign_unit_price": foreign,
            "fx_rate": rate,
        },
    )

    assert response.status_code == 422


@pytest.mark.parametrize("price", ["999999999999.999", "1e13"])
def test_purchase_price_beyond_column_range_is_rejected(
    api_client: TestClient, prefix: str, price: str
) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)

    response = api_client.post(
        f"{prefix}/purchases", json={"sku_id": sku_id, "quantity": 1, "unit_paid_price": price}
    )

    assert response.status_code == 422


def test_unknown_sku_returns_not_found(api_client: TestClient, prefix: str) -> None:
    response = api_client.post(
        f"{prefix}/purchases",
        json={"sku_id": "00000000-0000-0000-0000-0000000000ff", "quantity": 1},
    )

    assert response.status_code == 404


def test_update_purchase_price(api_client: TestClient, prefix: str) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 1})

    response = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}", json={"unit_paid_price": "45000"}
    )

    assert response.status_code == 200
    assert response.json()["unit_paid_price"] == "45000.00"


def test_delete_purchase_also_removes_bottles(api_client: TestClient, prefix: str) -> None:
    product, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 2})

    assert api_client.delete(f"{prefix}/purchases/{purchase['id']}").status_code == 204

    metrics = api_client.get(f"{prefix}/products/{product['id']}").json()["metrics"]
    assert metrics["purchased_count"] == 0
    assert metrics["in_stock_count"] == 0


# --- 구매 건 분할 -------------------------------------------------------------


def test_split_divides_purchase_and_reassigns_bottles(api_client: TestClient, prefix: str) -> None:
    """원본의 병 레코드를 재배치한다. 병을 새로 만들면 시음 기록이 끊긴다."""
    product, sku_id = _product_with_sku(api_client, prefix)
    mart = _vendor(api_client, prefix, "가상마트")
    shop = _vendor(api_client, prefix, "가상보틀샵", "bottle_shop")
    purchase = _post(
        api_client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "quantity": 3,
            "unit_list_price": "100000",
            "unit_paid_price": "90000",
        },
    )
    original_bottles = {
        bottle["id"]
        for bottle in api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
    }

    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={
            "parts": [
                {"quantity": 2, "vendor_id": mart["id"], "unit_paid_price": "85000"},
                {"quantity": 1, "vendor_id": shop["id"], "unit_paid_price": "100000"},
            ]
        },
    )

    assert response.status_code == 200, response.text
    parts = response.json()
    assert [part["quantity"] for part in parts] == [2, 1]
    assert {part["vendor_name"] for part in parts} == {"가상마트", "가상보틀샵"}
    assert {part["unit_paid_price"] for part in parts} == {"85000.00", "100000.00"}
    # 지정하지 않은 필드는 원본을 물려받는다.
    assert all(part["unit_list_price"] == "100000.00" for part in parts)

    moved_bottles: set[str] = set()
    for part in parts:
        bottles = api_client.get(f"{prefix}/purchases/{part['id']}/bottles").json()
        assert len(bottles) == part["quantity"]
        assert [bottle["label_no"] for bottle in bottles] == list(range(1, part["quantity"] + 1))
        moved_bottles.update(bottle["id"] for bottle in bottles)

    # 같은 병 레코드가 이동했을 뿐 새로 만들어지지 않았다.
    assert moved_bottles == original_bottles

    # 원본은 사라지고 제품 수준 병수는 그대로다.
    remaining = api_client.get(f"{prefix}/purchases", params={"product_id": product["id"]}).json()
    assert {item["id"] for item in remaining} == {part["id"] for part in parts}
    metrics = api_client.get(f"{prefix}/products/{product['id']}/metrics").json()
    assert metrics["purchased_count"] == 3
    assert metrics["in_stock_count"] == 3


def test_split_quantity_mismatch_is_rejected(api_client: TestClient, prefix: str) -> None:
    """조각 합계가 다르면 병 레코드와 구매 병수가 어긋난다."""
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 3})

    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={"parts": [{"quantity": 1}, {"quantity": 1}]},
    )

    assert response.status_code == 422
    body = response.json()
    assert "병수 합계" in body["detail"]


def test_split_part_price_beyond_column_range_is_rejected(
    api_client: TestClient, prefix: str
) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 2})

    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={"parts": [{"quantity": 1, "unit_paid_price": "1e13"}, {"quantity": 1}]},
    )

    assert response.status_code == 422


def test_split_requires_at_least_two_parts(api_client: TestClient, prefix: str) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 2})

    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split", json={"parts": [{"quantity": 2}]}
    )

    assert response.status_code == 422


def test_split_of_purchase_without_bottles_creates_them(
    api_client: TestClient, prefix: str
) -> None:
    """임포트가 병을 만들지 않았을 수도 있다. 부족분만 새로 만든다."""
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(
        api_client,
        f"{prefix}/purchases",
        {"sku_id": sku_id, "quantity": 2, "create_bottles": False},
    )

    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={"parts": [{"quantity": 1}, {"quantity": 1}]},
    )

    assert response.status_code == 200, response.text
    for part in response.json():
        bottles = api_client.get(f"{prefix}/purchases/{part['id']}/bottles").json()
        assert len(bottles) == 1


def test_split_explicit_blank_price_is_zero_and_omitted_price_is_inherited(
    api_client: TestClient, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "포인트와 유료 혼합", "skus": [{"volume_ml": 750}]}
    ).json()
    purchase = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": product["skus"][0]["id"],
            "quantity": 2,
            "unit_list_price": "30000",
            "unit_paid_price": "20000",
        },
    ).json()
    response = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={
            "parts": [
                {"quantity": 1, "unit_list_price": None, "unit_paid_price": None},
                {"quantity": 1},
            ]
        },
    )
    assert response.status_code == 200, response.text
    parts = api_client.get(f"{prefix}/purchases").json()
    assert {part["unit_paid_price"] for part in parts} == {None, "20000.00"}
    assert {part["unit_list_price"] for part in parts} == {None, "30000.00"}
    assert sum(part["bottle_count"] for part in parts) == 2


def test_quantity_change_adds_or_removes_only_unopened_bottles(
    api_client: TestClient, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "병수 수정 술", "skus": [{"volume_ml": 500}]}
    ).json()
    purchase = api_client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 3}
    ).json()
    bottles = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
    api_client.post(f"{prefix}/bottles/{bottles[0]['id']}:open", json={})
    api_client.post(f"{prefix}/bottles/{bottles[1]['id']}:open", json={})

    grown = api_client.patch(f"{prefix}/purchases/{purchase['id']}", json={"quantity": 5})
    shrunk = api_client.patch(f"{prefix}/purchases/{purchase['id']}", json={"quantity": 2})
    blocked = api_client.patch(f"{prefix}/purchases/{purchase['id']}", json={"quantity": 1})

    assert grown.json()["bottle_count"] == 5
    assert shrunk.json()["bottle_count"] == 2
    assert blocked.status_code == 409
    remaining = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
    assert [bottle["status"] for bottle in remaining] == ["open", "open"]


def test_purchase_history_records_only_changed_fields(api_client: TestClient, prefix: str) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "이력 술", "skus": [{"volume_ml": 500}]}
    ).json()
    purchase = api_client.post(
        f"{prefix}/purchases",
        json={"sku_id": product["skus"][0]["id"], "quantity": 1, "unit_paid_price": "10000"},
    ).json()

    api_client.patch(
        f"{prefix}/purchases/{purchase['id']}",
        json={"unit_paid_price": "9000", "quantity": 2, "purchased_on": None},
    )
    api_client.patch(f"{prefix}/purchases/{purchase['id']}", json={"quantity": 2})

    history = api_client.get(f"{prefix}/purchases/{purchase['id']}/history").json()

    assert len(history) == 1
    assert history[0]["detail"] == {"unit_paid_price": ["10000", "9000"], "quantity": [1, 2]}


def test_purchase_history_names_vendors_by_their_current_name(
    api_client: TestClient, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "구매처 이력 술", "skus": [{"volume_ml": 500}]}
    ).json()
    vendor = api_client.post(f"{prefix}/vendors", json={"name": "동네 마트"}).json()
    purchase = api_client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 1}
    ).json()

    api_client.patch(f"{prefix}/purchases/{purchase['id']}", json={"vendor_id": vendor["id"]})
    api_client.patch(f"{prefix}/vendors/{vendor['id']}", json={"name": "동네 마트 본점"})

    history = api_client.get(f"{prefix}/purchases/{purchase['id']}/history").json()

    assert history[0]["detail"] == {"vendor_id": [None, vendor["id"]]}
    assert history[0]["labels"] == {vendor["id"]: "동네 마트 본점"}


def test_foreign_purchase_paid_price_must_match_foreign_times_rate(
    api_client: TestClient, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "해외 구매 위스키", "skus": [{"volume_ml": 700}]}
    ).json()
    base = {
        "sku_id": product["skus"][0]["id"],
        "currency": "usd",
        "fx_rate": "1380.5",
        "foreign_unit_price": "49.99",
    }

    created = api_client.post(f"{prefix}/purchases", json=base | {"unit_paid_price": "69012"})
    mismatched = api_client.post(f"{prefix}/purchases", json=base | {"unit_paid_price": "49.99"})
    krw_foreign = api_client.post(f"{prefix}/purchases", json=base | {"currency": "KRW"})

    assert created.status_code == 201, created.text
    assert created.json()["currency"] == "USD"
    assert mismatched.status_code == 422
    assert krw_foreign.status_code == 422


# --- 외화 구매 수정 (D276) ------------------------------------------------------


def _foreign_purchase(client: TestClient, prefix: str) -> dict[str, Any]:
    _, sku_id = _product_with_sku(client, prefix, name="해외 구매 수정 위스키")
    return _post(
        client,
        f"{prefix}/purchases",
        {
            "sku_id": sku_id,
            "quantity": 1,
            "currency": "USD",
            "foreign_unit_price": "46.67",
            "fx_rate": "1431.9",
            "unit_paid_price": "66827",
        },
    )


async def _force_paid_price(purchase_id: str, paid: str) -> None:
    """검사 전 수정·레거시 임포트로 이미 어긋난 기록을 만든다."""
    from sqlalchemy import text

    from sooljang.infrastructure.database.session import get_session_factory

    async with get_session_factory().begin() as session:
        await session.execute(
            text("UPDATE purchase SET unit_paid_price = :paid WHERE id = :id"),
            {"paid": paid, "id": purchase_id},
        )


@pytest.mark.parametrize(
    "patch",
    [
        {"unit_paid_price": "46.67"},
        {"fx_rate": "1500"},
        {"currency": "KRW"},
        {"fx_rate": None},
        {"currency": None},
        {"foreign_unit_price": "1e13"},
    ],
)
def test_patch_rejects_inconsistent_foreign_price_and_keeps_row(
    api_client: TestClient, prefix: str, patch: dict[str, Any]
) -> None:
    purchase = _foreign_purchase(api_client, prefix)

    response = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}", json={"vendor_id": None, **patch}
    )
    stored = api_client.get(f"{prefix}/purchases", params={"sku_id": purchase["sku_id"]}).json()[0]

    assert response.status_code == 422, response.text
    assert response.json()["type"].endswith("/validation")
    assert {key: stored[key] for key in ("currency", "fx_rate", "unit_paid_price")} == {
        "currency": "USD",
        "fx_rate": "1431.900000",
        "unit_paid_price": "66827.00",
    }


def test_patch_adding_foreign_price_without_rate_is_rejected_before_db_check(
    api_client: TestClient, prefix: str
) -> None:
    _, sku_id = _product_with_sku(api_client, prefix)
    purchase = _post(api_client, f"{prefix}/purchases", {"sku_id": sku_id, "quantity": 1})

    response = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}",
        json={"currency": "usd", "foreign_unit_price": "10"},
    )

    assert response.status_code == 422, response.text
    assert "환율" in response.json()["detail"]


def test_patch_changes_rate_with_converted_paid_price_and_logs_it(
    api_client: TestClient, prefix: str
) -> None:
    purchase = _foreign_purchase(api_client, prefix)

    response = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}",
        json={
            "currency": "jpy",
            "fx_rate": "9.12",
            "foreign_unit_price": "5980",
            "unit_paid_price": None,
        },
    )
    history = api_client.get(f"{prefix}/purchases/{purchase['id']}/history").json()

    assert response.status_code == 200, response.text
    assert response.json()["currency"] == "JPY"
    assert response.json()["unit_paid_price"] == "54537.60"
    assert set(history[0]["detail"]) >= {"currency", "fx_rate", "foreign_unit_price"}


def test_patch_switches_foreign_purchase_back_to_krw(api_client: TestClient, prefix: str) -> None:
    purchase = _foreign_purchase(api_client, prefix)

    response = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}",
        json={
            "currency": "KRW",
            "fx_rate": None,
            "foreign_unit_price": None,
            "unit_paid_price": "65000",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["currency"], body["fx_rate"], body["foreign_unit_price"]) == ("KRW", None, None)
    assert body["unit_paid_price"] == "65000.00"


def test_patch_resending_values_keeps_old_mismatched_purchase_editable(
    api_client: TestClient, prefix: str
) -> None:
    purchase = _foreign_purchase(api_client, prefix)
    asyncio.run(_force_paid_price(purchase["id"], "46.67"))
    vendor = _vendor(api_client, prefix, "해외 직구")

    # 이전 웹 수정 폼처럼 실구매가를 그대로 다시 보낸다.
    kept = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}",
        json={"vendor_id": vendor["id"], "unit_paid_price": "46.67", "unit_list_price": "0"},
    )
    changed = api_client.patch(
        f"{prefix}/purchases/{purchase['id']}", json={"unit_paid_price": "50"}
    )

    assert kept.status_code == 200, kept.text
    assert kept.json()["vendor_id"] == vendor["id"]
    assert changed.status_code == 422
