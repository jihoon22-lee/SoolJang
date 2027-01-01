"""통계 대시보드가 실제 레거시 시트를 재현하는지 검증 (opt-in).

실제 개인 기록과 그 합계는 커밋하지 않으므로 기본적으로 건너뛴다.
`tests/api/test_legacy_import_real.py` 와 같은 방식으로 실행한다.

    export SOOLJANG_LEGACY_SHEET=<시트> SOOLJANG_LEGACY_BASELINE=<기준값>
    uv run pytest -m requires_legacy_sheet

Task 11 의 임포트 검증이 "적재된 원자료가 엑셀 합계행과 같은가"를 봤다면, 이 테스트는
"그 위에서 계산한 통계가 맞는가"를 본다. 합계는 시트의 기준값과 비교한다. 평균과 순위는
v2.0 부터 시트와 계산 규칙이 달라(`docs/legacy-schema.md` §5) 시트에서 따로 계산한 값과
비교한다.
"""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sooljang.infrastructure.legacy.records import LegacyRecord, parse_sheet

pytestmark = pytest.mark.requires_legacy_sheet

#: 엑셀 셀 서식이 원 단위 미만을 절삭해 표시하므로 소액 차이를 허용한다.
AMOUNT_TOLERANCE = Decimal(20)
#: 평균은 반올림 경로가 여러 번 겹쳐 원 단위 아래에서 차이가 날 수 있다.
AVERAGE_TOLERANCE = Decimal(2)
RATING_TOLERANCE = Decimal("0.1")


@pytest.fixture
def committed(api_client: TestClient, prefix: str, legacy_sheet: Path) -> Any:
    with legacy_sheet.open("rb") as handle:
        response = api_client.post(
            f"{prefix}/imports/legacy:commit",
            files={"file": (legacy_sheet.name, handle, "text/csv")},
        )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture(scope="module")
def records(legacy_sheet: Path) -> list[LegacyRecord]:
    return [record for record in parse_sheet(legacy_sheet).records if record.purchased_count > 0]


def _identity(record: LegacyRecord) -> tuple[str, int | None, Decimal | None]:
    """한 제품으로 합쳐지는 행의 기준. 이름·빈티지·도수가 같으면 같은 제품이다."""
    return record.normalized_name, record.vintage, record.abv


def test_summary_reproduces_sheet_totals(
    api_client: TestClient, prefix: str, committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    summary = api_client.get(f"{prefix}/stats/summary").json()

    for name in ("purchased", "consumed", "in_stock", "unopened", "opened"):
        assert summary[f"{name}_count"] == legacy_baseline[name], name
    assert summary["total_volume_ml"] == legacy_baseline["volume_ml"]
    for name in ("list_total", "paid_total"):
        assert abs(Decimal(summary[name]) - legacy_baseline[name]) <= AMOUNT_TOLERANCE, name
    assert summary["vendor_count"] <= legacy_baseline["vendors"]


def test_summary_averages_leave_out_unrecorded_prices(
    api_client: TestClient, prefix: str, committed: Any, records: list[LegacyRecord]
) -> None:
    """가격을 적지 않은 병은 평균의 모수에서 빠진다. 0원(선물)은 들어간다."""
    listed = [record for record in records if record.list_total is not None]
    paid = [record for record in records if record.paid_total is not None]
    paid_total = sum((record.paid_total for record in paid if record.paid_total), Decimal(0))
    paid_volume = sum(
        record.volume_ml * record.purchased_count for record in paid if record.volume_ml is not None
    )
    expected = {
        "avg_list_price": sum(
            (record.list_total for record in listed if record.list_total), Decimal(0)
        )
        / sum(record.purchased_count for record in listed),
        "avg_paid_price": paid_total / sum(record.purchased_count for record in paid),
        "avg_price_per_100ml": paid_total * 100 / paid_volume,
    }

    summary = api_client.get(f"{prefix}/stats/summary").json()

    assert len(listed) < len(records), "가격이 빈 행이 있어야 모수 규칙을 확인할 수 있다"
    for name, value in expected.items():
        assert abs(Decimal(summary[name]) - value) <= AVERAGE_TOLERANCE, name


def test_summary_rating_averages_products_on_the_ten_point_scale(
    api_client: TestClient, prefix: str, committed: Any, records: list[LegacyRecord]
) -> None:
    """시트의 6점 평점은 10점 정수로 옮겨지고, 평균은 행이 아니라 제품마다 한 번 센다."""
    ratings: dict[Any, Decimal | None] = {}
    for record in records:
        ratings.setdefault(_identity(record), record.personal_rating)
    scaled = [
        (rating * 10 / 6).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        for rating in ratings.values()
        if rating is not None
    ]

    summary = api_client.get(f"{prefix}/stats/summary").json()

    expected = sum(scaled, Decimal(0)) / len(scaled)
    assert abs(Decimal(summary["avg_personal_rating"]) - expected) <= RATING_TOLERANCE


def test_category_rollup_reproduces_top_level_bottle_counts(
    api_client: TestClient, prefix: str, committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    """주종 롤업 병수는 반올림이 끼어들지 않는 정수 합계라 정확히 일치해야 한다."""
    stats = api_client.get(f"{prefix}/stats/by-category").json()
    by_name = {stat["name"]: stat["bottle_count"] for stat in stats}
    expected = legacy_baseline["category_bottles"]

    assert {name: by_name.get(name) for name in expected} == expected
    assert sum(expected.values()) == legacy_baseline["purchased"]


def test_list_price_per_100ml_leader_matches_sheet(
    api_client: TestClient, prefix: str, committed: Any, legacy_baseline: dict[str, Any]
) -> None:
    """시트의 `100ml당 가격` 은 정가 기준이라 앱의 보조 지표 `price_per_100ml_list` 와 같다."""
    leader: tuple[Decimal, str] = (Decimal(0), "")
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 200} | ({"cursor": cursor} if cursor else {})
        page = api_client.get(f"{prefix}/products", params=params).json()
        for item in page["items"]:
            value = item["metrics"]["price_per_100ml_list"]
            if value is not None:
                leader = max(leader, (Decimal(value), item["name"]))
        cursor = page["next_cursor"]
        if cursor is None:
            break

    expected = legacy_baseline["top_price_per_100ml"]
    assert expected["name"] in leader[1]
    assert abs(leader[0] - expected["value"]) <= AVERAGE_TOLERANCE


def test_rankings_price_per_100ml_leader_uses_paid_price(
    api_client: TestClient, prefix: str, committed: Any, records: list[LegacyRecord]
) -> None:
    """앱의 100ml당 가격 순위는 실구매가 기준이다."""
    paid: defaultdict[Any, Decimal] = defaultdict(Decimal)
    volume: defaultdict[Any, int] = defaultdict(int)
    for record in records:
        if record.paid_total is None or record.volume_ml is None:
            continue
        paid[_identity(record)] += record.paid_total
        volume[_identity(record)] += record.volume_ml * record.purchased_count
    expected = max(paid[key] * 100 / volume[key] for key in paid)

    rankings = api_client.get(f"{prefix}/stats/rankings", params={"limit": 1}).json()

    top = rankings["by_price_per_100ml"][0]
    assert abs(Decimal(top["value"]) - expected) <= AVERAGE_TOLERANCE
