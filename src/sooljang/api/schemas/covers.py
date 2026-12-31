"""대표 이미지 찾기 응답 스키마."""

from __future__ import annotations

from base64 import b64encode
from typing import Literal, Self

from pydantic import BaseModel

from sooljang.api.schemas.attachments import AttachmentOut
from sooljang.application.cover_search import Candidate, CoverSearch, Hint


class CoverCandidateOut(BaseModel):
    image_url: str
    page_url: str
    title: str
    original_sha256: str
    width: int
    height: int
    #: same 같은 술로 보임 · unsure 확실하지 않음 · other 다른 술로 보임 · unchecked 비교하지 않음
    hint: Hint
    #: AI 가 라벨에서 읽은 연도.
    label_year: int | None
    #: 고를 때 보는 작은 그림. 화면은 외부 주소를 직접 열지 않으므로 data URL 로 싣는다.
    preview: str

    @classmethod
    def of(cls, candidate: Candidate) -> Self:
        return cls(
            image_url=candidate.image.image_url,
            page_url=candidate.image.page_url,
            title=candidate.image.title,
            original_sha256=candidate.web.sha256,
            width=candidate.views.width,
            height=candidate.views.height,
            hint=candidate.hint,
            label_year=candidate.reading.year if candidate.reading else None,
            preview=f"data:image/webp;base64,{b64encode(candidate.views.preview).decode()}",
        )


class CoverSearchOut(BaseModel):
    """`applied` 는 대표로 넣었고, `choose` 는 골라야 하며, `none` 은 맞는 이미지가 없다."""

    status: Literal["applied", "choose", "none"]
    cover: AttachmentOut | None
    candidates: list[CoverCandidateOut]
    #: 비교에 쓴 AI. 비교하지 못했으면 없다.
    judged_by: str | None
    notice: str | None

    @classmethod
    def of(cls, result: CoverSearch) -> Self:
        return cls(
            status=result.status,
            cover=AttachmentOut.of(result.cover) if result.cover else None,
            candidates=[CoverCandidateOut.of(candidate) for candidate in result.candidates],
            judged_by=result.judged_by,
            notice=result.notice,
        )
