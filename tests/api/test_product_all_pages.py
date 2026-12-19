from typing import get_args

import pytest
from fastapi.testclient import TestClient

from sooljang.application.products import SortKey


@pytest.mark.requires_db
def test_all_product_sorts_match_single_page_with_ties_and_nulls(
    api_client: TestClient, prefix: str
) -> None:
    url = f"{prefix}/products"
    for i in range(5):
        product = api_client.post(
            url,
            json={
                "name": f"날짜 검색 {i}",
                "abv": 40 if i < 3 else None,
                "vintage": 2020 if i < 2 else None,
                "personal_rating": 8 if i % 2 else None,
                "skus": [{"volume_ml": 700}],
            },
        ).json()
        if i < 3:
            assert (
                api_client.post(
                    f"{prefix}/purchases",
                    json={
                        "sku_id": product["skus"][0]["id"],
                        "unit_list_price": 150000,
                        "unit_paid_price": i * 70000,
                    },
                ).status_code
                == 201
            )
    for sort in get_args(SortKey):
        for order in ("asc", "desc"):
            query = {"sort": sort, "order": order}
            expected = api_client.get(url, params=query).json()["items"]
            seen = []
            for _ in range(3):
                response = api_client.get(url, params={**query, "limit": 2})
                assert response.status_code == 200, (query, response.text)
                page = response.json()
                seen.extend(page["items"])
                if not page["next_cursor"]:
                    break
                query["cursor"] = page["next_cursor"]
            assert len(seen) == 5
            assert seen == expected, (sort, order)


@pytest.mark.requires_db
def test_command_ranks_exact_name_and_alias_before_limit_and_keeps_cursor(
    api_client: TestClient, prefix: str
) -> None:
    url = f"{prefix}/products"
    for i in range(9):
        assert api_client.post(url, json={"name": f"A{i} 합성 검색"}).status_code == 201
    for row in [
        {"name": "합성 검색"},
        {"name": "합성 검색 테스트"},
        {"name": "별칭 시험", "search_aliases": ["합성 검색"]},
    ]:
        assert api_client.post(url, json=row).status_code == 201
    params = {"q": "합성 검색", "limit": 8}
    first = api_client.get(url, params=params).json()
    assert [r["name"] for r in first["items"][:3]] == ["합성 검색", "합성 검색 테스트", "별칭 시험"]
    second = api_client.get(url, params={**params, "cursor": first["next_cursor"]}).json()
    assert len({p["id"] for p in first["items"] + second["items"]}) == 12
    assert (
        api_client.get(url, params={**params, "sort": "name"})
        .json()["items"][0]["name"]
        .startswith("A")
    )
    assert api_client.get(url, params={"q": "없음"}).json()["items"] == []
