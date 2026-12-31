"""대표 이미지는 인터넷에서 구한 이미지뿐이고, 내 사진은 갤러리에만 쌓인다."""

import datetime
import hashlib
import io
import uuid
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.exc import IntegrityError

from sooljang.api.errors import NotFoundError
from sooljang.application.covers import CoverSource, apply_cover
from sooljang.config import get_settings
from sooljang.infrastructure.database.models import Attachment, AttachmentKind
from sooljang.infrastructure.database.session import get_session_factory
from sooljang.infrastructure.media import process_cover_image
from tests.api.test_attachments import _minimal_png, _seed_product, _upload
from tests.conftest import _database_url

pytestmark = pytest.mark.requires_db

FETCHED_AT = datetime.datetime(2026, 12, 31, 3, 0, tzinfo=datetime.UTC)


def _bottle_photo(color: str = "maroon") -> bytes:
    """흰 배경 한가운데 병 모양이 있는 합성 상품 사진."""
    image = Image.new("RGB", (300, 600), "white")
    ImageDraw.Draw(image).rectangle((100, 60, 200, 560), fill=color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _call[T](client: TestClient, work: Callable[[], Awaitable[T]]) -> T:
    """앱과 같은 이벤트 루프에서 실행한다. 엔진의 연결은 만든 루프에 묶인다."""
    assert client.portal is not None
    return client.portal.call(work)


def _set_cover(
    client: TestClient,
    user_id: uuid.UUID,
    product_id: str,
    *,
    color: str = "maroon",
    match: str = "exact",
) -> str:
    async def run() -> str:
        raw = _bottle_photo(color)
        source = CoverSource.model_validate(
            {
                "image_url": f"https://shop.example/{color}.png",
                "page_url": "https://shop.example/item",
                "title": "합성 상품",
                "match": match,
                "fetched_at": FETCHED_AT,
                "original_sha256": "0" * 64,
            }
        )
        async with get_session_factory()() as session:
            row = await apply_cover(
                session,
                user_id=user_id,
                product_id=uuid.UUID(product_id),
                image=process_cover_image(raw),
                source=source,
                upload_dir=get_settings().upload_dir,
            )
            return str(row.id)

    return _call(client, run)


def _product(client: TestClient, prefix: str, product_id: str) -> dict[str, Any]:
    response = client.get(f"{prefix}/products/{product_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _gallery(client: TestClient, prefix: str, product_id: str) -> dict[str, Any]:
    response = client.get(f"{prefix}/products/{product_id}/photos")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("kind", ["label", "bottle", "tasting", "other"])
def test_own_photo_never_becomes_the_cover(api_client: TestClient, prefix: str, kind: str) -> None:
    product = _seed_product(api_client, prefix)
    # 업데이트 전의 화면은 set_as_cover 를 계속 보낸다. 업로드는 받되 대표로 삼지 않는다.
    for extra in ({}, {"set_as_cover": "true"}):
        _upload(api_client, prefix, product_id=product["id"], kind=kind, **extra)
        assert _product(api_client, prefix, product["id"])["cover_attachment_id"] is None


def test_cover_kind_cannot_be_uploaded_by_hand(api_client: TestClient, prefix: str) -> None:
    product = _seed_product(api_client, prefix)
    response = api_client.post(
        f"{prefix}/attachments",
        files={"file": ("cover.png", _minimal_png(), "image/png")},
        data={"kind": "cover", "product_id": product["id"]},
    )
    assert response.status_code == 422, response.text
    assert "인터넷" in response.json()["detail"]
    assert _gallery(api_client, prefix, product["id"]) == {"cover": None, "photos": [], "total": 0}


def test_manual_cover_selection_is_gone(api_client: TestClient, prefix: str) -> None:
    product = _seed_product(api_client, prefix)
    photo = _upload(api_client, prefix, product_id=product["id"])
    response = api_client.patch(
        f"{prefix}/products/{product['id']}/cover", json={"attachment_id": photo["id"]}
    )
    assert response.status_code in (404, 405)
    assert _product(api_client, prefix, product["id"])["cover_attachment_id"] is None


def test_replacing_a_cover_keeps_one_live_image_and_the_product_version(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = _seed_product(api_client, prefix)
    first = _set_cover(api_client, api_user_id, product["id"], color="maroon")
    before = {path.name for path in Path(get_settings().upload_dir).rglob("*.webp")}
    second = _set_cover(api_client, api_user_id, product["id"], color="navy", match="edition")
    after = {path.name for path in Path(get_settings().upload_dir).rglob("*.webp")}

    now = _product(api_client, prefix, product["id"])
    assert first != second and now["cover_attachment_id"] == second
    # 대표 이미지는 편집 양식에 없는 값이라, 열어 둔 편집 화면을 충돌로 막지 않는다.
    assert now["updated_at"] == product["updated_at"]
    assert api_client.get(f"{prefix}/attachments/{first}/content").status_code == 404
    assert before and after and not before & after
    cover = _gallery(api_client, prefix, product["id"])["cover"]
    assert cover["id"] == second and cover["kind"] == "cover"
    assert cover["source"] == {
        "image_url": "https://shop.example/navy.png",
        "page_url": "https://shop.example/item",
        "title": "합성 상품",
        "match": "edition",
        "fetched_at": "2026-12-31T03:00:00Z",
    }


def test_applying_the_same_image_again_updates_only_its_source(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = _seed_product(api_client, prefix)
    first = _set_cover(api_client, api_user_id, product["id"], match="edition")
    assert _set_cover(api_client, api_user_id, product["id"], match="exact") == first
    cover = _gallery(api_client, prefix, product["id"])["cover"]
    assert cover["source"]["match"] == "exact"
    assert api_client.get(f"{prefix}/attachments/{first}/content").status_code == 200


def test_cover_needs_a_live_product(api_client: TestClient, api_user_id: uuid.UUID) -> None:
    with pytest.raises(NotFoundError):
        _set_cover(api_client, api_user_id, str(uuid.uuid4()))
    assert list(Path(get_settings().upload_dir).rglob("*.webp")) == []


def test_removing_the_cover_falls_back_to_the_drawing_not_to_my_photo(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = _seed_product(api_client, prefix)
    photo = _upload(api_client, prefix, product_id=product["id"])
    cover = _set_cover(api_client, api_user_id, product["id"])
    assert api_client.delete(f"{prefix}/attachments/{cover}").status_code == 204
    assert _product(api_client, prefix, product["id"])["cover_attachment_id"] is None
    gallery = _gallery(api_client, prefix, product["id"])
    assert gallery["cover"] is None and [row["id"] for row in gallery["photos"]] == [photo["id"]]


def test_deleting_my_photo_leaves_the_cover(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = _seed_product(api_client, prefix)
    cover = _set_cover(api_client, api_user_id, product["id"])
    photo = _upload(api_client, prefix, product_id=product["id"])
    assert api_client.delete(f"{prefix}/attachments/{photo['id']}").status_code == 204
    assert _product(api_client, prefix, product["id"])["cover_attachment_id"] == cover


def test_gallery_gathers_product_bottle_and_tasting_photos_without_receipts(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = api_client.post(
        f"{prefix}/products", json={"name": "갤러리 위스키", "skus": [{"volume_ml": 700}]}
    ).json()
    other = _seed_product(api_client, prefix, name="다른 술")
    purchase = api_client.post(
        f"{prefix}/purchases", json={"sku_id": product["skus"][0]["id"], "quantity": 1}
    ).json()
    bottle = api_client.get(f"{prefix}/purchases/{purchase['id']}/bottles").json()[0]
    tasting = api_client.post(
        f"{prefix}/tastings", json={"bottle_id": bottle["id"], "tasted_on": "2026-08-01"}
    ).json()
    cover = _set_cover(api_client, api_user_id, product["id"])
    label = _upload(api_client, prefix, product_id=product["id"])
    glass = _upload(api_client, prefix, tasting_session_id=tasting["id"], kind="tasting")
    bottle_photo = _upload(api_client, prefix, bottle_id=bottle["id"], kind="bottle")
    _upload(api_client, prefix, purchase_id=purchase["id"], kind="receipt")
    _upload(api_client, prefix, product_id=product["id"], kind="receipt")
    _upload(api_client, prefix, product_id=other["id"])

    gallery = _gallery(api_client, prefix, product["id"])
    assert gallery["cover"]["id"] == cover
    assert [row["id"] for row in gallery["photos"]] == [
        bottle_photo["id"],
        glass["id"],
        label["id"],
    ]
    assert gallery["total"] == 3
    assert [row["tasted_on"] for row in gallery["photos"]] == [None, "2026-08-01", None]
    assert all(row["source"] is None for row in gallery["photos"])

    # 지운 시음의 사진은 함께 사라지고 없는 제품은 404 로 답한다.
    assert api_client.delete(f"{prefix}/tastings/{tasting['id']}").status_code == 204
    assert _gallery(api_client, prefix, product["id"])["total"] == 2
    assert api_client.get(f"{prefix}/products/{uuid.uuid4()}/photos").status_code == 404


def test_images_can_be_read_while_another_write_is_running(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    """목록 한 쪽이 이미지 수십 장을 읽는다. 저장 중이어도 줄을 서지 않는다."""
    product = _seed_product(api_client, prefix)
    cover = _set_cover(api_client, api_user_id, product["id"])

    key = int.from_bytes(
        hashlib.blake2b(b"sync-user" + api_user_id.bytes, digest_size=8).digest(), signed=True
    )
    with (
        psycopg.connect(_database_url().replace("+psycopg", "")) as writer,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        writer.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
        reading = pool.submit(
            api_client.get, f"{prefix}/attachments/{cover}/content", params={"size": "thumb"}
        )
        try:
            response = reading.result(timeout=10)
        finally:
            writer.rollback()
    assert response.status_code == 200 and response.content.startswith(b"RIFF")


def test_quality_report_lists_products_without_a_cover(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = _seed_product(api_client, prefix)

    def missing() -> tuple[int, list[str]]:
        report = api_client.get(f"{prefix}/quality").json()
        return report["totals"]["missing_cover"], [r["product_id"] for r in report["missing_cover"]]

    # 내 사진이 있어도 대표 이미지가 없으면 목록에 남는다.
    _upload(api_client, prefix, product_id=product["id"])
    assert missing() == (1, [product["id"]])
    _set_cover(api_client, api_user_id, product["id"])
    assert missing() == (0, [])


def test_database_refuses_a_cover_without_product_or_source(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    product = uuid.UUID(_seed_product(api_client, prefix)["id"])

    async def insert(**values: Any) -> None:
        async with get_session_factory().begin() as session:
            session.add(
                Attachment(
                    user_id=api_user_id,
                    kind=AttachmentKind.COVER,
                    storage_path="a/b.webp",
                    content_type="image/webp",
                    byte_size=1,
                    sha256=uuid.uuid4().hex * 2,
                    **values,
                )
            )

    source = {"image_url": "https://a.example/1.png", "page_url": "https://a.example"}
    for bad in (None, {}, {"image_url": "https://a.example/1.png"}):
        with pytest.raises(IntegrityError, match="cover_has_source"):
            _call(api_client, partial(insert, product_id=product, source=bad))
    _call(api_client, partial(insert, product_id=product, source=source))
    with pytest.raises(IntegrityError, match="uq_attachment_live_cover"):
        _call(api_client, partial(insert, product_id=product, source=source))


def test_similar_drinks_carry_their_own_cover_and_category(
    api_client: TestClient, api_user_id: uuid.UUID, prefix: str
) -> None:
    whisky = api_client.post(f"{prefix}/categories", json={"name": "위스키"}).json()
    malt = api_client.post(
        f"{prefix}/categories", json={"name": "싱글몰트", "parent_id": whisky["id"]}
    ).json()
    drinks = [
        api_client.post(
            f"{prefix}/products", json={"name": name, "category_id": malt["id"]}
        ).json()["id"]
        for name in ("기준 술", "사진 있는 술", "사진 없는 술")
    ]
    _set_cover(api_client, api_user_id, drinks[0], color="navy")
    cover = _set_cover(api_client, api_user_id, drinks[1])

    rows = api_client.get(f"{prefix}/products/{drinks[0]}/similar").json()
    assert {row["product_id"]: row["cover_attachment_id"] for row in rows} == {
        drinks[1]: cover,
        drinks[2]: None,
    }
    assert [row["category_path"] for row in rows] == [["위스키", "싱글몰트"]] * 2
