"""등록한 술의 대표 이미지를 인터넷에서 찾는다.

밖으로 나가는 제품 정보는 이름·주종·빈티지뿐이다. AI 가 같은 술로 보고 출처의 이름과 숫자까지
맞는 이미지만 바로 쓰고, 나머지는 사용자가 고를 후보로 돌려준다. 바깥 응답을 기다리는 동안에는
DB 연결과 쓰기 잠금을 쥐지 않는다.
"""

from __future__ import annotations

import asyncio
import uuid
import weakref
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, replace
from typing import Literal

import httpx
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from sooljang.api.errors import ConflictError, DomainError, ValidationFailedError
from sooljang.application.ai_service import (
    PROVIDER_LABELS,
    resolve_ai_credentials,
    resolve_image_search_key,
)
from sooljang.application.covers import (
    CoverChoice,
    CoverMatch,
    CoverSource,
    apply_cover,
    live_cover,
)
from sooljang.application.products import category_path_map, load_product
from sooljang.application.write_locks import lock_user_writes
from sooljang.config import Settings
from sooljang.domain.cover_match import (
    Drink,
    FoundImage,
    Reading,
    is_certain,
    is_shown,
    rank,
    search_query,
)
from sooljang.infrastructure.ai.cover_judge import (
    Comparison,
    Judge,
    Numbered,
    compare,
    other_spelling,
)
from sooljang.infrastructure.ai.providers import AiProviderError
from sooljang.infrastructure.database.models import Attachment
from sooljang.infrastructure.external.image_search import ImageSearchError, search_images
from sooljang.infrastructure.external.web_images import ImageFetchError, WebImage, fetch_image
from sooljang.infrastructure.media import (
    CandidateViews,
    InvalidImageError,
    ProcessedImage,
    process_candidate_image,
    process_cover_image,
)

#: 이름으로 쓸 별칭 수. 나머지는 밖으로 보내지 않는다.
MAX_OTHER_NAMES = 5
#: 내려받아 비교하는 이미지 수와 화면에 보이는 후보 수.
COMPARED = 12
SHOWN = 8
#: 긴 변이 이보다 짧으면 아이콘이나 목록용 조각 그림이다.
MIN_SIDE = 250
#: 묻지 않고 대표로 쓰기에 모자라지 않은 긴 변.
MIN_COVER_SIDE = 400
#: 배경을 딸 수 있는 사진을 찾으려고 다듬어 보는 확실한 후보 수.
CUT_TRIES = 3
MAX_HELD_BYTES = 32 * 1024 * 1024
DOWNLOADS_AT_ONCE = 6
DOWNLOAD_SECONDS = 20.0
#: 앞선 찾기를 기다리는 시간. 찾기 하나의 상한(검색 25초, 내려받기 20초, 비교 35초)과 더해도
#: 앞단 프록시가 끊는 120초보다 짧다.
QUEUE_SECONDS = 20.0

type Hint = Literal["same", "unsure", "other", "unchecked"]
_HINTS: dict[str, Hint] = {"yes": "same", "unsure": "unsure", "no": "other"}
_ORDER: tuple[Hint, ...] = ("same", "unsure", "unchecked", "other")

_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


