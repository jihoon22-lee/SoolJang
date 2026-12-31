"""동일한 생성 요청을 한 번만 수행한다. 호출자는 먼저 사용자별 쓰기 잠금을 얻는다."""

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.api.errors import ConflictError
from sooljang.infrastructure.database.models import CreateReceipt

# 나중에 생긴 선택 항목이다. 비어 있으면 지문에서 빼야, 배포 전에 답을 못 받은 요청을 같은
# 키로 다시 보냈을 때 다른 내용으로 오해하지 않는다.
_ADDED_LATER = frozenset({"bottle_remaining_ml"})


@dataclass(frozen=True)
class Creation:
    user_id: uuid.UUID
    operation: Literal["product", "purchase", "tasting"]
    key: str | None
    payload: BaseModel

    def _identity(self) -> tuple[uuid.UUID, str, str]:
        return self.user_id, self.operation, hashlib.sha256((self.key or "").encode()).hexdigest()

    def _digest(self) -> str:
        body = {
            name: value
            for name, value in self.payload.model_dump(mode="json").items()
            if value is not None or name not in _ADDED_LATER
        }
        normalized = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(normalized.encode()).hexdigest()

    async def existing(self, session: AsyncSession) -> uuid.UUID | None:
        if self.key is None:
            return None
        row = await session.get(CreateReceipt, self._identity())
        if row is None:
            return None
        if row.request_hash != self._digest():
            raise ConflictError("이미 다른 내용으로 저장된 요청입니다. 기존 기록을 확인하세요")
        return row.entity_id

    def remember(self, session: AsyncSession, entity_id: uuid.UUID) -> None:
        # 생성 트랜잭션이 실패하면 키도 함께 롤백되어 재시도가 가능하다.
        if self.key is not None:
            session.add(
                CreateReceipt(
                    user_id=self.user_id,
                    operation=self.operation,
                    key_hash=self._identity()[2],
                    request_hash=self._digest(),
                    entity_id=entity_id,
                )
            )
