"""coverage.py의 행+분기 합산 기준과 별도로 순수 분기 비율을 검사한다."""

import json
import sys
from pathlib import Path

MINIMUM = 85


def check(report: Path) -> int:
    try:
        totals = json.loads(report.read_bytes())["totals"]
        hit = totals["covered_branches"]
        total = totals["num_branches"]
        if type(total) is not int or type(hit) is not int or not 0 <= hit <= total or total == 0:
            raise ValueError
    except OSError, KeyError, ValueError, TypeError:
        print("분기 수가 기록된 coverage.py JSON 보고서가 필요합니다", file=sys.stderr)
        return 2
    print(f"Python 분기 {hit}/{total} ({100 * hit / total:.2f}%), 기준 {MINIMUM}%")
    return int(hit * 100 < MINIMUM * total)


if __name__ == "__main__":
    sys.exit(check(Path(sys.argv[1])))
