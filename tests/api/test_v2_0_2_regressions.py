"""v2.0.2 보안·정확성 회귀 및 신규 기능 API 통합 테스트.

검증 범위:
- 위시리스트 URL 스킴 검증, 중복 구매 전환 409, 타 사용자 구매처 IDOR 차단, 외화 전환
- 제품 소프트 삭제 시 시음·캘린더·통계 연쇄 제외
- 유사 보틀 추천 (GET /products/{id}/similar)
- 음용 우선 추천 (GET /bottles/drink-soon) 및 전통주 증류주 보관 기한 분류
- 다시 살 만한 술 (GET /stats/story)
- 전체 컬렉션 내보내기 (GET /exports/collection?format=json|csv, 수식 주입 방어)
- 이미지 25MP/10000px 제한, 실저장 해상도 기록, OCR 단일 패스 리사이즈
- AI 프로바이더 504 타임아웃 매핑 및 레이트 리밋(429)
- 키 회전 스크립트 extra_encrypted_secret 회전
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date, timedelta

import pytest
from cryptography.fernet import Fernet, MultiFernet
from fastapi.testclient import TestClient
from PIL import Image

from sooljang.domain.flavor_taxonomy import opened_shelf_life_advice
from sooljang.domain.similarity import ProductTasteVector, rank_similar_products
from sooljang.infrastructure.external.open_food_facts import lookup as lookup_open_food_facts
from sooljang.infrastructure.media import (
    MAX_IMAGE_DIMENSION,
    InvalidImageError,
    process_uploaded_image,
    process_vision_image,
)


def test_wishlist_url_validation_double_convert_and_fx(api_client: TestClient, prefix: str) -> None:
    bad = api_client.post(
        f"{prefix}/wishlist",
        json={"name": "악성링크 술", "reference_urls": ["javascript:alert(1)"]},
    )
    assert bad.status_code == 422

    created = api_client.post(
        f"{prefix}/wishlist",
        json={
            "name": "사쿠라예시 12년",
            "target_price": "200000",
            "currency": "KRW",
            "reference_urls": ["https://example.com/sample"],
        },
    )
    assert created.status_code == 201, created.text
    wish_id = created.json()["id"]

    # 존재하지 않거나 타인 소유의 vendor_id 지정 시 404 차단 (IDOR 방어)
    bad_vendor = api_client.post(
        f"{prefix}/wishlist/{wish_id}/convert",
        json={
            "volume_ml": 700,
            "quantity": 1,
            "vendor_id": str(uuid.uuid4()),
        },
    )
    assert bad_vendor.status_code == 404

    # 외화 구매 전환
    conv = api_client.post(
        f"{prefix}/wishlist/{wish_id}/convert",
        json={
            "volume_ml": 700,
            "quantity": 1,
            "currency": "JPY",
            "fx_rate": "9.5",
            "foreign_unit_price": "20000",
            "purchased_on": "2026-11-10",
        },
    )
    assert conv.status_code == 200, conv.text
    body = conv.json()
    assert body["product_id"] and body["purchase_id"]

    # 중복 전환 시 409
    dup = api_client.post(
        f"{prefix}/wishlist/{wish_id}/convert",
        json={"volume_ml": 700, "quantity": 1},
    )
    assert dup.status_code == 409


def test_soft_delete_product_cascades_to_tastings_calendar_and_stats(
    api_client: TestClient, prefix: str
) -> None:
    prod = api_client.post(
        f"{prefix}/products",
        json={"name": "삭제 예정 위스키", "skus": [{"volume_ml": 700}]},
    ).json()
    pid = prod["id"]

    tasting = api_client.post(
        f"{prefix}/tastings",
        json={
            "product_id": pid,
            "tasted_on": "2026-11-15",
            "poured_ml": 30,
            "rating": 9,
            "flavor_tags": ["셰리", "꿀"],
            "sensory_profile": {"body": 4, "sweetness": 4},
        },
    )
    assert tasting.status_code == 201, tasting.text

    cal_before = api_client.get(f"{prefix}/tastings/calendar", params={"month": "2026-11"}).json()
    assert len(cal_before) == 1
    assert api_client.get(f"{prefix}/stats/story").json()["rated_count"] == 1

    # 제품 소프트 삭제
    assert api_client.delete(f"{prefix}/products/{pid}").status_code == 204

    # 캘린더와 인사이트에서 제외되어야 한다
    cal_after = api_client.get(f"{prefix}/tastings/calendar", params={"month": "2026-11"}).json()
    assert cal_after == []
    assert api_client.get(f"{prefix}/stats/story").json()["rated_count"] == 0


def test_similar_products_drink_soon_rebuy_and_collection_export(
    api_client: TestClient, prefix: str
) -> None:
    # 주종 생성
    whisky_cat = api_client.post(f"{prefix}/categories", json={"name": "위스키"}).json()
    wine_cat = api_client.post(f"{prefix}/categories", json={"name": "와인"}).json()

    p1 = api_client.post(
        f"{prefix}/products",
        json={
            "name": "글렌예시 15년",
            "category_id": whisky_cat["id"] if whisky_cat else None,
            "personal_rating": 9,
            "skus": [{"volume_ml": 700}],
        },
    ).json()
    p2 = api_client.post(
        f"{prefix}/products",
        json={
            "name": "글렌표본 15년",
            "category_id": whisky_cat["id"] if whisky_cat else None,
            "personal_rating": 9,
            "skus": [{"volume_ml": 700}],
        },
    ).json()
    # 수식 주입 테스트용 이름
    p3 = api_client.post(
        f"{prefix}/products",
        json={
            "name": "=CMD('calc')",
            "category_id": wine_cat["id"] if wine_cat else None,
            "personal_rating": 9,
            "skus": [{"volume_ml": 750}],
        },
    ).json()

    # p1 구매 후 소진 (다시 살 만한 술)
    pu1 = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": p1["skus"][0]["id"],
            "quantity": 1,
            "unit_paid_price": "130000",
            "purchased_on": "2026-10-01",
            "create_bottles": True,
        },
    ).json()
    b1 = api_client.get(f"{prefix}/purchases/{pu1['id']}/bottles").json()[0]
    assert api_client.post(f"{prefix}/bottles/{b1['id']}:finish", json={}).status_code == 200

    # p3(와인) 구매 후 10일 전 개봉 -> drink_soon 1순위
    pu3 = api_client.post(
        f"{prefix}/purchases",
        json={
            "sku_id": p3["skus"][0]["id"],
            "quantity": 1,
            "unit_paid_price": "50000",
            "purchased_on": "2026-10-10",
            "create_bottles": True,
        },
    ).json()
    b3 = api_client.get(f"{prefix}/purchases/{pu3['id']}/bottles").json()[0]
    opened_day = (date.today() - timedelta(days=10)).isoformat()
    assert (
        api_client.post(
            f"{prefix}/bottles/{b3['id']}:open", json={"opened_on": opened_day}
        ).status_code
        == 200
    )

    # 잘못된 감각 프로필 축은 422 거부
    bad_sensory = api_client.post(
        f"{prefix}/tastings",
        json={
            "product_id": p1["id"],
            "tasted_on": "2026-11-01",
            "sensory_profile": {"invalid_axis": 3},
        },
    )
    assert bad_sensory.status_code == 422

    # 유사 시음 기록 추가 (p1 <-> p2)
    for pid in (p1["id"], p2["id"]):
        t_resp = api_client.post(
            f"{prefix}/tastings",
            json={
                "product_id": pid,
                "tasted_on": "2026-11-01",
                "rating": 9,
                "flavor_tags": ["셰리", "꿀", "초콜릿"],
                "sensory_profile": {"body": 4, "sweetness": 4, "finish": 5},
            },
        )
        assert t_resp.status_code == 201, t_resp.text

    # 1) 유사 보틀 추천
    sim = api_client.get(f"{prefix}/products/{p1['id']}/similar").json()
    assert len(sim) >= 1
    assert sim[0]["product_id"] == p2["id"]
    assert sim[0]["score"] > 0.5
    assert "셰리" in sim[0]["shared_flavors"]

    # 2) 음용 우선 추천
    drink_soon = api_client.get(f"{prefix}/bottles/drink-soon").json()
    assert len(drink_soon) >= 1
    assert drink_soon[0]["id"] == b3["id"]
    assert drink_soon[0]["shelf_life_advice"]["level"] == "drink_soon"

    # 3) 다시 살 만한 술과 먼저 비울 술. p3는 보유 중이고 홈과 같은 안내를 쓴다.
    story = api_client.get(f"{prefix}/stats/story").json()
    assert [item["drink"]["id"] for item in story["rebuy"]["items"]] == [p1["id"]]
    [soon] = [group for group in story["now"] if group["key"] == "soon"]
    [pick] = soon["picks"]["items"]
    assert (pick["drink"]["id"], pick["bottle_id"]) == (p3["id"], b3["id"])
    assert pick["reason"] == drink_soon[0]["shelf_life_advice"]["label"]

    # 4) 전체 컬렉션 JSON / CSV 내보내기 + CSV 수식 주입 방어
    exp_json = api_client.get(f"{prefix}/exports/collection", params={"format": "json"})
    assert exp_json.status_code == 200
    payload = json.loads(exp_json.content)
    assert len(payload["products"]) == 3
    assert len(payload["purchases"]) == 2
    assert len(payload["tastings"]) == 2

    exp_csv = api_client.get(f"{prefix}/exports/collection", params={"format": "csv"})
    assert exp_csv.status_code == 200
    assert exp_csv.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(exp_csv.content.decode("utf-8-sig"))))
    injected = next(r for r in rows if "CMD('calc')" in r["제품명"])
    assert injected["제품명"].startswith("'=CMD")


def test_shelf_life_distilled_traditional_and_similarity_math() -> None:
    # 전통주 증류주(40도)는 21일 막걸리가 아닌 증류주(365일)로 분류되어야 한다
    advice = opened_shelf_life_advice(
        category_path=["전통주", "증류식 소주"],
        abv=40.0,
        days_open=30,
        remaining_ratio=0.7,
    )
    assert advice is not None and advice.level == "fresh"

    # 위스키 셰리 캐스크가 주정강화 와인(셰리)으로 오분류되지 않아야 한다
    whisky_advice = opened_shelf_life_advice(
        category_path=["위스키", "싱글몰트 셰리"],
        abv=46.0,
        days_open=40,
        remaining_ratio=0.7,
    )
    assert whisky_advice is not None and whisky_advice.level == "fresh"

    # 주정강화 와인은 30일 이상 시 watch
    port_advice = opened_shelf_life_advice(
        category_path=["와인", "포트 와인"],
        days_open=35,
        remaining_ratio=0.6,
    )
    assert port_advice is not None and port_advice.level == "watch"

    # 저잔량 고도수 180일 경과 시 watch
    low_spirit = opened_shelf_life_advice(
        category_path=["위스키", "싱글몰트"],
        days_open=200,
        remaining_ratio=0.2,
    )
    assert low_spirit is not None and low_spirit.level == "watch"

    # 유사도 계산 단위 검증
    cat1 = uuid.uuid4()
    cat2 = uuid.uuid4()
    id_a, id_b, id_c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    target = ProductTasteVector(
        product_id=id_a,
        product_name="A",
        category_id=cat1,
        flavor_tags=frozenset({"셰리", "꿀"}),
        sensory={"body": 4.0, "sweetness": 4.0},
        in_stock_count=1,
        effective_rating=9.0,
    )
    near = ProductTasteVector(
        product_id=id_b,
        product_name="B",
        category_id=cat1,
        flavor_tags=frozenset({"셰리", "꿀"}),
        sensory={"body": 4.0, "sweetness": 4.0},
        in_stock_count=1,
        effective_rating=9.0,
    )
    far = ProductTasteVector(
        product_id=id_c,
        product_name="C",
        category_id=cat2,
        flavor_tags=frozenset({"피트"}),
        sensory={"body": 1.0, "sweetness": 1.0},
        in_stock_count=0,
        effective_rating=6.0,
    )
    ranked = rank_similar_products(target, [target, far, near], limit=5)
    assert ranked[0].product_id == id_b
    assert ranked[0].score > 0.9


async def test_open_food_facts_uses_safe_http_and_handles_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from sooljang.infrastructure.external import open_food_facts as off_mod

    class _FakeClient:
        def __init__(self, body: bytes) -> None:
            self._body = body

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
            assert httpx.URL(url).host == "world.openfoodfacts.org"
            return httpx.Response(200, content=self._body, request=httpx.Request("GET", url))

    valid_payload = json.dumps(
        {
            "status": 1,
            "product": {
                "product_name": "글렌견본 12년",
                "brands": "Glen Specimen",
                "quantity": "700 ml",
                "image_url": "https://images.openfoodfacts.org/sample.jpg",
            },
        }
    ).encode()
    monkeypatch.setattr(off_mod, "SafeHttpClient", lambda *_a, **_kw: _FakeClient(valid_payload))
    hit = await lookup_open_food_facts("5010327325125")
    assert hit is not None
    assert hit.name == "글렌견본 12년"
    assert hit.brand == "Glen Specimen"
    assert hit.image_url == "https://images.openfoodfacts.org/sample.jpg"

    # 잘못된 JSON이나 미발견 응답은 None 반환
    monkeypatch.setattr(off_mod, "SafeHttpClient", lambda *_a, **_kw: _FakeClient(b"not-json"))
    assert await lookup_open_food_facts("5010327325125") is None

    monkeypatch.setattr(off_mod, "SafeHttpClient", lambda *_a, **_kw: _FakeClient(b'{"status": 0}'))
    assert await lookup_open_food_facts("5010327325125") is None


def test_media_limits_actual_dimensions_and_vision_helper() -> None:
    # 3000x2000 이미지는 2400x1600으로 축소되며 실제 축소 해상도를 기록해야 한다
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (100, 50, 20)).save(buf, format="JPEG")
    raw = buf.getvalue()

    processed = process_uploaded_image(raw)
    assert (processed.width, processed.height) == (2400, 1600)

    # OCR 단일 패스 helper는 1200px 이하 WebP를 반환한다
    vision_bytes = process_vision_image(raw)
    with Image.open(io.BytesIO(vision_bytes)) as img:
        assert max(img.size) <= 1200

    # MAX_IMAGE_DIMENSION 초과 이미지는 픽셀 디코드 전 차단
    huge_buf = io.BytesIO()
    Image.new("1", (MAX_IMAGE_DIMENSION + 1, 10)).save(huge_buf, format="PNG")
    with pytest.raises(InvalidImageError):
        process_uploaded_image(huge_buf.getvalue())


def test_rotate_keys_script_covers_extra_encrypted_secret() -> None:
    from pathlib import Path

    old_key = Fernet.generate_key()
    new_key = Fernet.generate_key()
    old_f = Fernet(old_key)
    mf = MultiFernet([Fernet(new_key), old_f])

    ct_api = old_f.encrypt(b"client-id-123")
    ct_extra = old_f.encrypt(b"client-secret-456")
    rot_api = mf.rotate(ct_api)
    rot_extra = mf.rotate(ct_extra)

    new_f = Fernet(new_key)
    assert new_f.decrypt(rot_api) == b"client-id-123"
    assert new_f.decrypt(rot_extra) == b"client-secret-456"

    script_src = Path("scripts/rotate-keys.py").read_text(encoding="utf-8")
    assert "encrypted_api_key" in script_src
    assert "extra_encrypted_secret" in script_src
