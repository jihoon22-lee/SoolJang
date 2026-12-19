"""현재 표시된 첫 페이지와 전체 내보내기/진단 모수를 구분한다."""

import csv
import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from sooljang.config import get_settings
from sooljang.infrastructure.database.models import Bottle, BottleStatus, Product, Purchase, Sku
from sooljang.infrastructure.database.session import get_session_factory
from tests.api.test_attachments import _upload

pytestmark = pytest.mark.requires_db


def test_full_filtered_csv_and_quality_totals_outlast_first_page(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    async def seed() -> None:
        async with get_session_factory().begin() as session:
            for i in range(121):
                name = f"셀러 제품 {i:03}"
                prod = Product(
                    user_id=api_user_id,
                    name=name,
                    normalized_name=name,
                    personal_rating=9 if i < 101 else 6,
                )
                sku = Sku(user_id=api_user_id, product=prod, volume_ml=700)
                purchase = Purchase(user_id=api_user_id, sku=sku, quantity=1)
                session.add(purchase)

    assert api_client.portal
    api_client.portal.call(seed)
    seen = set()
    for offset in (0, 30, 60, 90, 120, 150):
        response = api_client.get(f"{prefix}/quality", params={"limit": 30, "offset": offset})
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["totals"]["missing_price"] == 121
        assert result["totals"]["missing_category"] == 121
        assert result["totals"]["missing_volume"] == 0
        assert len(result["missing_price"]) == max(0, min(121 - offset, 30))
        seen.update(row["id"] for row in result["missing_price"])
    assert len(seen) == 121
    exported = api_client.get(
        f"{prefix}/exports/cellar.csv",
        params={"q": "셀러", "rating_min": 8, "sort": "name", "order": "desc"},
    )
    assert exported.status_code == 200, exported.text
    assert exported.headers["x-row-count"] == "101"
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert [row["이름"] for row in rows] == [f"셀러 제품 {i:03}" for i in range(100, -1, -1)]
    assert all(row["실평단가"] == "" for row in rows)
    assert (
        api_client.get(f"{prefix}/exports/cellar.csv", params={"in_stock": True}).headers[
            "x-row-count"
        ]
        == "0"
    )


def test_export_keeps_references_and_deep_scan_identifies_missing_photos(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    prod = api_client.post(
        f"{prefix}/products",
        json={
            "name": "가상 술",
            "name_en": "Sample",
            "search_aliases": ["합성"],
            "tag_names": ["시험"],
            "variety_names": ["과일"],
            "producer_name": "시험 생산자",
            "skus": [{"volume_ml": 700, "package_note": "종이 상자"}],
        },
    ).json()
    second = api_client.post(f"{prefix}/products", json={"name": "가상술"}).json()
    location = api_client.post(f"{prefix}/storage-locations", json={"name": "시음대"}).json()
    purchase = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": prod["skus"][0]["id"],
            "unit_paid_price": 0,
            "discount_note": "선물",
        },
    ).json()
    receipt = _upload(api_client, prefix, purchase_id=purchase["id"], kind="receipt")

    async def adjust() -> None:
        async with get_session_factory().begin() as session:
            await session.execute(
                update(Bottle)
                .where(Bottle.user_id == api_user_id)
                .values(
                    note="코르크 점검",
                    status=BottleStatus.OPEN,
                    remaining_ml=701,
                    storage_location_id=uuid.UUID(location["id"]),
                )
            )

    assert api_client.portal
    api_client.portal.call(adjust)
    url = f"{prefix}/quality"
    basic = api_client.get(url).json()
    assert not basic["inspected_files"]
    assert basic["missing_price"] == []
    assert basic["invalid_remaining"][0]["product_id"] == prod["id"]
    assert basic["missing_volume"][0]["product_id"] == second["id"]
    report = api_client.get(url, params={"deep": True})
    assert report.status_code == 200, report.text
    assert report.json()["missing_attachments"] == []
    assert report.json()["totals"]["duplicate_products"] == 2
    next(Path(get_settings().upload_dir).rglob("*_med.webp")).unlink()
    bad = api_client.get(url, params={"deep": True}).json()["missing_attachments"]
    assert bad[0]["id"] == receipt["id"]
    assert bad[0]["purchase_id"] == purchase["id"]
    result = api_client.get(f"{prefix}/exports/collection")
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["schema_version"] == "2.1.0"
    assert data["bottles"][0]["note"] == "코르크 점검"
    assert data["bottles"][0]["storage_location_id"] == data["storage_locations"][0]["id"]
    assert data["products"][0]["search_aliases"] == ["합성"]
    assert data["products"][0]["producer_id"] == data["producers"][0]["id"]
    assert data["product_tags"][0]["tag_id"] == data["tags"][0]["id"]
    assert data["product_varieties"][0]["variety_id"] == data["varieties"][0]["id"]
    assert data["skus"][0]["package_note"] == "종이 상자"
    assert data["attachments"][0]["purchase_id"] == data["purchases"][0]["id"]
    assert data["purchases"][0]["discount_note"] == "선물"
    for private in (
        "storage_path",
        "secret_key",
        "api_key",
        "password_hash",
        "key_hash",
        "ciphertext",
    ):
        assert private not in result.text
