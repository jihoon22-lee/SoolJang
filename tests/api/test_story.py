"""이야기에 넘기는 기록: 무엇을 읽고 무엇을 섞지 않는지."""

import datetime
import uuid
from typing import Any

from fastapi.testclient import TestClient

from sooljang.clock import local_today
from sooljang.infrastructure.database.models import Product, User
from sooljang.infrastructure.database.session import get_session_factory
from tests.api.test_purchases import _post
from tests.api.test_stats_v2 import _add_purchase, _seed_category


def _story(client: TestClient, prefix: str) -> dict[str, Any]:
    response = client.get(f"{prefix}/stats/story")
    assert response.status_code == 200, response.text
    return response.json()


def _drink(
    client: TestClient,
    prefix: str,
    name: str,
    *prices: str | None,
    **known: Any,
) -> dict[str, Any]:
    product = _post(
        client, f"{prefix}/products", {"name": name, "skus": [{"volume_ml": 500}], **known}
    )
    for price in prices:
        _add_purchase(client, prefix, sku_id=product["skus"][0]["id"], unit_paid_price=price)
    return product


def test_story_of_an_empty_shelf_says_nothing(api_client: TestClient, prefix: str) -> None:
    nothing = {"total": 0, "items": []}
    assert _story(api_client, prefix) == {
        "rated_count": 0,
        "liked_count": 0,
        "mean": None,
        "taste": [],
        "types": [],
        "words": [],
        "prices": [],
        "compared_count": 0,
        "worth": nothing,
        "unworth": nothing,
        "rebuy": nothing,
        "same_money": [],
        "now": [],
        "spending": [],
        "spending_note": None,
    }


def test_tastes_come_from_notes_tags_and_scores_of_the_same_drink(
    api_client: TestClient, prefix: str
) -> None:
    whisky = _seed_category(api_client, prefix, name="위스키")
    plain = {"category_id": whisky, "personal_rating": 5, "note": "친구에게 받았다"}
    for i in range(8):
        _drink(api_client, prefix, f"맛을 안 적은 술 {i}", **plain)
    # 저마다 다른 자리에 같은 맛을 적었다. 여러 번 적어도 한 술은 한 번만 센다.
    written: list[dict[str, Any]] = [
        {"note": "꿀을 바른 빵 같다"},
        {"nose": "꿀 내음"},
        {"palate": "입안에 꿀이 남는다", "note": "꿀이 끝까지 이어진다"},
        {"finish": "꿀처럼 달다"},
        {"flavor_tags": ["꿀"]},
    ]
    for i, fields in enumerate(written):
        noted = _drink(api_client, prefix, f"꿀 {i}", category_id=whisky)
        body = {"product_id": noted["id"], "tasted_on": "2026-03-02", "rating": 9, **fields}
        _post(api_client, f"{prefix}/tastings", body)
    own_note = {**plain, "note": "꿀을 넣은 듯 달콤하다", "personal_rating": 9}
    _drink(api_client, prefix, "총평에 적은 술", **own_note)
    # 지운 시음 기록은 읽지 않는다.
    quiet = _drink(api_client, prefix, "지운 기록", **plain)
    gone = _post(
        api_client,
        f"{prefix}/tastings",
        {"product_id": quiet["id"], "tasted_on": "2026-03-02", "note": "꿀 향이 난다"},
    )
    assert api_client.delete(f"{prefix}/tastings/{gone['id']}").status_code == 204

    story = _story(api_client, prefix)
    [honey] = story["words"]
    assert (honey["word"], honey["count"]) == ("꿀", 6)
    quotes = {pick["drink"]["name"]: pick["reason"] for pick in honey["picks"]}
    assert (quotes["꿀 1"], quotes["꿀 4"]) == ("꿀 내음", "")
    assert story["types"][0]["category_id"] == whisky
    assert story["types"][0]["scores"] == [0, 0, 0, 0, 0, 9, 0, 0, 0, 6, 0]


def test_sensory_scores_are_read_as_strength(api_client: TestClient, prefix: str) -> None:
    sake = _seed_category(api_client, prefix, name="사케")
    for i in range(12):
        noted = _drink(api_client, prefix, f"사케 {i}", category_id=sake)
        heavy = i < 6
        body = {
            "product_id": noted["id"],
            "tasted_on": "2026-03-02",
            "rating": 9 if heavy else 4,
            "sensory_profile": {"body": 5 if heavy else 1, "sweetness": 3},
        }
        _post(api_client, f"{prefix}/tastings", body)
    words = [(word["word"], word["count"]) for word in _story(api_client, prefix)["words"]]
    assert words == [("묵직함", 6), ("가벼움", 6)]


def test_only_paid_purchases_set_the_price_of_a_drink(api_client: TestClient, prefix: str) -> None:
    wine = _seed_category(api_client, prefix, name="와인")
    known: dict[str, Any] = {"category_id": wine, "personal_rating": 5}
    for i in range(5):
        _drink(api_client, prefix, f"같은 값 {i}", "20000", **known)
    # 선물(0원)과 미기록이 섞여도 돈을 치른 값만으로 견준다. 섞어 나누면 한 병 1만 원이 된다.
    mixed = _drink(
        api_client,
        prefix,
        "선물도 받은 술",
        "20000",
        "0",
        None,
        category_id=wine,
        personal_rating=9,
    )
    _drink(api_client, prefix, "선물만 받은 술", "0", category_id=wine, personal_rating=9)
    _drink(api_client, prefix, "값을 안 적은 술", None, category_id=wine, personal_rating=9)

    story = _story(api_client, prefix)
    assert story["compared_count"] == 6
    [pick] = story["worth"]["items"]
    assert pick["drink"]["id"] == mixed["id"]
    assert pick["reason"] == "비슷한 값의 와인 5종 평균 5점"
    [spent] = story["spending"]
    # 값을 안 적은 병까지 평균으로 어림하면 13만 원이 되지만, 쓴 돈보다 많이 남을 수는 없다.
    assert (spent["paid"], spent["left"], spent["left_share"]) == (
        "120000.00",
        "120000.00",
        "1.0000",
    )


