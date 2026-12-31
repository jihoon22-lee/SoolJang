"""대표 이미지 후보 비교: 밖으로 나가는 내용의 범위와 답을 받아들이는 기준."""

from __future__ import annotations

import json
from typing import Any

import pytest

from sooljang.domain.cover_match import Drink, Reading
from sooljang.infrastructure.ai import cover_judge
from sooljang.infrastructure.ai.cover_judge import (
    Judge,
    Numbered,
    compare,
    compare_request,
    other_spelling,
    parse_comparison,
    spelling_request,
)
from sooljang.infrastructure.ai.providers import AiResponse
from sooljang.infrastructure.database.models.ai_settings import ProviderKind

DRINK = Drink("가상 양조장 12년", ("Imaginary 12",), "위스키 > 싱글몰트", 2016)
JUDGE = Judge(ProviderKind.OPENAI, "synthetic-token", "synthetic-model")  # scan-secrets-allow


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """AI 호출을 가로채 보낸 내용을 담고, `data` 에 넣어 둔 답을 돌려준다."""
    box: dict[str, Any] = {"data": {}}

    async def fake(**kwargs: Any) -> AiResponse:
        box["sent"] = kwargs
        return AiResponse(
            text="", data=box["data"], provider=kwargs["provider"], model=kwargs["model"]
        )

    monkeypatch.setattr(cover_judge, "generate_json", fake)
    return box


def test_requests_carry_only_name_type_and_vintage() -> None:
    images = [Numbered(3, "합성 상품 페이지", b"tile")]
    for text in (spelling_request(DRINK), compare_request(DRINK, images, "Imaginary 12yo")):
        payload = json.loads(text.split("\n", 1)[1])
        facts = payload.get("drink", payload)
        assert facts.pop("possible_label_spelling", "Imaginary 12yo") == "Imaginary 12yo"
        assert facts == {
            "name": "가상 양조장 12년",
            "other_names": ["Imaginary 12"],
            "type": "위스키 > 싱글몰트",
            "vintage": 2016,
        }


async def test_comparison_sends_each_numbered_picture_once(answers: dict[str, Any]) -> None:
    answers["data"] = {
        "pictures": [
            {"n": 2, "same": "yes", "year": 2016, "whole": True},
            {"n": 5, "same": "no", "year": None, "whole": True},
        ],
        "best": 2,
    }
    images = [Numbered(2, "둘째", b"tile-2"), Numbered(5, "다섯째", b"tile-5")]
    result = await compare(JUDGE, DRINK, images, None)
    assert result.best == 2
    assert result.readings == {2: Reading("yes", 2016, True), 5: Reading("no", None, True)}
    assert [image.data for image in answers["sent"]["images"]] == [b"tile-2", b"tile-5"]


async def test_both_questions_ask_claude_not_to_think_long(answers: dict[str, Any]) -> None:
    """제한 시간 안에 답을 받아야 하므로, 오래 생각하는 기본값을 쓰지 않는다."""
    await other_spelling(JUDGE, DRINK)
    assert answers["sent"]["claude_effort"] == "low"
    await compare(JUDGE, DRINK, [Numbered(1, "하나", b"tile")], None)
    assert answers["sent"]["claude_effort"] == "low"


def test_answers_outside_the_agreed_values_are_not_trusted() -> None:
    result = parse_comparison(
        {
            "pictures": [
                {"n": 1, "same": "probably", "year": "2016", "whole": "true"},
                {"n": 2, "same": "yes", "year": 12, "whole": True},
                # 같은 번호로 두 번 답하면 어느 쪽인지 알 수 없다.
                {"n": 3, "same": "yes", "whole": True},
                {"n": 3, "same": "no", "whole": True},
                # 보내지 않은 번호와 형식이 다른 줄.
                {"n": 9, "same": "yes", "whole": True},
                {"n": True, "same": "yes", "whole": True},
                "yes",
            ],
            "best": 9,
        },
        [1, 2, 3],
    )
    assert result.readings == {1: Reading("unsure", None, False), 2: Reading("yes", None, True)}
    assert result.best is None
    for broken in ({}, {"pictures": None}, {"pictures": {"n": 1}, "best": "1"}):
        assert parse_comparison(broken, [1]).readings == {}


@pytest.mark.parametrize(
    ("name", "expected"),
    [("가상 양조장 12년", "Imaginary 12yo"), ("Imaginary 12", "이매지너리 12년")],
)
async def test_other_spelling_is_written_in_the_other_script(
    answers: dict[str, Any], name: str, expected: str
) -> None:
    answers["data"] = {"label_name": " Imaginary  12yo ", "korean_name": "이매지너리 12년"}
    assert await other_spelling(JUDGE, Drink(name)) == expected


@pytest.mark.parametrize("value", [None, "", "  ", 12, "가상 양조장 12년"])
async def test_unknown_or_repeated_spelling_is_ignored(answers: dict[str, Any], value: Any) -> None:
    answers["data"] = {"label_name": value}
    assert await other_spelling(JUDGE, Drink("가상 양조장 12년")) is None
