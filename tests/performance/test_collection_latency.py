"""제품 수에 따른 API 지연을 동일한 13개 요청으로 측정하는 선택형 검사."""

import json
import math
import os
import random
import statistics
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.performance.test_scale_benchmarks import (
    REAL_SCALE_BOTTLES,
    REAL_SCALE_PRODUCTS,
    _seed_via_direct_session,
)

pytestmark = [
    pytest.mark.benchmark,
    pytest.mark.skipif(
        not os.getenv("SOOLJANG_BENCHMARK_REPORT_DIR"),
        reason="SOOLJANG_BENCHMARK_REPORT_DIR 설정 시에만 반복 측정",
    ),
    pytest.mark.timeout(1800),
]


@pytest.mark.parametrize("scale", [1, 10])
async def test_collection_latency(
    api_client: TestClient, api_user_id: uuid.UUID, scale: int, prefix: str
) -> None:
    n = REAL_SCALE_PRODUCTS * scale
    count = REAL_SCALE_BOTTLES * scale
    rounds = int(os.getenv("SOOLJANG_BENCHMARK_SAMPLES", "70"))
    assert rounds > 0
    await _seed_via_direct_session(user_id=api_user_id, product_count=n, total_bottles=count)
    query = "벤치마크 술 00042"
    lookup = api_client.get(f"{prefix}/products", params={"q": query, "limit": 8})
    product = lookup.json()["items"][0]
    assert product["name"] == query
    pid = product["id"]
    calls: list[tuple[str, str, dict[str, Any]]] = [
        ("cellar", "products", {"sort": "updated_at", "order": "desc", "limit": 60}),
        ("cmd", "products", {"q": query, "limit": 8}),
        ("detail", f"products/{pid}", {}),
        ("similar", f"products/{pid}/similar", {"limit": 4}),
        ("summary", "stats/summary", {}),
        ("insights", "stats/insights", {}),
        ("story", "stats/story", {}),
        ("rankings", "stats/rankings", {}),
        ("category", "stats/by-category", {}),
        (
            "pivot",
            "stats/pivot",
            {"row_dimension": "vendor", "column_dimension": "category", "metric": "discount_rate"},
        ),
        ("timeseries", "stats/timeseries", {}),
        ("drinkable", "bottles/drinkable", {"limit": 100}),
        ("quality", "quality", {}),
    ]
    samples: dict[str, list[float]] = {name: [] for name, _, _ in calls}
    sql: dict[str, list[int]] = {name: [] for name, _, _ in calls}
    sizes: dict[str, int] = {}
    executed = 0

    def count_sql(*_: Any) -> None:
        nonlocal executed
        executed += 1

    rng = random.Random(42)
    event.listen(Engine, "before_cursor_execute", count_sql)
    try:
        for i in range(-2, rounds):
            rng.shuffle(calls)
            for name, path, params in calls:
                route = f"{prefix}/{path}"
                executed = 0
                start = time.perf_counter_ns()
                res = (
                    api_client.post(route, json=params)
                    if name == "pivot"
                    else api_client.get(route, params=params)
                )
                elapsed = (time.perf_counter_ns() - start) / 1_000_000
                assert res.status_code == 200, (name, res.status_code)
                if name == "drinkable":
                    assert len(res.json()) == 100 and len(res.content) <= 80_000
                if name == "summary":
                    assert res.json()["purchased_count"] == count
                if name == "story":
                    assert res.json()["types"] and res.json()["now"]
                if i >= 0:
                    samples[name].append(round(elapsed, 3))
                    sql[name].append(executed)
                    sizes[name] = len(res.content)
    finally:
        event.remove(Engine, "before_cursor_execute", count_sql)

    result = {
        name: {
            "p50": round(statistics.median(values), 2),
            "p95": sorted(values)[math.ceil(0.95 * rounds) - 1],
            "sql_count": statistics.mode(sql[name]),
            "bytes": sizes[name],
            "n": rounds,
            "ms": values,
        }
        for name, values in samples.items()
    }
    out = Path(os.environ["SOOLJANG_BENCHMARK_REPORT_DIR"])
    out.mkdir(exist_ok=True, parents=True)
    (out / f"latency-{n}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