def test_price_of_a_bottle_is_told_only_when_the_bottles_are_the_same_size(
    api_client: TestClient, prefix: str
) -> None:
    for name, sizes in (("한 가지 용량", (500, 500)), ("다른 용량", (500, 1000))):
        product = _post(
            api_client,
            f"{prefix}/products",
            {
                "name": name,
                "personal_rating": 9,
                "skus": [{"volume_ml": size} for size in sorted(set(sizes))],
            },
        )
        skus = {sku["volume_ml"]: sku["id"] for sku in product["skus"]}
        for size, price in zip(sizes, ("20000", "30000"), strict=True):
            _add_purchase(api_client, prefix, sku_id=skus[size], unit_paid_price=price)
        for bottle in api_client.get(
            f"{prefix}/bottles", params={"product_id": product["id"]}
        ).json():
            finished = api_client.post(f"{prefix}/bottles/{bottle['id']}:finish", json={})
            assert finished.status_code == 200, finished.text

    picks = _story(api_client, prefix)["rebuy"]["items"]
    assert {pick["drink"]["name"]: pick["reason"] for pick in picks} == {
        "한 가지 용량": "2병 마심 · 한 병 25,000원",
        "다른 용량": "2병 마심",
    }


def test_free_bottles_count_as_recorded_but_blank_prices_do_not(
    api_client: TestClient, prefix: str
) -> None:
    for name, price in (("산 술", "15000"), ("받은 술", "0"), ("값을 모르는 술", None)):
        _drink(api_client, prefix, name, price, price)
    [unrated] = _story(api_client, prefix)["now"]
    assert unrated["note"] == (
        "점수가 없는 보유 술 3종(값을 적은 2종의 산 값 30,000원) 가운데 "
        "두 병 이상 있거나 열어 둔 술입니다."
    )


def test_bottles_in_hand_are_offered_with_the_one_to_pour(
    api_client: TestClient, prefix: str
) -> None:
    whisky = _seed_category(api_client, prefix, name="위스키")
    liked = _drink(
        api_client, prefix, "좋아하는 술", "50000", "50000", category_id=whisky, personal_rating=9
    )
    waiting = _drink(api_client, prefix, "미뤄 둔 술", "30000", "30000", category_id=whisky)
    _drink(api_client, prefix, "새로 산 술", "70000", category_id=whisky)
    stock = api_client.get(f"{prefix}/bottles", params={"product_id": liked["id"]}).json()
    opened = (local_today() - datetime.timedelta(days=200)).isoformat()
    url = f"{prefix}/bottles/{stock[0]['id']}:open"
    assert api_client.post(url, json={"opened_on": opened, "remaining_ml": 400}).status_code == 200

    groups = {group["key"]: group for group in _story(api_client, prefix)["now"]}
    assert set(groups) == {"open", "unrated"}
    [pour] = groups["open"]["picks"]["items"]
    assert (pour["bottle_id"], pour["reason"]) == (stock[0]["id"], "개봉 200일")
    [unrated] = groups["unrated"]["picks"]["items"]
    assert (unrated["drink"]["id"], unrated["reason"]) == (waiting["id"], "2병")
    assert groups["unrated"]["note"] == (
        "점수가 없는 보유 술 2종(산 값 130,000원) 가운데 두 병 이상 있거나 열어 둔 술입니다."
    )

    # 잔량이 1/4 아래로 내려가면 홈과 같은 안내로 옮겨 간다.
    url = f"{prefix}/bottles/{stock[0]['id']}:remaining"
    assert api_client.post(url, json={"remaining_ml": 100}).status_code == 200
    [soon] = [g for g in _story(api_client, prefix)["now"] if g["key"] == "soon"]
    home = api_client.get(f"{prefix}/bottles/drink-soon").json()[0]
    assert soon["picks"]["items"][0]["reason"] == home["shelf_life_advice"]["label"]


def test_story_reads_only_my_live_records(
    api_client: TestClient, prefix: str, api_user_id: uuid.UUID
) -> None:
    async def add_foreign_drinks() -> None:
        async with get_session_factory().begin() as session:
            other = User(
                email="story-other@example.com", display_name="다른 사용자", password_hash="unused"
            )
            session.add(other)
            await session.flush()
            assert other.id != api_user_id
            session.add_all(
                Product(
                    user_id=other.id,
                    name=f"남의 술 {i}",
                    normalized_name=f"{i}",
                    personal_rating=10,
                )
                for i in range(6)
            )

    assert api_client.portal is not None
    api_client.portal.call(add_foreign_drinks)
    _drink(api_client, prefix, "내 술", "10000", personal_rating=4)
    gone = _drink(api_client, prefix, "지운 술", "90000", personal_rating=10)
    assert api_client.delete(f"{prefix}/products/{gone['id']}").status_code == 204
    story = _story(api_client, prefix)
    assert (story["rated_count"], story["mean"]) == (1, "4.0")
    assert [row["paid"] for row in story["spending"]] == ["10000.00"]
