"""준비한 대표 이미지 묶음은 미리 본 뒤 적용하고, 다시 실행해도 결과가 같다."""

import hashlib
import io
import json
import uuid
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from scripts.import_covers import main

from sooljang.config import get_settings

pytestmark = pytest.mark.requires_db


def _prepared(color: str = "maroon") -> bytes:
    image = Image.new("RGBA", (200, 500), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((60, 40, 140, 460), fill=color)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _item(product: dict[str, Any], raw: bytes, file: str, **changes: Any) -> dict[str, Any]:
    digest = hashlib.sha256(raw).hexdigest()
    return {
        "product_id": product["id"],
        "name": product["name"],
        "vintage": product["vintage"],
        "file": file,
        "file_sha256": digest,
        "source": {
            "image_url": "https://shop.example/a.png",
            "page_url": "https://shop.example/a",
            "title": "합성 상품",
            "match": "exact",
            "fetched_at": "2026-12-31T03:00:00Z",
            "original_sha256": digest,
        },
        **changes,
    }


def _bundle(folder: Path, items: list[dict[str, Any]], files: dict[str, bytes]) -> Path:
    folder.mkdir(exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    return folder


def _run(client: TestClient, *argv: str) -> int:
    assert client.portal is not None
    return client.portal.call(partial(main, list(argv)))


def _product(client: TestClient, prefix: str, name: str, **values: Any) -> dict[str, Any]:
    response = client.post(f"{prefix}/products", json={"name": name, **values})
    assert response.status_code == 201, response.text
    return response.json()


def test_preview_writes_nothing_and_apply_is_repeatable(
    api_client: TestClient, prefix: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    whisky = _product(api_client, prefix, "가상 위스키")
    renamed = _product(api_client, prefix, "가상 와인", vintage=2019)
    removed = _product(api_client, prefix, "가상 맥주")
    damaged = _product(api_client, prefix, "가상 사케")
    raw = _prepared()
    bundle = _bundle(
        tmp_path / "bundle",
        [
            _item(whisky, raw, "a.png"),
            _item(renamed, raw, "a.png", vintage=2018),
            _item(removed, raw, "a.png"),
            _item(damaged, raw, "b.png"),
        ],
        {"a.png": raw, "b.png": b"broken"},
    )
    assert api_client.delete(f"{prefix}/products/{removed['id']}").status_code == 204

    assert _run(api_client, str(bundle)) == 1
    preview = capsys.readouterr().out
    assert "적용할 이미지: 1" in preview and "적용함: 0" in preview
    assert "건너뜀: 2" in preview and "읽을 수 없는 이미지: 1" in preview
    assert "가상" not in preview
    for product_id in (renamed["id"], removed["id"], damaged["id"]):
        assert product_id in preview
    path = f"{prefix}/products/{whisky['id']}"
    assert api_client.get(path).json()["cover_attachment_id"] is None
    assert list(Path(get_settings().upload_dir).rglob("*.webp")) == []

    assert _run(api_client, str(bundle), "--apply") == 1
    assert "적용함: 1" in capsys.readouterr().out
    after = api_client.get(path).json()
    assert after["cover_attachment_id"] and after["updated_at"] == whisky["updated_at"]
    assert (
        api_client.get(f"{prefix}/products/{renamed['id']}").json()["cover_attachment_id"] is None
    )

    assert _run(api_client, str(bundle), "--apply") == 1
    assert "이미 적용됨: 1" in capsys.readouterr().out
    assert api_client.get(path).json() == after


def test_cover_picked_in_the_app_is_never_overwritten(
    api_client: TestClient, prefix: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    product = _product(api_client, prefix, "가상 위스키")
    mine, other = _prepared("navy"), _prepared("maroon")
    picked = _item(product, mine, "mine.png")
    picked["source"]["match"] = "chosen"
    first = _bundle(tmp_path / "first", [picked], {"mine.png": mine})
    second = _bundle(tmp_path / "second", [_item(product, other, "o.png")], {"o.png": other})
    assert _run(api_client, str(first), "--apply") == 0
    before = api_client.get(f"{prefix}/products/{product['id']}").json()
    assert _run(api_client, str(second), "--apply") == 0
    assert "직접 고른 대표가 있어 건너뜀: 1" in capsys.readouterr().out
    assert api_client.get(f"{prefix}/products/{product['id']}").json() == before


def test_long_run_reports_how_far_it_has_got(
    api_client: TestClient,
    prefix: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("scripts.import_covers.PROGRESS_EVERY", 2)
    raw = _prepared()
    items = [
        _item(_product(api_client, prefix, f"가상 위스키 {n}"), raw, "a.png") for n in range(5)
    ]
    bundle = _bundle(tmp_path / "bundle", items, {"a.png": raw})
    assert _run(api_client, str(bundle)) == 0
    printed = capsys.readouterr()
    assert printed.err.split() == ["2/5", "4/5"]
    assert "적용할 이미지: 5" in printed.out


def test_unusable_bundles_stop_before_writing(
    api_client: TestClient, prefix: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    product = _product(api_client, prefix, "가상 위스키")
    raw = _prepared()
    outside = _item(product, raw, "../a.png")
    twice = [_item(product, raw, "a.png")] * 2
    no_source = _item(product, raw, "a.png", source={"image_url": "ftp://x", "match": "exact"})
    for index, items in enumerate(([outside], twice, [no_source])):
        bundle = _bundle(tmp_path / str(index), items, {"a.png": raw})
        assert _run(api_client, str(bundle), "--apply") == 2
    assert _run(api_client, str(tmp_path / "missing"), "--apply") == 2
    assert "묶음을 읽을 수 없습니다" in capsys.readouterr().err
    unknown = _item({"id": str(uuid.uuid4()), "name": "없음", "vintage": None}, raw, "a.png")
    assert _run(api_client, str(_bundle(tmp_path / "x", [unknown], {"a.png": raw})), "--apply") == 0
    path = f"{prefix}/products/{product['id']}"
    assert api_client.get(path).json()["cover_attachment_id"] is None
