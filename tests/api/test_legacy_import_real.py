"""실제 레거시 시트 적재 검증 (opt-in).

실제 개인 기록과 그 합계는 커밋하지 않으므로 기본적으로 건너뛴다. 시트와 기준값 파일을
환경 변수로 지정하면 실행된다. 기준값의 항목은 `docs/legacy-schema.md` §5 에 있다.

    export SOOLJANG_LEGACY_SHEET=<시트> SOOLJANG_LEGACY_BASELINE=<기준값>
    uv run pytest -m requires_legacy_sheet

파서 단계(Task 6)에서 이미 파싱 정확성을 확인했다. 이 테스트는 **적재 후에도 같은 값이
나오는지** 를 본다. 파싱이 맞아도 적재에서 병수를 잘못 배분하거나 중복을 만들면 지표가
어긋난다.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.requires_legacy_sheet

#: 엑셀 셀 서식이 원 단위 미만을 절삭해 표시하므로 소액 차이를 허용한다.
AMOUNT_TOLERANCE = Decimal(20)


def _upload(client: TestClient, prefix: str, sheet: Path, action: str) -> Any:
    with sheet.open("rb") as handle:
        return client.post(
            f"{prefix}/imports/legacy:{action}",
            files={"file": (sheet.name, handle, "text/csv")},
        )


@pytest.fixture
def analysis(api_client: TestClient, prefix: str, legacy_sheet: Path) -> Any:
    response = _upload(api_client, prefix, legacy_sheet, "analyze")
    assert response.status_code == 200, response.text
    return response.json()


def test_analysis_record_count_matches(analysis: Any, legacy_baseline: dict[str, Any]) -> None:
    assert analysis["block"]["record_count"] == legacy_baseline["records"]


def test_analysis_excludes_statistics_blocks(
    analysis: Any, legacy_baseline: dict[str, Any]
) -> None:
    block = analysis["block"]
    assert block["skipped_blank_lines"] == legacy_baseline["blank_lines"]
    assert block["total_row_lines"] == legacy_baseline["total_lines"]
    assert block["excluded_line_count"] == legacy_baseline["excluded_lines"]


def test_analysis_totals_match_sheet(analysis: Any, legacy_baseline: dict[str, Any]) -> None:
    totals = analysis["totals"]
    assert totals["source_rows"] == legacy_baseline["records"]
    assert totals["bottles"] == legacy_baseline["purchased"]
    assert totals["volume_ml"] == legacy_baseline["volume_ml"]
    assert abs(Decimal(totals["list_amount"]) - legacy_baseline["list_total"]) <= AMOUNT_TOLERANCE
    assert abs(Decimal(totals["paid_amount"]) - legacy_baseline["paid_total"]) <= AMOUNT_TOLERANCE
    assert totals["vendors"] <= legacy_baseline["vendors"]


def test_analysis_reports_rows_needing_manual_split(
    analysis: Any, legacy_baseline: dict[str, Any]
) -> None:
    """구매처가 여러 곳인 행 중 분할하지 못한 것을 사용자에게 알려야 한다."""
    review = analysis["review"]
    split = len(review["split_vendor_rows"])
    unsplit = len(review["unsplit_vendor_rows"])

    assert split + unsplit > 0
    assert split + unsplit <= legacy_baseline["multi_vendor_rows"]


# --- 실제 적재 ---------------------------------------------------------------


@pytest.fixture
def committed(api_client: TestClient, prefix: str, legacy_sheet: Path) -> Any:
    response = _upload(api_client, prefix, legacy_sheet, "commit")
    assert response.status_code == 201, response.text
    return response.json()


def test_commit_has_no_failed_rows(committed: Any) -> None:
    assert committed["failed_rows"] == [], f"실패 행: {committed['failed_rows'][:5]}"


def test_commit_creates_expected_bottle_count(
    committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    assert committed["bottles_created"] == legacy_baseline["purchased"]


def test_commit_creates_all_products(committed: Any, legacy_baseline: dict[str, Any]) -> None:
    """행 수와 제품 수는 다르다. 같은 이름·빈티지·도수는 한 제품으로 합쳐진다.

    합쳐진 행도 구매 건은 각각 만들어지므로 병수 총합은 보존된다.
    """
    total = committed["products_created"] + committed["products_reused"]
    assert total == legacy_baseline["records"]
    assert committed["products_created"] < legacy_baseline["records"]
    assert committed["products_reused"] > 0


def test_committed_metrics_reproduce_sheet_totals(
    api_client: TestClient, prefix: str, committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    """적재 후 파생 지표 합계가 엑셀 합계행과 일치해야 한다."""
    totals = {
        "purchased": 0,
        "consumed": 0,
        "in_stock": 0,
        "unopened": 0,
        "opened": 0,
    }
    paid = Decimal(0)
    listed = Decimal(0)
    volume = 0

    cursor: str | None = None
    seen = 0
    while True:
        params: dict[str, Any] = {"limit": 200}
        if cursor:
            params["cursor"] = cursor
        page = api_client.get(f"{prefix}/products", params=params).json()
        for item in page["items"]:
            metrics = item["metrics"]
            totals["purchased"] += metrics["purchased_count"]
            totals["consumed"] += metrics["consumed_count"]
            totals["in_stock"] += metrics["in_stock_count"]
            totals["unopened"] += metrics["unopened_count"]
            totals["opened"] += metrics["opened_count"]
            if metrics["list_total"]:
                listed += Decimal(metrics["list_total"])
            if metrics["paid_total"]:
                paid += Decimal(metrics["paid_total"])
            volume += metrics["total_volume_ml"]
            seen += 1
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert totals == {name: legacy_baseline[name] for name in totals}
    assert abs(listed - legacy_baseline["list_total"]) <= AMOUNT_TOLERANCE
    assert abs(paid - legacy_baseline["paid_total"]) <= AMOUNT_TOLERANCE
    assert volume == legacy_baseline["volume_ml"]
    # 커서 페이지네이션으로 전부 순회했는지 확인한다.
    assert seen > 0


def test_committed_vendors_match_measured_count(
    api_client: TestClient, prefix: str, committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    vendors = api_client.get(f"{prefix}/vendors").json()

    # 분할한 구매처 이름이 힌트를 떼고 정규화되므로 시트의 고유 구매처 수 이하다.
    assert 0 < len(vendors) <= legacy_baseline["vendors"]


def test_rerun_on_real_sheet_is_idempotent(
    api_client: TestClient, prefix: str, legacy_sheet: Path, legacy_baseline: dict[str, Any]
) -> None:
    """실제 시트를 두 번 넣어도 중복이 생기지 않아야 한다."""
    first = _upload(api_client, prefix, legacy_sheet, "commit").json()
    second = _upload(api_client, prefix, legacy_sheet, "commit").json()

    assert first["products_created"] + first["products_reused"] == legacy_baseline["records"]
    assert second["products_created"] == 0
    assert second["bottles_created"] == 0
    assert second["purchases_skipped"] > 0
