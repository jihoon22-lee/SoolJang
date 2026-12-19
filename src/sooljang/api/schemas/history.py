"""구매·병·시음의 변경 이력과 시음 정정 요청."""

import datetime
import uuid
from typing import Any

from pydantic import AwareDatetime, BaseModel


class HistoryEventOut(BaseModel):
    at: datetime.datetime
    action: str
    detail: dict[str, Any]
    labels: dict[str, str]
    # 과거 앱이 받던 기본 응답에는 다음 필드를 넣지 않는다.
    id: uuid.UUID | None = None
    record_updated_at: datetime.datetime | None = None
    can_revert: bool = False
    can_restore: bool = False


class RevertTastingRequest(BaseModel):
    if_unmodified_since: AwareDatetime
