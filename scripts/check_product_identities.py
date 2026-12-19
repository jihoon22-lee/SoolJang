"""0024 사전 검사. 명시한 DB에서 읽기만 수행하고 제품명·기록·사용자 계정을 출력하지 않는다."""

import json
import os

from sqlalchemy import create_engine, text

from sooljang.infrastructure.database.migrations.identity_v24 import inspect_identities


def main() -> int:
    url = os.environ.get("SOOLJANG_DATABASE_URL")
    if not url:
        raise SystemExit("검사할 SOOLJANG_DATABASE_URL 환경 변수를 명시하세요")
    with create_engine(url).begin() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        report = inspect_identities(connection)
    print(
        json.dumps(
            {
                "changed": len(report.updates),
                "invalid_ids": report.invalid,
                "conflict_groups": report.conflicts,
            },
            default=str,
        )
    )
    return int(bool(report.invalid or report.conflicts))


if __name__ == "__main__":
    raise SystemExit(main())
