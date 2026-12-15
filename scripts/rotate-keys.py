"""저장된 암호화 API 키를 현재 `SOOLJANG_SECRET_KEY` 로 재암호화(키 회전)한다.

사용 예:
    SOOLJANG_SECRET_KEY=<새_키> SOOLJANG_PREVIOUS_SECRET_KEYS=<이전_키> \
        uv run python scripts/rotate-keys.py
"""

from __future__ import annotations

import asyncio
import sys

from sqlalchemy import text

from sooljang.config import get_settings
from sooljang.infrastructure.database.session import get_session_factory
from sooljang.infrastructure.security.secrets import InvalidToken, rotate_secret


async def main() -> int:
    settings = get_settings()
    if not settings.previous_secret_keys:
        print("SOOLJANG_PREVIOUS_SECRET_KEYS 가 비어 있습니다.", file=sys.stderr)
        return 2

    factory = get_session_factory()
    rotated = 0
    async with factory() as session:
        table_exists = (
            await session.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                    "WHERE table_name = 'ai_provider_setting')"
                )
            )
        ).scalar()
        if not table_exists:
            print("ai_provider_setting 테이블이 없습니다. v2.0 마이그레이션 후 실행하세요.")
            return 1

        rows = (
            await session.execute(
                text(
                    "SELECT id, encrypted_api_key, extra_encrypted_secret "
                    "FROM ai_provider_setting "
                    "WHERE encrypted_api_key IS NOT NULL OR extra_encrypted_secret IS NOT NULL"
                )
            )
        ).all()
        for row_id, ciphertext, extra_ciphertext in rows:
            try:
                updated_primary = (
                    rotate_secret(
                        bytes(ciphertext),
                        master_key=settings.secret_key,
                        previous_keys=settings.previous_secret_keys,
                    )
                    if ciphertext is not None
                    else None
                )
                updated_extra = (
                    rotate_secret(
                        bytes(extra_ciphertext),
                        master_key=settings.secret_key,
                        previous_keys=settings.previous_secret_keys,
                    )
                    if extra_ciphertext is not None
                    else None
                )
            except InvalidToken:
                print(f"행 {row_id}: 복호화 실패 (키 누락). 작업을 중단합니다.", file=sys.stderr)
                return 1
            await session.execute(
                text(
                    "UPDATE ai_provider_setting "
                    "SET encrypted_api_key = :primary_val, extra_encrypted_secret = :extra_val "
                    "WHERE id = :id"
                ),
                {"primary_val": updated_primary, "extra_val": updated_extra, "id": row_id},
            )
            rotated += 1
        await session.commit()

    print(f"키 회전 완료: {rotated}건 재암호화")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
