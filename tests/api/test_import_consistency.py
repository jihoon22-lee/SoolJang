"""CSV 원문 검증과 제품·구매 출처 보존."""

import csv
import hashlib
import io

import psycopg
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from sooljang.infrastructure.legacy.blocks import MAIN_HEADER
from tests.conftest import _database_url


def _sheet(*names: str, encoding: str = "cp949", vendor: str = "동네 마트") -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(MAIN_HEADER)
    for name in names:
        row = [""] * len(MAIN_HEADER)
        row[:4] = [name, "700ml", "40%", "위스키"]
        row[6] = "70000"
        row[10:16] = ["2", "0", "2", "2", "0", vendor]
        writer.writerow(row)
    return buf.getvalue().encode(encoding)


def _upload(
    client: TestClient, prefix: str, action: str, raw: bytes, digest: str | None = None
) -> Response:
    return client.post(
        f"{prefix}/imports/legacy:{action}",
        files={"file": ("test.csv", raw, "text/csv")},
        data={"file_sha256": digest} if digest is not None else {},
    )


@pytest.mark.parametrize("encoding", ["cp949", "utf-8", "utf-8-sig"])
def test_all_advertised_encodings_preserve_distinct_cjk_names(
    api_client: TestClient, prefix: str, encoding: str
) -> None:
    names = ["白州", "山崎", "余市", "竹鶴", "白雪"]
    sheet = _sheet(*names, encoding=encoding)
    analysis = _upload(api_client, prefix, "analyze", sheet)
    assert analysis.status_code == 200, analysis.text
    assert analysis.json()["totals"]["products"] == len(names)
    assert analysis.json()["review"]["merge_group_count"] == 0
    assert analysis.json()["file_sha256"] == hashlib.sha256(sheet).hexdigest()
    result = _upload(api_client, prefix, "commit", sheet, analysis.json()["file_sha256"])
    assert result.status_code == 201, result.text
    assert result.json()["products_created"] == result.json()["skus_created"] == len(names)
    assert result.json()["bottles_created"] == 2 * len(names)
    assert result.json()["failed_rows"] == []
    imported = api_client.get(f"{prefix}/products").json()["items"]
    assert {row["name"] for row in imported} == set(names)


def test_commit_checks_the_exact_bytes_reviewed_before_writing(
    api_client: TestClient, prefix: str
) -> None:
    snapshot = _upload(api_client, prefix, "analyze", _sheet("첫 파일")).json()
    changed = _sheet("바뀐 파일")
    assert (
        _upload(api_client, prefix, "commit", changed, snapshot["file_sha256"]).status_code == 409
    )
    assert _upload(api_client, prefix, "commit", changed, "잘못된 확인값").status_code == 422
    assert api_client.get(f"{prefix}/products").json()["items"] == []


def test_empty_identity_is_a_reported_row_failure_instead_of_an_automatic_merge(
    api_client: TestClient, prefix: str
) -> None:
    sheet = _sheet("!!!", "한글 이름", "...")
    preview = _upload(api_client, prefix, "analyze", sheet).json()
    assert preview["totals"]["products"] == 1
    assert preview["review"]["failing_rows"] == [2, 4]
    result = _upload(api_client, prefix, "commit", sheet).json()
    assert result["failed_rows"] == preview["review"]["failures"]
    assert result["products_created"] == 1 and result["bottles_created"] == 2


