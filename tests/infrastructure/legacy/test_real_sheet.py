"""실제 레거시 시트에 대한 대조 검증 (opt-in).

실제 개인 기록과 그 합계는 저장소에 커밋하지 않으므로 기본적으로 건너뛴다. 시트와 기준값
파일을 환경 변수로 지정하면 실행된다. 기준값의 항목은 `docs/legacy-schema.md` §5 에 있다.

    export SOOLJANG_LEGACY_SHEET=<시트> SOOLJANG_LEGACY_BASELINE=<기준값>
    uv run pytest -m requires_legacy_sheet

Task 11(임포터)이 같은 기준값을 재사용한다. 파서 단계에서 이미 어긋나면 임포터를 만들 이유가
없으므로 여기서 먼저 확인한다.
"""

from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from sooljang.infrastructure.legacy.records import ParseReport, parse_sheet

pytestmark = pytest.mark.requires_legacy_sheet

# 엑셀 셀 서식이 원 단위 미만을 절삭해 표시하므로 합계행과 소액 차이가 난다.
DISPLAY_ROUNDING_TOLERANCE = Decimal(10)
#: 평균 칸도 원 단위로 표시된다.
AVERAGE_ROUNDING_TOLERANCE = Decimal(2)
RATING_TOLERANCE = Decimal("0.1")


@pytest.fixture(scope="module")
def report(legacy_sheet: Path) -> ParseReport:
    return parse_sheet(legacy_sheet)


def test_record_count_matches_measured_value(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    assert report.record_count == legacy_baseline["records"]


def test_bottle_count_totals_match_sheet_total_row(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    for name in ("purchased", "consumed", "in_stock", "unopened", "opened"):
        assert getattr(report, f"total_{name}") == legacy_baseline[name], name


def test_bottle_count_totals_are_internally_consistent(report: ParseReport) -> None:
    assert report.total_purchased - report.total_consumed == report.total_in_stock
    assert report.total_unopened + report.total_opened == report.total_in_stock


def test_amount_totals_match_within_display_rounding(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    listed = abs(report.total_list_amount - legacy_baseline["list_total"])
    paid = abs(report.total_paid_amount - legacy_baseline["paid_total"])

    assert listed <= DISPLAY_ROUNDING_TOLERANCE
    assert paid <= DISPLAY_ROUNDING_TOLERANCE


def test_volume_total_matches(report: ParseReport, legacy_baseline: dict[str, Any]) -> None:
    assert report.total_volume_ml == legacy_baseline["volume_ml"]


def test_sheet_price_averages_divide_by_every_bottle(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    """시트의 평균은 가격을 적지 않은 병까지 나눈 값이다. 앱의 평균과 모수가 다르다."""
    averages = {
        "avg_list_price": report.total_list_amount / report.total_purchased,
        "avg_paid_price": report.total_paid_amount / report.total_purchased,
        "avg_price_per_100ml": report.total_list_amount * 100 / report.total_volume_ml,
    }

    for name, value in averages.items():
        assert abs(value - legacy_baseline[name]) <= AVERAGE_ROUNDING_TOLERANCE, name


def test_personal_rating_average_matches(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    ratings = [r.personal_rating for r in report.records if r.personal_rating is not None]
    average = sum(ratings, Decimal(0)) / len(ratings)

    assert abs(average - Decimal(legacy_baseline["avg_rating"])) <= RATING_TOLERANCE


def test_every_record_receives_a_category(report: ParseReport) -> None:
    """`종류` forward-fill 이 전체 행을 덮어야 한다. 전파 실패는 0건이어야 한다."""
    missing = [record.line_number for record in report.records if record.category is None]

    assert missing == []


def test_unique_vendor_count_matches(report: ParseReport, legacy_baseline: dict[str, Any]) -> None:
    assert len(report.unique_vendors) == legacy_baseline["vendors"]


def test_multi_vendor_rows_are_detected(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    assert len(report.multi_vendor_records) == legacy_baseline["multi_vendor_rows"]


def test_statistics_blocks_are_excluded(report: ParseReport) -> None:
    """합계행 이후의 통계 블록이 데이터로 잡히지 않아야 한다."""
    assert report.block is not None
    assert report.block.total_row_lines, "본 테이블 합계행을 찾아야 한다"
    total_line = report.block.total_row_lines[0]
    assert all(record.line_number < total_line for record in report.records)


def test_blank_row_inside_data_was_passed_through(report: ParseReport) -> None:
    assert report.block is not None
    assert report.block.skipped_blank_lines, "데이터 구간 중간의 빈 행을 통과해야 한다"


def test_vintage_extraction_finds_expected_row_count(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    """이름이 `, YYYY` 로 끝나는 행을 모두 찾는다."""
    with_vintage = [record for record in report.records if record.vintage is not None]

    assert len(with_vintage) == legacy_baseline["vintage_rows"]


def test_external_rating_source_tags_are_recognized(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    """출처 태그별 개수. 태그가 없는 평점은 빈 이름으로 센다."""
    codes = Counter(
        rating.source_code or "" for record in report.records for rating in record.external_ratings
    )

    assert codes == legacy_baseline["external_ratings"]


def test_foreign_currency_rows_are_detected(
    report: ParseReport, legacy_baseline: dict[str, Any]
) -> None:
    """비고에 외화·환율이 적힌 행을 모두 찾는다."""
    with_foreign = [record for record in report.records if record.foreign_price is not None]

    assert len(with_foreign) == legacy_baseline["foreign_rows"]


def test_unit_prices_reproduce_sheet_average_columns(
    report: ParseReport, legacy_sheet: Path, legacy_baseline: dict[str, Any]
) -> None:
    """총액 ÷ 병수 환산이 시트의 평단가 컬럼과 일치해야 한다.

    `docs/legacy-schema.md` §4.2 에서 검증한 관계다. 파서가 같은 결과를 내는지 확인한다.
    """
    from sooljang.infrastructure.legacy.blocks import read_rows
    from sooljang.infrastructure.legacy.normalize import parse_money
    from sooljang.infrastructure.legacy.records import COL_LIST_UNIT

    rows = read_rows(legacy_sheet)
    compared = mismatched = 0

    for record in report.records:
        sheet_unit = parse_money(rows[record.line_number - 1][COL_LIST_UNIT])
        if sheet_unit is None or record.unit_list_price is None:
            continue
        compared += 1
        # 시트 값은 원 단위로 절삭 표시되므로 1원 이내 차이를 허용한다.
        if abs(record.unit_list_price - sheet_unit) > Decimal("1.5"):
            mismatched += 1

    assert compared >= legacy_baseline["unit_price_rows_at_least"]
    assert mismatched == 0
