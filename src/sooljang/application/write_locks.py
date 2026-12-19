"""여러 기존 부모를 쓰는 import·sync와 온라인 쓰기의 공통 진입 잠금."""

import hashlib
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.api.errors import ConflictError


class StaleVersionError(ConflictError):
    """입력 오류와 구별해 웹이 최신 기록 재조회를 안내할 수 있게 한다."""

    error_type = "stale-version"


def check_version(updated_at: datetime, if_unmodified_since: datetime | None) -> None:
    """행을 잠근 다음, 마지막 조회 이후 다른 요청이 내용을 바꿨는지 확인한다."""
    if if_unmodified_since is not None and updated_at != if_unmodified_since:
        raise StaleVersionError(
            "다른 화면에서 기록을 수정했습니다. 최신 내용을 확인한 뒤 다시 저장하세요"
        )


async def lock_user_writes(session: AsyncSession, user_id: uuid.UUID) -> None:
    """행 잠금보다 먼저 얻는다. 기존 sync-user 키를 그대로 사용한다."""
    key = int.from_bytes(
        hashlib.blake2b(b"sync-user" + user_id.bytes, digest_size=8).digest(), signed=True
    )
    await session.execute(select(func.pg_advisory_xact_lock(key)))