def test_reimport_after_split_rename_and_price_edit_does_not_recreate_source(
    api_client: TestClient, prefix: str
) -> None:
    sheet = _sheet("원본 제품", vendor="첫 상점\n둘째 상점")
    assert _upload(api_client, prefix, "commit", sheet).json()["bottles_created"] == 2
    original = api_client.get(f"{prefix}/purchases").json()[0]
    product_id = api_client.get(f"{prefix}/products").json()["items"][0]["id"]
    split = api_client.post(
        f"{prefix}/purchases/{original['id']}:split",
        json={"parts": [{"quantity": 1}, {"quantity": 1}]},
    )
    assert split.status_code == 200
    first, second = split.json()
    assert first["import_note"] == second["import_note"] == original["import_note"]
    edited = api_client.patch(
        f"{prefix}/purchases/{first['id']}", json={"unit_paid_price": "40000"}
    )
    assert edited.status_code == 200
    renamed = api_client.patch(f"{prefix}/products/{product_id}", json={"name": "수정한 제품"})
    assert renamed.status_code == 200
    for raw in (sheet, sheet.decode("cp949").encode("utf-8-sig")):
        repeated = _upload(api_client, prefix, "commit", raw).json()
        assert repeated["products_created"] == repeated["purchases_created"] == 0
        assert repeated["bottles_created"] == 0 and repeated["purchases_skipped"] == 1
        assert repeated["failed_rows"] == []
    summary = api_client.get(f"{prefix}/stats/summary").json()
    assert summary["purchased_count"] == 2 and summary["paid_total"] == "75000.00"
    assert api_client.delete(f"{prefix}/products/{product_id}").status_code == 204
    repeated = _upload(api_client, prefix, "commit", sheet).json()
    assert repeated["products_created"] == repeated["purchases_created"] == 0
    assert repeated["purchases_skipped"] == 1


def test_previous_release_markers_match_literally_even_after_splitting(
    api_client: TestClient, prefix: str
) -> None:
    sheet = _sheet("먼저 가져온 제품", vendor="A%_마트")
    assert _upload(api_client, prefix, "commit", sheet).json()["purchases_created"] == 1
    purchase_id = api_client.get(f"{prefix}/purchases").json()[0]["id"]
    # 이전 버전은 분할 이전의 삭제된 구매에만 원본 표시가 남는다.
    api_client.post(
        f"{prefix}/purchases/{purchase_id}:split",
        json={"parts": [{"quantity": 1}, {"quantity": 1}]},
    )
    url = _database_url().replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url) as db:
        db.execute(
            "UPDATE purchase SET import_source_id = NULL, "
            "import_note = CASE WHEN deleted_at IS NOT NULL THEN import_note END"
        )
    other = _sheet("먼저 가져온 제품", vendor="A%")
    assert _upload(api_client, prefix, "commit", other).json()["purchases_created"] == 1
    repeated = _upload(api_client, prefix, "commit", sheet).json()
    assert repeated["purchases_created"] == 0 and repeated["purchases_skipped"] == 1
    assert api_client.get(f"{prefix}/stats/summary").json()["purchased_count"] == 4


def test_import_reuses_a_deleted_vendor_without_discarding_the_note(
    api_client: TestClient, prefix: str
) -> None:
    vendor = api_client.post(f"{prefix}/vendors", json={"name": "동네 마트", "note": "메모"}).json()
    assert api_client.delete(f"{prefix}/vendors/{vendor['id']}").status_code == 204
    result = _upload(api_client, prefix, "commit", _sheet("새로운 제품")).json()
    assert result["failed_rows"] == [] and result["purchases_created"] == 1
    assert api_client.get(f"{prefix}/vendors").json()[0]["note"] == "메모"


def test_import_keeps_distinct_identical_rows_and_vendor_shares_on_repetition(
    api_client: TestClient, prefix: str
) -> None:
    sheet = _sheet("동일", "동일", vendor="같은 곳 * 1\n같은 곳 * 1")
    first = _upload(api_client, prefix, "commit", sheet).json()
    assert first["purchases_created"] == 4 and first["bottles_created"] == 4
    second = _upload(api_client, prefix, "commit", sheet).json()
    assert second["purchases_created"] == 0 and second["purchases_skipped"] == 4


def test_row_reordering_and_an_extra_row_only_add_the_new_bottles(
    api_client: TestClient, prefix: str
) -> None:
    first = _upload(api_client, prefix, "commit", _sheet("기존 A", "기존 B")).json()
    assert first["bottles_created"] == 4
    reordered = _sheet("기존 B", "추가 행", "기존 A", encoding="utf-8-sig")
    second = _upload(api_client, prefix, "commit", reordered).json()
    assert second["purchases_created"] == second["products_created"] == 1
    assert second["bottles_created"] == 2 and second["purchases_skipped"] == 2


def test_decode_or_oversized_cell_errors_are_actionable(
    api_client: TestClient, prefix: str
) -> None:
    for raw in (b"\xff\xff", _sheet("가" * 140000, encoding="utf-8")):
        response = _upload(api_client, prefix, "analyze", raw)
        assert response.status_code == 422
        assert "CSV" in response.json()["detail"]
