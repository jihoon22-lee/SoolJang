"""구매처·생산자 이름 재사용 시 기존 이력과 메모를 보존한다."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.infrastructure.database.models import Producer, Vendor


async def find_vendor_for_write(
    session: AsyncSession, user_id: uuid.UUID, name: str
) -> Vendor | None:
    return await session.scalar(
        select(Vendor).where(Vendor.user_id == user_id, Vendor.name == name).with_for_update()
    )


async def find_producer_for_write(
    session: AsyncSession, user_id: uuid.UUID, name: str
) -> Producer | None:
    # 생산자 이름은 대소문자를 구분하지 않는다. 과거에 여러 표기가 있었으면
    # 활성 행을 우선하고, 삭제된 행 중에는 원문이 같은 행을 먼저 되살린다.
    return await session.scalar(
        select(Producer)
        .where(Producer.user_id == user_id, func.lower(Producer.name) == name.lower())
        .order_by(
            Producer.deleted_at.is_(None).desc(),
            (Producer.name == name).desc(),
            Producer.deleted_at.desc(),
        )
        .limit(1)
        .with_for_update()
    )
