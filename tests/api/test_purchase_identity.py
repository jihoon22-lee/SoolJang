"""재구매·수정·위시리스트 전환에서 제품, 규격, 가격의 원본을 지킨다."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.test_purchases import _post, _product_with_sku


def test_wishlist_reuses_an_existing_sku_without_replacing_barcode_or_package(
    api_client: TestClient, prefix: str
) -> None:
    product = _post(
        api_client,
        f"{prefix}/products",
        {
            "name": "같은 제품",
            "abv": 46,
            "vintage": 2020,
            "skus": [{"volume_ml": 700, "barcode": "8801234567890", "package_note": "기존 상자"}],
        },
    )
    wish = _post(
        api_client,
        f"{prefix}/wishlist",
        {"name": "같은 제품", "abv": 46, "vintage": 2020, "volume_ml": 700},
    )
    path = f"{prefix}/wishlist/{wish['id']}/convert"
    response = api_client.post(path, json={"quantity": 2, "unit_paid_price": "60000"})
    assert response.status_code == 200, response.text
    assert response.json()["product_id"] == product["id"]
    assert response.json()["sku_id"] == product["skus"][0]["id"]
    assert api_client.post(path, json={}).status_code == 409
    detail = api_client.get(f"{prefix}/products/{product['id']}").json()
    assert detail["skus"] == product["skus"]
    assert detail["metrics"]["in_stock_count"] == 2
    assert detail["metrics"]["paid_total"] == "120000.00"


@pytest.mark.parametrize(
    ("payload", "unit", "total"),
    [
        ({}, None, None),
        ({"unit_paid_price": None}, None, None),
        ({"unit_paid_price": 0}, "0.00", "0.00"),
        ({"unit_paid_price": 60000}, "60000.00", "120000.00"),
    ],
)
def test_wishlist_target_is_never_an_implicit_paid_price(
    api_client: TestClient,
    prefix: str,
    payload: dict[str, Any],
    unit: str | None,
    total: str | None,
) -> None:
    wish = _post(api_client, f"{prefix}/wishlist", {"name": "목표가", "target_price": 90000})
    response = api_client.post(
        f"{prefix}/wishlist/{wish['id']}/convert", json={"quantity": 2, **payload}
    )
    assert response.status_code == 200, response.text
    purchase = api_client.get(f"{prefix}/purchases").json()[0]
    assert purchase["unit_paid_price"] == unit
    assert purchase["paid_total"] == total
    assert api_client.get(f"{prefix}/stats/summary").json()["paid_total"] == total


def test_foreign_wishlist_needs_explicit_krw_or_a_complete_foreign_price(
    api_client: TestClient, prefix: str
) -> None:
    def new_wish(name: str) -> str:
        wish = _post(
            api_client,
            f"{prefix}/wishlist",
            {"name": name, "target_price": "100.00", "currency": "USD"},
        )
        return f"{prefix}/wishlist/{wish['id']}/convert"

    path = new_wish("위시 외화")
    for payload in (
        {},
        {"unit_paid_price": 100},
        {"fx_rate": 1400},
        {"foreign_unit_price": 100},
        {"currency": "KRW", "fx_rate": 1400},
        {"foreign_unit_price": 100, "fx_rate": 1400, "unit_paid_price": 100},
    ):
        response = api_client.post(path, json=payload)
        assert response.status_code == 422, response.text
    assert api_client.get(f"{prefix}/purchases").json() == []
    response = api_client.post(path, json={"foreign_unit_price": "95", "fx_rate": 1400})
    assert response.status_code == 200, response.text
    purchase = api_client.get(f"{prefix}/purchases").json()[0]
    assert purchase["currency"] == "USD" and purchase["unit_paid_price"] == "133000.00"
    assert purchase["foreign_unit_price"] == "95.00" and purchase["fx_rate"] == "1400.000000"
    explicit = api_client.post(
        new_wish("위시 원화"), json={"currency": "KRW", "unit_paid_price": 120000}
    )
    assert explicit.status_code == 200
    latest = api_client.get(f"{prefix}/purchases").json()[0]
    assert latest["currency"] == "KRW" and latest["unit_paid_price"] == "120000.00"


@pytest.mark.parametrize(
    "identity", [{}, {"abv": 40}, {"vintage": 2020}, {"abv": 40, "vintage": 2020}]
)
def test_editing_identity_has_the_same_null_aware_duplicate_guard_as_creation(
    api_client: TestClient, prefix: str, identity: dict[str, Any]
) -> None:
    existing = _post(api_client, f"{prefix}/products", {"name": "ＡＢＣ 山崎", **identity})
    other = _post(api_client, f"{prefix}/products", {"name": "백주", **identity})
    duplicate = {"name": "abc-山崎", **identity}
    assert api_client.post(f"{prefix}/products", json=duplicate).status_code == 409
    changed = api_client.patch(f"{prefix}/products/{other['id']}", json={"name": "abc-山崎"})
    assert changed.status_code == 409
    assert api_client.get(f"{prefix}/products/{other['id']}").json()["name"] == "백주"
    own = api_client.patch(f"{prefix}/products/{existing['id']}", json=duplicate)
    assert own.status_code == 200


def test_identity_edits_include_unchanged_fields_and_cannot_form_an_empty_key(
    api_client: TestClient, prefix: str
) -> None:
    original, _ = _product_with_sku(api_client, prefix, name="정규화 제품")
    other = _post(api_client, f"{prefix}/products", {"name": original["name"], "abv": 40})
    path = f"{prefix}/products/{other['id']}"
    assert api_client.patch(path, json={"abv": None}).status_code == 409
    for invalid in ("   ", "···!", "Ⅷ" * 100):
        assert api_client.post(f"{prefix}/products", json={"name": invalid}).status_code == 422
        assert api_client.patch(path, json={"name": invalid}).status_code == 422
        assert api_client.post(f"{prefix}/wishlist", json={"name": invalid}).status_code == 422
    assert api_client.patch(path, json={"name": None}).status_code == 422


@pytest.mark.parametrize("resource", ["vendors", "producers"])
def test_reusing_removed_name_keeps_the_prior_note_and_explicit_changes(
    api_client: TestClient, prefix: str, resource: str
) -> None:
    path = f"{prefix}/{resource}"
    extra = {"kind": "mart"} if resource == "vendors" else {"country": "일본"}
    newer = {"kind": "bar"} if resource == "vendors" else {"country": "한국"}
    prior = _post(api_client, path, {"name": "다시 쓰는 이름", "note": "기존 메모", **extra})
    assert api_client.delete(f"{path}/{prior['id']}").status_code == 204
    recreated = _post(api_client, path, {"name": prior["name"], **newer})
    assert recreated["id"] == prior["id"]
    assert recreated["note"] == prior["note"]
    assert newer.items() <= recreated.items()
    assert api_client.post(path, json={"name": prior["name"]}).status_code == 409
    assert len(api_client.get(path).json()) == 1


def test_entering_an_old_producer_name_on_product_creation_reuses_the_original(
    api_client: TestClient, prefix: str
) -> None:
    path = f"{prefix}/producers"
    prior = _post(api_client, path, {"name": "TEST", "note": "과거 메모"})
    assert api_client.delete(f"{path}/{prior['id']}").status_code == 204
    item = _post(api_client, f"{prefix}/products", {"name": "새 제품", "producer_name": "test"})
    assert item["producer_id"] == prior["id"]
    assert api_client.get(path).json()[0]["note"] == "과거 메모"


def test_producer_rename_and_merge_keep_current_product_links_consistent(
    api_client: TestClient, prefix: str
) -> None:
    path = f"{prefix}/producers"
    for invalid in ({"name": "  "}, {"name": "A", "website": "경로만"}):
        assert api_client.post(path, json=invalid).status_code == 422
    first = _post(api_client, path, {"name": "A", "website": " https://example.org/a "})
    second = _post(api_client, path, {"name": "B", "website": None})
    assert first["website"] == "https://example.org/a"
    assert second["website"] is None
    target = f"{path}/{first['id']}"
    product = _post(
        api_client, f"{prefix}/products", {"name": "A 제품", "producer_id": first["id"]}
    )
    for name in (None, "   "):
        assert api_client.patch(target, json={"name": name}).status_code == 422
    assert api_client.patch(target, json={"name": "b"}).status_code == 409
    renamed = api_client.patch(target, json={"name": "  A2 ", "website": "  "})
    assert renamed.json()["name"] == "A2" and renamed.json()["website"] is None
    assert api_client.patch(target, json={"note": "메모"}).status_code == 200
    assert api_client.post(f"{target}/merge", json={"target_id": first["id"]}).status_code == 409
    merged = api_client.post(f"{target}/merge", json={"target_id": second["id"]})
    assert merged.json()["moved_products"] == 1
    assert api_client.patch(target, json={"note": "사라짐"}).status_code == 404
    assert api_client.delete(target).status_code == 404
    assert api_client.post(f"{target}/merge", json={"target_id": second["id"]}).status_code == 404
    assert api_client.get(path).json()[0]["product_count"] == 1
    assert api_client.delete(f"{path}/{second['id']}").status_code == 204
    assert api_client.get(f"{prefix}/products/{product['id']}").json()["producer_id"] is None


def test_invalid_vendor_corrections_preserve_the_existing_name_and_kind(
    api_client: TestClient, prefix: str
) -> None:
    path = f"{prefix}/vendors"
    assert api_client.post(path, json={"name": "   "}).status_code == 422
    vendor = _post(api_client, path, {"name": "구매처 예시", "kind": "gift"})
    for invalid in ({"name": "   "}, {"name": None}, {"kind": None}):
        assert api_client.patch(f"{path}/{vendor['id']}", json=invalid).status_code == 422
    assert api_client.get(path).json() == [vendor]


def test_wishlist_edits_keep_references_and_do_not_revive_deleted_entries(
    api_client: TestClient, prefix: str
) -> None:
    path = f"{prefix}/wishlist"
    item = _post(api_client, path, {"name": "위시 확인", "reference_urls": ["https://example.org"]})
    link = f"{path}/{item['id']}"
    for invalid in (
        {"name": None},
        {"name": "!?"},
        {"currency": None},
        {"reference_urls": ["https://example.org/" + "x" * 2000]},
    ):
        assert api_client.patch(link, json=invalid).status_code == 422
    response = api_client.patch(
        link,
        json={"name": "  선물 후보 ", "currency": "usd", "reference_urls": None, "archived": True},
    )
    assert response.json()["currency"] == "USD" and response.json()["reference_urls"] == []
    assert api_client.get(path).json() == []
    assert (
        api_client.get(path, params={"include_archived": True, "q": "선물"}).json()[0]["name"]
        == "선물 후보"
    )
    assert api_client.patch(link, json={"archived": False}).status_code == 200
    assert api_client.delete(link).status_code == 204
    assert api_client.get(path, params={"include_archived": True}).json() == []
    assert api_client.delete(link).status_code == 404
    assert api_client.patch(link, json={"name": "복구 불가"}).status_code == 404
    assert api_client.post(f"{link}/convert", json={}).status_code == 404


def test_conversion_preserves_explicit_vendor_category_and_unrecorded_amount(
    api_client: TestClient, prefix: str
) -> None:
    wish = _post(api_client, f"{prefix}/wishlist", {"name": "위시 구매", "target_price": "90000"})
    vendor = _post(api_client, f"{prefix}/vendors", {"name": "위시 구매처"})
    category = _post(api_client, f"{prefix}/categories", {"name": "위시 주종"})
    converted = api_client.post(
        f"{prefix}/wishlist/{wish['id']}/convert",
        json={"category_id": category["id"], "vendor_id": vendor["id"], "currency": "KRW"},
    )
    assert converted.status_code == 200
    product = api_client.get(f"{prefix}/products/{converted.json()['product_id']}").json()
    assert product["category_id"] == category["id"] and product["metrics"]["avg_paid_price"] is None
    purchases = api_client.get(f"{prefix}/purchases", params={"vendor_id": vendor["id"]}).json()
    assert len(purchases) == 1 and purchases[0]["unit_paid_price"] is None
