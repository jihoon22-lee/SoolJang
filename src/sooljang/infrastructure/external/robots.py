"""robots.txt 판정 (RFC 9309).

가장 긴 규칙이 이기고 길이가 같으면 허용한다. `*`와 끝 표시 `$`를 지원한다. 규칙은 남의
서버가 주는 값이므로 정규식으로 바꾸지 않고 앞에서부터 한 번만 훑는다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from urllib.parse import quote, unquote_to_bytes

_SAFE = "/?=&;:@!'()+,~-._*$"


@dataclass(slots=True)
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)
    delays: list[float] = field(default_factory=list)


def _normalized(value: str) -> str:
    """퍼센트 표기의 차이를 없앤다. 비교하는 양쪽에 똑같이 쓴다."""
    return quote(unquote_to_bytes(value), safe=_SAFE)


def _matches(pattern: str, target: str) -> bool:
    anchored = pattern.endswith("$")
    first, *rest = pattern.removesuffix("$").split("*")
    if not target.startswith(first):
        return False
    position = len(first)
    if not rest:
        return not anchored or position == len(target)
    for part in rest[:-1]:
        found = target.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    last = rest[-1]
    if anchored:
        return len(target) - len(last) >= position and target.endswith(last)
    return target.find(last, position) >= 0


@dataclass(frozen=True, slots=True)
class RobotsRules:
    """한 로봇에게 적용되는 규칙. 규칙이 없으면 모두 허용한다."""

    rules: tuple[tuple[bool, str], ...] = ()
    crawl_delay: float | None = None

    @classmethod
    def parse(cls, text: str, agent: str) -> RobotsRules:
        groups: list[_Group] = []
        naming = False
        for raw in text.replace("\ufeff", "").splitlines():
            key, separator, value = raw.split("#", 1)[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not separator:
                continue
            if key == "user-agent":
                if not naming:
                    groups.append(_Group())
                    naming = True
                groups[-1].agents.append(value.lower())
            elif key in {"allow", "disallow", "crawl-delay"}:
                naming = False
                if not groups:
                    continue
                if key == "crawl-delay":
                    try:
                        delay = float(value)
                    except ValueError:
                        continue
                    if math.isfinite(delay) and delay >= 0:
                        groups[-1].delays.append(delay)
                elif value:
                    groups[-1].rules.append((key == "allow", _normalized(value)))
        chosen = [g for g in groups if agent.lower() in g.agents]
        chosen = chosen or [g for g in groups if "*" in g.agents]
        return cls(
            tuple(rule for group in chosen for rule in group.rules),
            max((delay for group in chosen for delay in group.delays), default=None),
        )

    def allows(self, path: str) -> bool:
        """경로와 질의 문자열(`/a?b=1`)을 받아도 되는지."""
        target = _normalized(path or "/")
        longest, allowed = -1, True
        for allow, pattern in self.rules:
            if len(pattern) < longest or (len(pattern) == longest and not allow):
                continue
            if _matches(pattern, target):
                longest, allowed = len(pattern), allow
        return allowed
