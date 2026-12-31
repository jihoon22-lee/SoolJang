"""대표 이미지 찾기: 밖으로 나가는 정보, 자동 적용의 조건, 실패와 동시 수정을 확인한다."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import update
from sqlalchemy.pool import QueuePool

from sooljang.api.deps import web_transport
from sooljang.api.routes.ai import reset_ai_rate_limiter
from sooljang.application import cover_search
from sooljang.infrastructure.ai import cover_judge
from sooljang.infrastructure.ai.providers import AiProviderError, AiResponse
from sooljang.infrastructure.database.models import Product, User
from sooljang.infrastructure.database.session import get_engine, get_session_factory
from sooljang.infrastructure.external import web_images
from tests.api.test_covers import _call, _gallery, _product

pytestmark = pytest.mark.requires_db

EXA_KEY = "synthetic-exa/fixture"
NAME = "가상 양조장 12년"
PICTURE = "https://cdn.example/a.png"


def _photo(color: str = "maroon", size: tuple[int, int] = (300, 600)) -> bytes:
    """흰 배경 한가운데 병 모양이 있는 합성 상품 사진."""
    width, height = size
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).rectangle(
        (width // 3, height // 10, width * 2 // 3, height * 9 // 10), fill=color
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _scene() -> bytes:
    """배경이 고르지 않아 병만 딸 수 없는 합성 사진."""
    buffer = io.BytesIO()
    Image.effect_noise((300, 600), 90).convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


async def _nothing() -> None:
    return None


class Internet:
    """검색 결과·이미지·AI 의 답을 정해 두고 밖으로 나간 요청을 모은다."""

    def __init__(self) -> None:
        self.pictures = {PICTURE: _photo()}
        self.title = f"{NAME} 700ml"
        #: 검색 순서대로 돌려줄 답. 비면 위 이미지가 실린 페이지 하나를 찾는다.
        self.search_answers: list[httpx.Response | Exception] = []
        self.spelling: dict[str, Any] | Exception = {"label_name": "Imaginary 12 Years"}
        self.verdict: dict[str, Any] | Exception = {"same": "yes", "year": None, "whole": True}
        #: 페이지 제목에 따라 달라지는 답.
        self.verdict_by_title: dict[str, dict[str, Any]] = {}
        #: AI 가 비교하는 동안 벌어지는 일.
        self.while_comparing: Callable[[], Awaitable[None]] = _nothing
        self.queries: list[str] = []
        self.requests: list[httpx.Request] = []
        self.asked: list[dict[str, Any]] = []
        self.transport = httpx.MockTransport(self._respond)

    def _respond(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host != "api.exa.ai":
            picture = self.pictures.get(str(request.url))
            return httpx.Response(200, content=picture) if picture else httpx.Response(404)
        self.queries.append(json.loads(request.content)["query"])
        if self.search_answers:
            answer = self.search_answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        row = {
            "url": "https://shop.example/item",
            "title": self.title,
            "extras": {"imageLinks": [*self.pictures]},
        }
        return httpx.Response(200, json={"results": [row]})

    async def answer(self, **sent: Any) -> AiResponse:
        self.asked.append(sent)
        if not sent.get("images"):
            data = self.spelling
        elif isinstance(self.verdict, Exception):
            data = self.verdict
        else:
            await self.while_comparing()
            pictures = json.loads(sent["user_prompt"].split("\n", 1)[1])["pictures"]
            read = [
                {"n": row["n"], **self.verdict, **self.verdict_by_title.get(row["page_title"], {})}
                for row in pictures
            ]
            data = {"pictures": read, "best": 1}
        if isinstance(data, Exception):
            raise data
        return AiResponse(text="", data=data, provider=sent["provider"], model=sent["model"])

    @property
    def outside(self) -> set[str]:
        return {request.url.host for request in self.requests}


@pytest.fixture
def internet(api_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[Internet]:
    web = Internet()
    monkeypatch.setattr(web_images, "MIN_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(cover_judge, "generate_json", web.answer)
    web_images.reset_image_fetch_state()
    reset_ai_rate_limiter()
    app: Any = api_client.app
    app.dependency_overrides[web_transport] = lambda: web.transport
    yield web
    app.dependency_overrides.clear()


def _set_key(client: TestClient, prefix: str, provider: str, **setting: Any) -> None:
    response = client.put(f"{prefix}/ai/settings/{provider}", json=setting)
    assert response.status_code == 200, response.text


@pytest.fixture
def keys(api_client: TestClient, prefix: str) -> None:
    _set_key(api_client, prefix, "exa", api_key=EXA_KEY)
    _set_key(api_client, prefix, "openai", api_key="synthetic-openai-token")  # scan-secrets-allow


def _create(client: TestClient, prefix: str, **fields: Any) -> str:
    response = client.post(f"{prefix}/products", json={"name": NAME, **fields})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _search(client: TestClient, prefix: str, product_id: str) -> dict[str, Any]:
    response = client.post(f"{prefix}/products/{product_id}/cover-search")
    assert response.status_code == 200, response.text
    return response.json()


def _choose(client: TestClient, prefix: str, product_id: str, **choice: Any) -> Any:
    return client.put(
        f"{prefix}/products/{product_id}/cover", json={"image_url": PICTURE, **choice}
    )


@pytest.mark.usefixtures("keys")
def test_certain_picture_becomes_the_cover_with_its_source(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    product = _create(api_client, prefix)
    found = _search(api_client, prefix, product)
    assert (found["status"], found["judged_by"], found["notice"]) == ("applied", "OpenAI", None)
    assert found["candidates"] == []
    cover = _gallery(api_client, prefix, product)["cover"]
    assert cover["id"] == found["cover"]["id"]
    assert _product(api_client, prefix, product)["cover_attachment_id"] == cover["id"]
    source = cover["source"]
    assert (source["match"], source["title"]) == ("exact", f"{NAME} 700ml")
    assert (source["image_url"], source["page_url"]) == (PICTURE, "https://shop.example/item")
    # 등록한 이름과 AI 가 알려 준 라벨 표기로 한 번씩 찾는다. AI 에는 표기와 비교를 한 번씩 묻는다.
    assert len(internet.queries) == len(internet.asked) == 2
    assert internet.queries[0].startswith(NAME) and "Imaginary 12 Years" in internet.queries[1]


@pytest.mark.usefixtures("keys")
def test_picture_whose_background_comes_off_is_used_first(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    """같은 술이 여러 장이면 AI 가 고른 연출 사진보다 병만 딸 수 있는 사진을 쓴다."""
    plain = "https://cdn.example/plain.png"
    internet.pictures = {PICTURE: _scene(), plain: _photo()}
    assert (
        _search(api_client, prefix, _create(api_client, prefix))["cover"]["source"]["image_url"]
        == plain
    )
    internet.pictures = {PICTURE: _scene()}
    other = _create(api_client, prefix, name=f"{NAME} 원액")
    internet.title = f"{NAME} 원액"
    found = _search(api_client, prefix, other)
    assert (found["status"], found["cover"]["source"]["image_url"]) == ("applied", PICTURE)


@pytest.mark.usefixtures("keys")
@pytest.mark.parametrize(
    ("registered_page", "status"),
    [
        pytest.param({"same": "yes", "whole": False}, "applied", id="같은 술을 상자와 함께 실음"),
        pytest.param({"same": "unsure", "whole": False}, "choose", id="같은 술인지 알 수 없음"),
    ],
)
def test_other_spelling_counts_once_a_page_with_the_registered_name_backs_it(
    api_client: TestClient,
    prefix: str,
    internet: Internet,
    registered_page: dict[str, Any],
    status: str,
) -> None:
    """AI 가 알려 준 표기는 틀릴 수 있다. 등록한 이름을 쓴 페이지에서도 확인될 때만 믿는다."""
    boxed, clean = "https://cdn.example/boxed.png", "https://cdn.example/clean.png"
    internet.pictures = {boxed: _photo("navy"), clean: _photo()}
    pages = {f"{NAME} 선물 상자": boxed, "Imaginary 12 Years Old 70cl": clean}
    internet.search_answers = [
        httpx.Response(
            200,
            json={"results": [{"url": f"https://shop{n}.example", "title": title, "image": image}]},
        )
        for n, (title, image) in enumerate(pages.items())
    ]
    internet.verdict_by_title = {f"{NAME} 선물 상자": registered_page}
    found = _search(api_client, prefix, _create(api_client, prefix))
    assert found["status"] == status
    if status == "applied":
        assert found["cover"]["source"]["image_url"] == clean


@pytest.mark.usefixtures("keys")
def test_only_name_type_and_vintage_leave_the_house(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    category = api_client.post(f"{prefix}/categories", json={"name": "합성주종"}).json()
    product = _create(
        api_client,
        prefix,
        search_aliases=["Imaginary Twelve"],
        category_id=category["id"],
        vintage=2016,
        abv="57.3",
        country="비밀국가",
        region="비밀지역",
        note="비밀메모",
        personal_rating=9,
        tag_names=["비밀태그"],
    )
    _search(api_client, prefix, product)
    # 다른 문자로 쓴 이름이 등록돼 있으면 AI 에게 표기를 묻지 않는다.
    assert len(internet.queries) == 2 and len(internet.asked) == 1
    sent = "\n".join(
        [f"{request.url} {request.content.decode()}" for request in internet.requests]
        + [asked["user_prompt"] for asked in internet.asked]
    )
    for allowed in (NAME, "Imaginary Twelve", "합성주종", "2016"):
        assert allowed in sent
    for private in ("57.3", "비밀", product, "owner@", "테스트 소유자", EXA_KEY):
        assert private not in sent
    assert {r.url.host for r in internet.requests if "x-api-key" in r.headers} == {"api.exa.ai"}


@pytest.mark.usefixtures("keys")
@pytest.mark.parametrize(
    ("verdict", "title", "status", "hint"),
    [
        ({"same": "unsure", "year": None, "whole": True}, NAME, "choose", "unsure"),
        ({"same": "yes", "year": None, "whole": False}, NAME, "choose", "same"),
        # AI 가 같은 술이라 해도 출처가 다른 연수를 말하면 묻는다.
        ({"same": "yes", "year": None, "whole": True}, "가상 양조장 18년", "choose", "same"),
        # AI 가 지어낸 이름만 출처와 맞으면 묻는다.
        ({"same": "yes", "year": None, "whole": True}, "Imaginary 12 Years", "choose", "same"),
        ({"same": "no", "year": 2011, "whole": True}, NAME, "none", "other"),
    ],
)
def test_doubtful_pictures_are_left_for_the_user(
    api_client: TestClient,
    prefix: str,
    internet: Internet,
    verdict: dict[str, Any],
    title: str,
    status: str,
    hint: str,
) -> None:
    internet.verdict, internet.title = verdict, title
    product = _create(api_client, prefix)
    found = _search(api_client, prefix, product)
    assert (found["status"], found["cover"]) == (status, None)
    [candidate] = found["candidates"]
    assert (candidate["hint"], candidate["label_year"]) == (hint, verdict["year"])
    assert (candidate["width"], candidate["height"]) == (300, 600)
    assert candidate["preview"].startswith("data:image/webp;base64,")
    assert _gallery(api_client, prefix, product)["cover"] is None

    chosen = _choose(
        api_client,
        prefix,
        product,
        **{key: candidate[key] for key in ("page_url", "title", "original_sha256")},
    )
    assert chosen.status_code == 200, chosen.text
    source = _gallery(api_client, prefix, product)["cover"]["source"]
    assert (source["match"], source["title"]) == ("chosen", title)


@pytest.mark.usefixtures("keys")
def test_small_duplicate_and_unreadable_pictures_are_not_offered(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    internet.verdict = {"same": "unsure", "whole": True}
    internet.pictures |= {
        "https://cdn.example/copy.png": _photo(),
        "https://cdn.example/small.png": _photo("navy", (100, 200)),
    }
    broken = b"\x89PNG\r\n\x1a\n" + b"broken"
    internet.search_answers = [
        httpx.Response(
            200,
            json={
                "results": [
                    {"url": f"https://shop.example/{n}", "title": NAME, "image": image}
                    for n, image in enumerate(
                        [*internet.pictures, "https://cdn.example/broken.png", "https://[bad/"]
                    )
                ]
            },
        )
    ]
    internet.pictures["https://cdn.example/broken.png"] = broken
    product = _create(api_client, prefix)
    found = _search(api_client, prefix, product)
    assert len(found["candidates"]) == 1
    assert found["candidates"][0]["original_sha256"] == hashlib.sha256(_photo()).hexdigest()


@pytest.mark.usefixtures("keys")
def test_existing_cover_is_kept_and_not_offered_again(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    product = _create(api_client, prefix)
    first = _choose(api_client, prefix, product).json()
    # 출처 페이지를 모르면 이미지 주소를 출처로 남긴다.
    assert first["source"]["page_url"] == PICTURE
    internet.pictures["https://cdn.example/b.png"] = _photo("navy")
    found = _search(api_client, prefix, product)
    assert found["status"] == "choose"
    assert [c["image_url"] for c in found["candidates"]] == ["https://cdn.example/b.png"]
    assert _gallery(api_client, prefix, product)["cover"]["id"] == first["id"]


@pytest.mark.usefixtures("keys")
@pytest.mark.parametrize("change", ["name", "vintage", "cover", "deleted"])
def test_change_made_while_searching_is_not_overwritten(
    api_client: TestClient, prefix: str, internet: Internet, change: str
) -> None:
    product = _create(api_client, prefix)

    async def edit() -> None:
        values: dict[str, Any] = {
            "name": {"name": "가상 양조장 18년"},
            "vintage": {"vintage": 2016},
            "deleted": {"deleted_at": web_images.utc_now()},
        }.get(change, {})
        async with get_session_factory().begin() as session:
            owner = await session.get_one(Product, uuid.UUID(product))
            if values:
                await session.execute(
                    update(Product).where(Product.id == owner.id).values(**values)
                )
        if change == "cover":
            async with get_session_factory()() as session:
                await cover_search.choose_cover(
                    session,
                    cover_search.Settings(),
                    user_id=owner.user_id,
                    product_id=owner.id,
                    choice=cover_search.CoverChoice(image_url=PICTURE),
                    transport=internet.transport,
                )

    internet.while_comparing = edit
    response = api_client.post(f"{prefix}/products/{product}/cover-search")
    if change == "deleted":
        assert response.status_code == 404
        return
    assert (response.json()["status"], response.json()["cover"]) == ("choose", None)
    cover = _gallery(api_client, prefix, product)["cover"]
    assert (cover and cover["source"]["match"]) == ("chosen" if change == "cover" else None)


def test_without_ai_pictures_are_offered_unchecked(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    _set_key(api_client, prefix, "exa", api_key=EXA_KEY)
    found = _search(api_client, prefix, _create(api_client, prefix))
    assert (found["status"], found["judged_by"]) == ("choose", None)
    assert [c["hint"] for c in found["candidates"]] == ["unchecked"]
    assert "비교하지 못했습니다" in found["notice"]
    assert len(internet.queries) == 1 and internet.asked == []


@pytest.mark.usefixtures("keys")
@pytest.mark.parametrize("answer", [AiProviderError("합성 실패"), {"same": 1, "n": "1"}])
def test_ai_failure_still_offers_the_pictures(
    api_client: TestClient, prefix: str, internet: Internet, answer: Any
) -> None:
    internet.spelling = AiProviderError("합성 실패")
    internet.verdict = answer
    found = _search(api_client, prefix, _create(api_client, prefix))
    assert (found["status"], found["judged_by"]) == ("choose", None)
    assert [c["hint"] for c in found["candidates"]] == ["unchecked"]
    assert "AI가 답하지 않아" in found["notice"]


@pytest.mark.usefixtures("keys")
def test_one_failed_search_is_told_but_does_not_stop_the_other(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    internet.search_answers = [httpx.ReadTimeout("late")]
    found = _search(api_client, prefix, _create(api_client, prefix))
    assert found["status"] == "applied"
    assert "검색 하나가 응답하지 않아" in found["notice"]


@pytest.mark.usefixtures("keys")
@pytest.mark.parametrize("status", [401, 402, 429, 500])
def test_failed_search_is_not_reported_as_nothing_found(
    api_client: TestClient, prefix: str, internet: Internet, status: int
) -> None:
    internet.search_answers = [httpx.Response(status, text=EXA_KEY) for _ in range(2)]
    product = _create(api_client, prefix)
    response = api_client.post(f"{prefix}/products/{product}/cover-search")
    # 외부의 401 을 그대로 돌려주면 화면이 로그아웃으로 읽는다.
    assert response.status_code == 502
    assert response.json()["type"].endswith("cover-search-failed")
    assert EXA_KEY not in response.text


@pytest.mark.usefixtures("keys")
def test_nothing_found_and_nothing_downloaded_are_told_apart(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    product = _create(api_client, prefix)
    internet.search_answers = [httpx.Response(200, json={"results": []}) for _ in range(2)]
    found = _search(api_client, prefix, product)
    assert (found["status"], found["candidates"], found["notice"]) == ("none", [], None)

    internet.search_answers = [
        httpx.Response(
            200,
            json={"results": [{"url": "https://shop.example/", "image": "https://gone.example/a"}]},
        )
        for _ in range(2)
    ]
    found = _search(api_client, prefix, product)
    assert (found["status"], found["candidates"]) == ("none", [])
    assert "내려받지 못했습니다" in found["notice"]


@pytest.mark.parametrize(
    ("setting", "detail"),
    [(None, "등록해 주세요"), ({"api_key": EXA_KEY, "is_enabled": False}, "켜 주세요")],
)
def test_missing_search_key_points_to_settings_without_any_request(
    api_client: TestClient,
    prefix: str,
    internet: Internet,
    setting: dict[str, Any] | None,
    detail: str,
) -> None:
    if setting:
        _set_key(api_client, prefix, "exa", **setting)
    product = _create(api_client, prefix)
    response = api_client.post(f"{prefix}/products/{product}/cover-search")
    assert response.status_code == 409
    assert response.json()["type"].endswith("image-search-not-ready")
    assert detail in response.json()["detail"]
    assert internet.requests == []


@pytest.mark.usefixtures("keys")
def test_someone_elses_or_missing_product_sends_nothing(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    async def foreign() -> str:
        async with get_session_factory().begin() as session:
            user = User(email="other@example.com", display_name="다른 사용자", password_hash="x")
            session.add(user)
            await session.flush()
            name = "다른 계정의 술"
            product = Product(user_id=user.id, name=name, normalized_name=name)
            session.add(product)
            await session.flush()
            return str(product.id)

    for product in (_call(api_client, foreign), str(uuid.uuid4())):
        search = api_client.post(f"{prefix}/products/{product}/cover-search")
        assert (search.status_code, _choose(api_client, prefix, product).status_code) == (404, 404)
    assert internet.requests == [] and internet.asked == []


@pytest.mark.usefixtures("keys")
def test_no_database_connection_is_held_while_waiting_for_the_internet(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    held: list[int] = []

    async def count() -> None:
        pool = get_engine().pool
        assert isinstance(pool, QueuePool)
        held.append(pool.checkedout())

    internet.while_comparing = count
    _search(api_client, prefix, _create(api_client, prefix))
    assert held == [0]


@pytest.mark.usefixtures("keys")
def test_searches_run_one_at_a_time_and_the_queue_is_short(
    api_client: TestClient, prefix: str, internet: Internet, monkeypatch: pytest.MonkeyPatch
) -> None:
    running: list[int] = []
    release = asyncio.Event()

    async def wait() -> None:
        running.append(1)
        await release.wait()

    internet.while_comparing = wait
    first, second = _create(api_client, prefix), _create(api_client, prefix, name="다른 술 7년")
    monkeypatch.setattr(cover_search, "QUEUE_SECONDS", 0.2)
    with ThreadPoolExecutor(max_workers=1) as pool:
        slow = pool.submit(_search, api_client, prefix, first)
        while not running:
            time.sleep(0.01)
        busy = api_client.post(f"{prefix}/products/{second}/cover-search")

        async def go_on() -> None:
            release.set()

        _call(api_client, go_on)
        assert slow.result(timeout=20)["status"] == "applied"
    assert busy.status_code == 429 and busy.json()["type"].endswith("cover-search-busy")
    internet.title = "다른 술 7년"
    assert _search(api_client, prefix, second)["status"] == "applied"


@pytest.mark.parametrize(
    ("answer", "status", "detail"),
    [
        (b"<html>", 422, "이미지가 아닌 주소입니다"),
        (b"\x89PNG\r\n\x1a\n" + b"broken", 422, ""),
        (None, 422, "내려받지 못했습니다"),
    ],
)
def test_pasted_address_must_lead_to_a_picture(
    api_client: TestClient,
    prefix: str,
    internet: Internet,
    answer: bytes | None,
    status: int,
    detail: str,
) -> None:
    internet.pictures = {PICTURE: answer} if answer else {}
    product = _create(api_client, prefix)
    response = _choose(api_client, prefix, product)
    assert response.status_code == status and detail in response.json()["detail"]
    assert _gallery(api_client, prefix, product)["cover"] is None


@pytest.mark.parametrize(
    "address", ["http://127.0.0.1/a.png", "http://localhost/a.png", "https://10.0.0.8/a.png"]
)
def test_pasted_private_address_is_never_opened(
    api_client: TestClient, prefix: str, internet: Internet, address: str
) -> None:
    product = _create(api_client, prefix)
    response = _choose(api_client, prefix, product, image_url=address)
    assert response.status_code == 422 and "열 수 없는 주소" in response.json()["detail"]
    for wrong in ("ftp://cdn.example/a.png", "https://me:pw@cdn.example/a.png", "a.png"):
        assert _choose(api_client, prefix, product, image_url=wrong).status_code == 422
    assert internet.requests == []


def test_picture_that_changed_since_the_preview_is_not_saved(
    api_client: TestClient, prefix: str, internet: Internet
) -> None:
    product = _create(api_client, prefix)
    response = _choose(api_client, prefix, product, original_sha256="0" * 64)
    assert response.status_code == 409 and "다시 찾아" in response.json()["detail"]
    assert _gallery(api_client, prefix, product)["cover"] is None
    seen = hashlib.sha256(internet.pictures[PICTURE]).hexdigest()
    assert _choose(api_client, prefix, product, original_sha256=seen).status_code == 200


def test_finding_a_cover_needs_a_login(anon_client: TestClient, prefix: str) -> None:
    product = uuid.uuid4()
    assert anon_client.post(f"{prefix}/products/{product}/cover-search").status_code == 401
    assert _choose(anon_client, prefix, str(product)).status_code == 401