class CoverSearchBusyError(DomainError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_type = "cover-search-busy"
    title = "다른 이미지를 찾는 중입니다"


class CoverSearchFailedError(DomainError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_type = "cover-search-failed"
    title = "이미지를 검색하지 못했습니다"


@dataclass(frozen=True, slots=True)
class Candidate:
    """내려받은 후보 한 장. `number` 는 비교용 그림에 새긴 번호다."""

    number: int
    image: FoundImage
    web: WebImage
    views: CandidateViews
    reading: Reading | None = None

    @property
    def hint(self) -> Hint:
        return "unchecked" if self.reading is None else _HINTS[self.reading.same]


@dataclass(frozen=True, slots=True)
class CoverSearch:
    status: Literal["applied", "choose", "none"]
    cover: Attachment | None
    candidates: list[Candidate]
    #: 비교에 쓴 AI. 비교하지 못했으면 없다.
    judged_by: str | None
    notice: str | None


@asynccontextmanager
async def _turn() -> AsyncGenerator[None]:
    """한 번에 하나씩 찾는다. 이미지를 여러 장 들고 있으므로 겹치면 메모리가 모자랄 수 있다."""
    slot = _SLOTS.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(1))
    try:
        async with asyncio.timeout(QUEUE_SECONDS):
            await slot.acquire()
    except TimeoutError:
        raise CoverSearchBusyError(
            "다른 술의 이미지를 찾고 있습니다. 끝난 뒤 다시 눌러 주세요"
        ) from None
    try:
        yield
    finally:
        slot.release()


async def _load_drink(session: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> Drink:
    product = await load_product(session, user_id=user_id, product_id=product_id)
    paths = await category_path_map(session, user_id)
    names = [name for name in (product.name_en, *product.search_aliases) if name]
    return Drink(
        name=product.name,
        other_names=tuple(dict.fromkeys(names))[:MAX_OTHER_NAMES],
        kind=" > ".join(paths.get(product.category_id, [])) if product.category_id else "",
        vintage=product.vintage,
    )


async def _load_judge(
    session: AsyncSession, settings: Settings, user_id: uuid.UUID
) -> Judge | None:
    try:
        ai = await resolve_ai_credentials(session, settings, user_id)
    except ValidationFailedError:
        return None
    return Judge(ai.provider, ai.api_key, ai.model)


async def _search(
    drink: Drink, judge: Judge | None, key: str, transport: httpx.AsyncBaseTransport | None
) -> tuple[list[FoundImage], str | None, bool]:
    """한글 이름과 라벨 표기로 각각 찾는다. 찾은 이미지, 쓴 다른 표기, 빠진 검색이 있는지."""
    spelling = drink.other_script

    async def under(name: str) -> list[FoundImage]:
        return await search_images(key, search_query(drink, name), transport=transport)

    async def under_other_script() -> list[FoundImage]:
        nonlocal spelling
        if spelling is None and judge is not None:
            try:
                spelling = await other_spelling(judge, drink)
            except AiProviderError:
                return []
        return await under(spelling) if spelling else []

    results = await asyncio.gather(under(drink.name), under_other_script(), return_exceptions=True)
    found: list[FoundImage] = []
    failure: ImageSearchError | None = None
    for result in results:
        if isinstance(result, ImageSearchError):
            failure = failure or result
        elif isinstance(result, BaseException):
            raise result
        else:
            found += result
    if failure is not None and not found:
        raise CoverSearchFailedError(str(failure))
    return found, spelling, failure is not None


async def _download(
    images: Sequence[FoundImage], transport: httpx.AsyncBaseTransport | None
) -> dict[int, WebImage]:
    """제한 시간 안에 받은 이미지. 번호는 순위이고, 받지 못한 것은 빠진다."""
    gate = asyncio.Semaphore(DOWNLOADS_AT_ONCE)
    received: dict[int, WebImage] = {}

    async def one(number: int, image: FoundImage) -> None:
        async with gate:
            try:
                web = await fetch_image(image.image_url, transport=transport)
            except ImageFetchError:
                return
        if sum(len(held.data) for held in received.values()) + len(web.data) <= MAX_HELD_BYTES:
            received[number] = web

    try:
        async with asyncio.timeout(DOWNLOAD_SECONDS), asyncio.TaskGroup() as group:
            for number, image in enumerate(images, 1):
                group.create_task(one(number, image))
    except TimeoutError:
        pass  # 늦는 사이트는 기다리지 않고 받은 것으로 비교한다.
    return dict(sorted(received.items()))


async def _candidates(
    images: Sequence[FoundImage], received: dict[int, WebImage], in_use: str | None
) -> list[Candidate]:
    """쓸 만한 크기의 서로 다른 이미지. 해독은 메모리를 많이 쓰므로 한 장씩 한다."""
    seen = {in_use}
    candidates: list[Candidate] = []
    for number, web in received.items():
        if web.sha256 in seen:
            continue
        seen.add(web.sha256)
        try:
            views = await run_in_threadpool(process_candidate_image, web.data, number=number)
        except InvalidImageError:
            continue
        if max(views.width, views.height) >= MIN_SIDE:
            candidates.append(Candidate(number, images[number - 1], web, views))
    return candidates


def _certain(
    drink: Drink, named: Drink, candidates: Sequence[Candidate], best: int | None
) -> list[Candidate]:
    """묻지 않고 써도 되는 후보. AI 가 가장 낫다고 한 것이 맨 앞이다.

    AI 가 알려 준 표기까지 담은 `named` 는 등록한 이름을 쓴 페이지에서도 같은 술이 확인될 때만
    믿는다. 표기를 잘못 짚으면 엉뚱한 술의 페이지와 라벨이 서로 맞아떨어지기 때문이다.
    """
    read = [(c, c.reading) for c in candidates if c.reading is not None]

    def confirmed(by: Drink) -> list[Candidate]:
        return [
            c
            for c, reading in read
            if max(c.views.width, c.views.height) >= MIN_COVER_SIDE
            and is_certain(by, reading, c.image)
        ]

    sure = confirmed(drink)
    if not sure and any(is_shown(drink, reading, c.image) for c, reading in read):
        sure = confirmed(named)
    return sorted(sure, key=lambda candidate: candidate.number != best)


async def _make_cover(sure: Sequence[Candidate]) -> tuple[Candidate, ProcessedImage] | None:
    """대표 이미지를 만든다. 술만 딸 수 있는 사진이 있으면 연출 사진보다 먼저 쓴다."""
    made: tuple[Candidate, ProcessedImage] | None = None
    for candidate in sure[:CUT_TRIES]:
        try:
            image = await run_in_threadpool(process_cover_image, candidate.web.data)
        except InvalidImageError:
            continue
        if image.cut_out:
            return candidate, image
        made = made or (candidate, image)
    return made


def _source(image: FoundImage, web: WebImage, match: CoverMatch) -> CoverSource:
    return CoverSource(
        image_url=image.image_url,
        page_url=image.page_url,
        title=image.title or None,
        match=match,
        fetched_at=web.fetched_at,
        original_sha256=web.sha256,
    )


async def _still_waiting(
    session: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID, drink: Drink
) -> bool:
    """찾는 동안 술 이름이 바뀌거나 대표가 생기지 않았는지. 쓰기 잠금을 쥔 채 확인한다."""
    await lock_user_writes(session, user_id)
    product = await load_product(session, user_id=user_id, product_id=product_id, for_update=True)
    return (product.name, product.vintage) == (drink.name, drink.vintage) and (
        await live_cover(session, user_id=user_id, product_id=product_id) is None
    )


async def find_cover(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CoverSearch:
    """대표 이미지를 찾는다. 이미 대표가 있으면 바꾸지 않고 다른 후보만 돌려준다."""
    drink = await _load_drink(session, user_id, product_id)
    cover = await live_cover(session, user_id=user_id, product_id=product_id)
    in_use = cover.source["original_sha256"] if cover is not None and cover.source else None
    key = await resolve_image_search_key(session, settings, user_id)
    judge = await _load_judge(session, settings, user_id)
    await session.commit()

    notices: list[str] = []
    comparison = Comparison({}, None)
    judged_by: str | None = None
    async with _turn():
        found, spelling, partial = await _search(drink, judge, key, transport)
        if partial:
            notices.append("검색 하나가 응답하지 않아 결과가 적을 수 있습니다.")
        named = replace(drink, other_names=(*drink.other_names, spelling)) if spelling else drink
        images = rank(named, found, limit=COMPARED)
        received = await _download(images, transport)
        if images and not received:
            notices.append("찾은 이미지를 한 장도 내려받지 못했습니다.")
        candidates = await _candidates(images, received, in_use)
        if candidates and judge is None:
            notices.append("설정된 AI가 없어 같은 술인지 비교하지 못했습니다.")
        elif candidates and judge is not None:
            tiles = [Numbered(c.number, c.image.title, c.views.tile) for c in candidates]
            with suppress(AiProviderError):  # 실패하면 바로 아래에서 비교하지 못했다고 알린다.
                comparison = await compare(judge, drink, tiles, spelling)
            if comparison.readings:
                judged_by = PROVIDER_LABELS[judge.provider]
            else:
                notices.append("AI가 답하지 않아 같은 술인지 비교하지 못했습니다.")
    candidates = [replace(c, reading=comparison.readings.get(c.number)) for c in candidates]

    applied: Attachment | None = None
    sure = _certain(drink, named, candidates, comparison.best) if cover is None else []
    made = await _make_cover(sure)
    if made is not None and await _still_waiting(session, user_id, product_id, drink):
        pick, processed = made
        applied = await apply_cover(
            session,
            user_id=user_id,
            product_id=product_id,
            image=processed,
            source=_source(pick.image, pick.web, "exact"),
            upload_dir=settings.upload_dir,
        )
    candidates.sort(key=lambda c: (_ORDER.index(c.hint), c.number != comparison.best, c.number))
    worth_asking = any(c.hint != "other" for c in candidates)
    return CoverSearch(
        status="applied" if applied else "choose" if worth_asking else "none",
        cover=applied,
        candidates=[] if applied else candidates[:SHOWN],
        judged_by=judged_by,
        notice=" ".join(notices) or None,
    )


async def choose_cover(
    session: AsyncSession,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    choice: CoverChoice,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Attachment:
    """사용자가 고르거나 붙여 넣은 이미지를 다시 받아 대표로 쓴다."""
    await load_product(session, user_id=user_id, product_id=product_id)
    await session.commit()
    try:
        web = await fetch_image(choice.image_url, transport=transport)
        if choice.original_sha256 not in (None, web.sha256):
            raise ConflictError("그 사이 이미지가 바뀌었습니다. 다시 찾아 주세요")
        processed = await run_in_threadpool(process_cover_image, web.data)
    except (ImageFetchError, InvalidImageError) as error:
        raise ValidationFailedError(str(error)) from None
    image = FoundImage(choice.image_url, choice.page_url or choice.image_url, choice.title or "")
    return await apply_cover(
        session,
        user_id=user_id,
        product_id=product_id,
        image=processed,
        source=_source(image, web, "chosen"),
        upload_dir=settings.upload_dir,
    )
