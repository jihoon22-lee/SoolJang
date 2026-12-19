"""동일 요청은 결과 재조회만 수행하고 실패·편집·의도적인 두 번째 입력을 구분한다."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sooljang.api.errors import ValidationFailedError
from sooljang.api.pagination import Cursor
from sooljang.api.routes.products import _product_cursor
from sooljang.application.products import SortKey


@pytest.mark.requires_db
def test_same_key_for_three_operations_and_parallel_retries_only_writes_once(
    api_client: TestClient, prefix: str
) -> None:
    headers = {"Idempotency-Key": "synthetic_retry-1"}

    def submit(path: str, body: dict[str, Any]) -> dict[str, Any]:
        result = api_client.post(f"{prefix}/{path}", json=body, headers=headers)
        assert result.status_code == 201, result.text
        return result.json()

    def retry(path: str, body: dict[str, Any], changed: dict[str, Any]) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=3) as pool:
            replies = list(pool.map(lambda _: submit(path, body), range(3)))
        assert replies[1:] == [replies[0], replies[0]]
        assert (
            api_client.post(
                f"{prefix}/{path}", json={**body, **changed}, headers=headers
            ).status_code
            == 409
        )
        return replies[0]

    product = retry(
        "products", {"name": "재시도 시험", "skus": [{"volume_ml": 700}]}, {"name": "다른 이름"}
    )
    sku_id = product["skus"][0]["id"]
    req = {"sku_id": sku_id, "quantity": 1, "unit_paid_price": 70000}
    purchase = retry("purchases", req, {"quantity": 2})
    bottles = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()
    assert len(bottles) == 1
    bottle = bottles[0]["id"]
    assert len(api_client.get(f"{prefix}/purchases").json()) == 1
    tasting_req = {"tasted_on": "2026-12-02", "bottle_id": bottle, "poured_ml": 30}
    tasting = retry("tastings", tasting_req, {"poured_ml": 60})
    assert api_client.get(f"{prefix}/bottles/{bottle}").json()["remaining_ml"] == 670
    assert api_client.get(f"{prefix}/tastings/summary").json()["session_count"] == 1
    assert api_client.delete(f"{prefix}/tastings/{tasting['id']}").status_code == 204
    assert (
        api_client.post(f"{prefix}/tastings", json=tasting_req, headers=headers).status_code == 404
    )
    second = api_client.post(
        f"{prefix}/purchases", json=req, headers={"Idempotency-Key": "retry-2"}
    )
    assert second.status_code == 201 and second.json()["id"] != purchase["id"]


@pytest.mark.requires_db
def test_failed_create_does_not_consume_key(api_client: TestClient, prefix: str) -> None:
    url = f"{prefix}/products"
    key = {"Idempotency-Key": "retry"}
    body: dict[str, Any] = {"name": "등록 다시 시도"}
    for invalid in ["!", "", "a" * 129]:
        assert (
            api_client.post(url, json=body, headers={"Idempotency-Key": invalid}).status_code == 422
        )
    failed = api_client.post(
        url, json={**body, "skus": [{"volume_ml": 100, "barcode": "ABC"}]}, headers=key
    )
    assert failed.status_code == 422
    assert api_client.post(url, json=body, headers=key).status_code == 201


@pytest.mark.parametrize(
    "sort,value",
    [
        ("created_at", "2026-12-03"),
        ("updated_at", 42),
        ("name", False),
        ("abv", "AB"),
        ("purchased_count", 2**66),
        ("vintage", True),
    ],
)
def test_cursor_mismatches_are_rejected(sort: SortKey, value: Any) -> None:
    with pytest.raises(ValidationFailedError, match="cursor"):
        _product_cursor(Cursor(value, uuid.uuid4()).encode(), sort)
