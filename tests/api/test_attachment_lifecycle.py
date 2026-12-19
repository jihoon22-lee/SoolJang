"""첨부의 소유자와 실제 저장 파일이 서로 다른 시점에 삭제되는 회귀를 막는다."""

import asyncio
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sooljang.api.routes import attachments
from sooljang.config import get_settings
from tests.api.test_attachments import _minimal_png, _seed_product, _seed_sku, _upload

pytestmark = pytest.mark.requires_db


def test_receipt_survives_split_and_follows_only_live_purchases(
    api_client: TestClient, prefix: str
) -> None:
    sku = _seed_sku(api_client, prefix, name="분할 영수증")
    purchase = api_client.post(f"{prefix}/purchases", json={"sku_id": sku, "quantity": 2}).json()
    original = _upload(api_client, prefix, purchase_id=purchase["id"], kind="receipt")
    assert original["purchase_id"] == purchase["id"] and original["product_id"] is None
    repeat = _upload(api_client, prefix, purchase_id=purchase["id"], kind="receipt")
    assert repeat == original
    files = {"file": ("receipt.png", _minimal_png(), "image/png")}
    assert (
        api_client.post(
            f"{prefix}/attachments",
            files=files,
            data={
                "kind": "receipt",
                "purchase_id": str(uuid.uuid4()),
            },
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"{prefix}/attachments",
            files=files,
            data={"kind": "receipt", "purchase_id": purchase["id"], "set_as_cover": "true"},
        ).status_code
        == 422
    )
    url = f"{prefix}/attachments"

    def linked(pid: str) -> list[dict[str, Any]]:
        result = api_client.get(url, params={"purchase_id": pid})
        assert result.status_code == 200, result.text
        return result.json()

    assert linked(purchase["id"]) == [original]
    split = api_client.post(
        f"{prefix}/purchases/{purchase['id']}:split",
        json={"parts": [{"quantity": 1}, {"quantity": 1}]},
    )
    assert split.status_code == 200, split.text
    a, b = split.json()
    assert linked(a["id"])[0]["id"] == original["id"]
    other = linked(b["id"])[0]
    assert other["id"] != original["id"]
    assert api_client.get(url, params={"purchase_id": purchase["id"]}).status_code == 404
    assert (
        api_client.get(
            url, params={"purchase_id": a["id"], "product_id": str(uuid.uuid4())}
        ).status_code
        == 422
    )
    assert len(api_client.get(url).json()) == 2
    assert len(list(Path(get_settings().upload_dir).rglob("*_thumb.webp"))) == 1
    assert api_client.delete(f"{prefix}/purchases/{a['id']}").status_code == 204
    assert api_client.get(f"{url}/{original['id']}/content").status_code == 404
    assert api_client.get(f"{url}/{other['id']}/content").status_code == 200
    assert api_client.get(url).json() == [other]


def test_receipt_never_becomes_product_cover(api_client: TestClient, prefix: str) -> None:
    product = _seed_product(api_client, prefix)
    image = _upload(api_client, prefix, product_id=product["id"], kind="receipt")
    url = f"{prefix}/products/{product['id']}"
    assert api_client.get(url).json()["cover_attachment_id"] is None
    assert api_client.patch(url + "/cover", json={"attachment_id": image["id"]}).status_code == 404
    label = _upload(api_client, prefix, product_id=product["id"])
    assert api_client.delete(f"{prefix}/attachments/{label['id']}").status_code == 204
    assert api_client.get(url).json()["cover_attachment_id"] is None
    assert api_client.get(f"{prefix}/attachments/{image['id']}/content").status_code == 200


def test_reupload_between_commit_and_cleanup_keeps_every_image(
    api_client: TestClient, prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    product = _seed_product(api_client, prefix)
    image = _upload(api_client, prefix, product_id=product["id"])
    url = f"{prefix}/attachments/{image['id']}"
    old_cleanup = attachments._cleanup_unreferenced
    entered = threading.Event()
    release = threading.Event()

    async def paused(*args: Any) -> None:
        entered.set()
        assert await asyncio.to_thread(release.wait, 15)
        await old_cleanup(*args)

    monkeypatch.setattr(attachments, "_cleanup_unreferenced", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        deleting = pool.submit(api_client.delete, url)
        try:
            assert entered.wait(10)
            new = _upload(api_client, prefix, product_id=product["id"])
        finally:
            release.set()
        assert deleting.result().status_code == 204
    assert api_client.delete(url).status_code == 204
    assert image["id"] != new["id"]
    for size in ("original", "medium", "thumb"):
        assert (
            api_client.get(
                f"{prefix}/attachments/{new['id']}/content", params={"size": size}
            ).status_code
            == 200
        )
    for path in Path(get_settings().upload_dir).rglob("*_thumb.webp"):
        path.unlink()
    assert _upload(api_client, prefix, product_id=product["id"])["id"] == new["id"]
    assert api_client.get(f"{prefix}/attachments/{new['id']}/content?size=thumb").status_code == 200
