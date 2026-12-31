"""같은 요청인지 판단하는 지문은 배포를 사이에 두고 다시 보낸 요청도 알아봐야 한다."""

import datetime
import uuid
from typing import Any

import pytest

from sooljang.api.schemas.tasting import TastingCreate
from sooljang.application.idempotency import Creation

# `bottle_remaining_ml`이 없던 v2.0.3 코드로 계산해 고정한 값이다.
BEFORE_NEW_FIELD = "5d51f91149b8eea4f33343ea24c96df298d8e5a618d801f02d2c0a1309b14235"


def _digest(**extra: Any) -> str:
    payload = TastingCreate(
        tasted_on=datetime.date(2026, 12, 31),
        bottle_id=uuid.UUID(int=2),
        poured_ml=30,
        rating=8,
        note="합성 메모",
        flavor_tags=["바닐라"],
        sensory_profile={"body": 3},
        place="집",
        **extra,
    )
    return Creation(uuid.UUID(int=1), "tasting", "key", payload)._digest()


@pytest.mark.parametrize("extra", [{}, {"bottle_remaining_ml": None}])
def test_request_sent_before_the_release_keeps_its_fingerprint(extra: dict[str, Any]) -> None:
    assert _digest(**extra) == BEFORE_NEW_FIELD


def test_left_amount_makes_it_a_different_request() -> None:
    assert len({_digest(), _digest(bottle_remaining_ml=0), _digest(bottle_remaining_ml=350)}) == 3
