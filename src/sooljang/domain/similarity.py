"""순수 도메인 취향 유사도 계산 (5축 감각 거리 + 향미 태그 Jaccard + 주종 보너스)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from sooljang.domain.flavor_taxonomy import SENSORY_AXES

_AXIS_KEYS = tuple(k for k, _ in SENSORY_AXES)


@dataclass(frozen=True, slots=True)
class ProductTasteVector:
    product_id: uuid.UUID
    product_name: str
    category_id: uuid.UUID | None
    sensory: Mapping[str, float]
    flavor_tags: frozenset[str]
    in_stock_count: int
    effective_rating: float | None = None
    sample_count: int | None = None


@dataclass(frozen=True, slots=True)
class SimilarProductMatch:
    product_id: uuid.UUID
    product_name: str
    score: float
    shared_flavors: tuple[str, ...]
    in_stock_count: int
    effective_rating: float | None = None


def sensory_similarity(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    """한 축에서도 강도 차이를 보존한다. 공통 축이 적으면 근거 가중치를 낮춘다."""
    common = [k for k in _AXIS_KEYS if k in a and k in b]
    if not common:
        return 0.0
    distance = sum(abs(a[k] - b[k]) for k in common) / (4 * len(common))
    weight = 0.5 if len(common) == 1 else 0.75 + 0.05 * len(common)
    return max(0.0, 1 - distance) * weight


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def rank_similar_products(
    target: ProductTasteVector,
    candidates: Iterable[ProductTasteVector],
    *,
    limit: int = 5,
) -> list[SimilarProductMatch]:
    """기준 제품과 향미·감각·주종이 가장 유사한 제품 상위 N개를 계산한다."""
    matches: list[SimilarProductMatch] = []
    for cand in candidates:
        if cand.product_id == target.product_id:
            continue
        sensory_sim = sensory_similarity(target.sensory, cand.sensory)
        flavor_sim = _jaccard(target.flavor_tags, cand.flavor_tags)
        same_cat = (
            1.0
            if target.category_id is not None and cand.category_id == target.category_id
            else 0.0
        )
        # 동일한 데이터일 때 단 한 번의 관측이 여러 관측과 같은 신뢰도를 받지 않는다.
        evidence = min(
            (n for n in (target.sample_count, cand.sample_count) if n is not None),
            default=3,
        )
        weight = 0.8 + 0.2 * min(evidence / 3, 1.0)
        score = round((0.55 * sensory_sim + 0.35 * flavor_sim) * weight + 0.10 * same_cat, 4)
        if score <= 0.05:
            continue
        shared = tuple(sorted(target.flavor_tags & cand.flavor_tags)[:5])
        matches.append(
            SimilarProductMatch(
                product_id=cand.product_id,
                product_name=cand.product_name,
                score=score,
                shared_flavors=shared,
                in_stock_count=cand.in_stock_count,
                effective_rating=cand.effective_rating,
            )
        )
    matches.sort(key=lambda m: (-m.score, -(m.effective_rating or 0.0), m.product_name))
    return matches[:limit]
