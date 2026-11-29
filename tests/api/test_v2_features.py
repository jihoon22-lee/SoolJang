"""v2.0 신규 핵심 기능 통합 테스트.

태그, 보관 위치, 생산자 병합, 위시리스트 → 구매 전환, 데이터 품질 진단,
비보유 한 잔 시음 + 자동 통합 평점, 월별 음주 캘린더, 향미 프로필,
기간 인사이트, 제품 일괄 수정 및 대표 사진 지정.
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image


def _sample_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (600, 400), color=(140, 70, 30))
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_tags_crud_and_product_filtering_and_bulk_update(
    api_client: TestClient, prefix: str
) -> None:
    tag = api_client.post(f"{prefix}/tags", json={"name": "피트", "color": "#C97A3D"})
    assert tag.status_code == 201, tag.text
    tag_id = tag.json()["id"]

    # 중복 태그 거부
    assert api_client.post(f"{prefix}/tags", json={"name": "피트"}).status_code == 409

    p1 = api_client.post(
        f"{prefix}/products",
        json={"name": "아드벡 10", "tag_names": ["피트", "데일리"]},
    ).json()
    p2 = api_client.post(f"{prefix}/products", json={"name": "글렌피딕 12"}).json()

    filtered = api_client.get(f"{prefix}/products", params={"tag_id": tag_id}).json()
    assert [item["id"] for item in filtered["items"]] == [p1["id"]]

    # 일괄 태그 추가
    bulk = api_client.post(
        f"{prefix}/products/bulk-update",
        json={"product_ids": [p2["id"]], "add_tag_names": ["피트"]},
    )
    assert bulk.status_code == 200 and bulk.json()["updated"] == 1
    filtered_after = api_client.get(f"{prefix}/products", params={"tag_id": tag_id}).json()
    assert len(filtered_after["items"]) == 2

    # 태그 수정·삭제
    renamed = api_client.patch(f"{prefix}/tags/{tag_id}", json={"name": "강피트"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "강피트"
    assert api_client.delete(f"{prefix}/tags/{tag_id}").status_code == 204


def test_storage_locations_crud_and_bottle_movement(api_client: TestClient, prefix: str) -> None:
    loc1 = api_client.post(
        f"{prefix}/storage-locations",
        json={"name": "거실 장식장", "kind": "cabinet", "sort_order": 1},
    )
    assert loc1.status_code == 201, loc1.text
    loc1_id = loc1.json()["id"]

    loc2 = api_client.post(
        f"{prefix}/storage-locations",
        json={"name": "와인셀러 상단", "kind": "wine_fridge", "sort_order": 2},
    ).json()

    product = api_client.post(
        f"{prefix}/products", json={"name": "보관 테스트 술", "skus": [{"volume_ml": 700}]}
    ).json()
    purchase = api_client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 1}
    ).json()
    bottle_id = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]["id"]

    moved = api_client.patch(
        f"{prefix}/bottles/{bottle_id}/location", json={"storage_location_id": loc1_id}
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["storage_location_id"] == loc1_id
    assert moved.json()["storage_location_name"] == "거실 장식장"

    # 보관 위치로 제품 필터
    by_loc = api_client.get(f"{prefix}/products", params={"storage_location_id": loc1_id}).json()
    assert [p["id"] for p in by_loc["items"]] == [product["id"]]

    # 보관 위치 이동 및 기존 위치 삭제(미지정 해제) 확인
    api_client.patch(
        f"{prefix}/bottles/{bottle_id}/location", json={"storage_location_id": loc2["id"]}
    )
    assert api_client.delete(f"{prefix}/storage-locations/{loc1_id}").status_code == 204
    assert api_client.delete(f"{prefix}/storage-locations/{loc2['id']}").status_code == 204
    assert api_client.get(f"{prefix}/bottles/{bottle_id}").json()["storage_location_id"] is None


def test_producers_crud_and_merge(api_client: TestClient, prefix: str) -> None:
    a = api_client.post(f"{prefix}/producers", json={"name": "Springbank", "country": "스코틀랜드"})
    b = api_client.post(f"{prefix}/producers", json={"name": "스프링뱅크"})
    assert a.status_code == 201 and b.status_code == 201
    a_id, b_id = a.json()["id"], b.json()["id"]

    prod = api_client.post(
        f"{prefix}/products", json={"name": "스프링뱅크 10", "producer_id": b_id}
    ).json()
    merged = api_client.post(f"{prefix}/producers/{b_id}/merge", json={"target_id": a_id})
    assert merged.status_code == 200 and merged.json()["moved_products"] == 1

    reloaded = api_client.get(f"{prefix}/products/{prod['id']}").json()
    assert reloaded["producer_id"] == a_id
    assert reloaded["producer_name"] == "Springbank"


def test_wishlist_crud_and_convert_to_purchase(api_client: TestClient, prefix: str) -> None:
    created = api_client.post(
        f"{prefix}/wishlist",
        json={
            "name": "글렌드로낙 18",
            "target_price": "260000",
            "reference_url": "https://example.com/glendronach18",
            "priority": 3,
            "note": "면세점 확인",
        },
    )
    assert created.status_code == 201, created.text
    item_id = created.json()["id"]

    updated = api_client.patch(f"{prefix}/wishlist/{item_id}", json={"target_price": "250000"})
    assert updated.status_code == 200 and updated.json()["target_price"] == "250000.00"

    converted = api_client.post(
        f"{prefix}/wishlist/{item_id}/convert",
        json={"volume_ml": 700, "quantity": 1, "unit_paid_price": "240000"},
    )
    assert converted.status_code == 200, converted.text
    result = converted.json()
    assert result["purchase_id"] is not None
    wishes = api_client.get(f"{prefix}/wishlist", params={"include_archived": True}).json()
    converted_wish = next(w for w in wishes if w["id"] == item_id)
    assert converted_wish["converted_purchase_id"] == result["purchase_id"]
    assert converted_wish["archived_at"] is not None

    detail = api_client.get(f"{prefix}/products/{result['product_id']}").json()
    assert detail["name"] == "글렌드로낙 18"
    assert detail["metrics"]["in_stock_count"] == 1
    assert detail["metrics"]["avg_paid_price"] == "240000.00"


def test_non_owned_tasting_integrates_effective_rating_and_insights(
    api_client: TestClient, prefix: str
) -> None:
    # 제품만 등록(구매·SKU·병 없음)
    product = api_client.post(f"{prefix}/products", json={"name": "바에서 마신 히비키"}).json()
    pid = product["id"]

    # 비보유 한 잔 시음 2건 (평점 8, 10 → 평균 9.0)
    for dt, score, tags in (
        ("2026-05-01", 8, ["꿀", "꽃"]),
        ("2026-05-15", 10, ["꿀", "오크"]),
    ):
        res = api_client.post(
            f"{prefix}/tastings",
            json={
                "product_id": pid,
                "tasted_on": dt,
                "rating": score,
                "place": "청담 바",
                "flavor_tags": tags,
                "sensory_profile": {"body": 4, "sweetness": 3, "finish": 5},
            },
        )
        assert res.status_code == 201, res.text

    detail = api_client.get(f"{prefix}/products/{pid}").json()
    assert detail["personal_rating"] is None
    assert detail["avg_tasting_rating"] == "9.0"
    assert detail["effective_rating"] == "9.0"
    assert detail["tasting_count"] == 2

    # 랭킹에도 시음 평균 통합 평점이 반영되어야 함
    rankings = api_client.get(f"{prefix}/stats/rankings").json()
    assert rankings["by_personal_rating"][0]["product_id"] == pid
    assert rankings["by_personal_rating"][0]["value"] == "9.0"

    # 향미 프로필 & 감각 평균
    flavors = api_client.get(f"{prefix}/stats/flavors").json()
    assert flavors["total_tastings"] == 2
    assert flavors["top_flavors"][0]["tag"] == "꿀"
    assert flavors["top_flavors"][0]["count"] == 2
    body_axis = next(a for a in flavors["sensory_averages"] if a["axis"] == "body")
    assert body_axis["average"] == "4.0"

    # 월별 음주 캘린더 & 기간 인사이트 & 향미 taxonomy
    calendar = api_client.get(f"{prefix}/tastings/calendar", params={"month": "2026-05"})
    assert calendar.status_code == 200 and len(calendar.json()) == 2
    taxonomy = api_client.get(f"{prefix}/tastings/taxonomy").json()
    assert "whisky" in taxonomy["flavors"]
    insights = api_client.get(
        f"{prefix}/stats/insights", params={"date_from": "2026-05-01", "date_to": "2026-05-31"}
    ).json()
    assert insights["tastings_count"] == 2
    assert insights["avg_tasting_rating"] == "9.0"


def test_quality_summary_and_cover_photo_selection(api_client: TestClient, prefix: str) -> None:
    p = api_client.post(
        f"{prefix}/products", json={"name": "품질점검 위스키", "skus": [{"volume_ml": 700}]}
    ).json()
    api_client.post(f"{prefix}/purchases", json={"sku_id": p["skus"][0]["id"], "quantity": 1})

    quality = api_client.get(f"{prefix}/quality")
    assert quality.status_code == 200, quality.text
    body = quality.json()
    assert len(body["missing_price"]) == 1
    assert len(body["missing_category"]) == 1

    # 이미지 2장 업로드 후 대표 사진 교체
    img1 = api_client.post(
        f"{prefix}/attachments",
        files={"file": ("a.jpg", _sample_jpeg_bytes(), "image/jpeg")},
        data={"kind": "label", "product_id": p["id"]},
    ).json()
    # 두 번째 이미지는 다른 픽셀 색으로 해시 분리
    buf2 = io.BytesIO()
    Image.new("RGB", (300, 300), color=(20, 80, 140)).save(buf2, format="JPEG")
    img2 = api_client.post(
        f"{prefix}/attachments",
        files={"file": ("b.jpg", buf2.getvalue(), "image/jpeg")},
        data={"kind": "bottle", "product_id": p["id"]},
    ).json()
    assert (
        api_client.get(f"{prefix}/products/{p['id']}").json()["cover_attachment_id"] == img1["id"]
    )

    changed = api_client.patch(
        f"{prefix}/products/{p['id']}/cover", json={"attachment_id": img2["id"]}
    )
    assert changed.status_code == 200 and changed.json()["cover_attachment_id"] == img2["id"]
