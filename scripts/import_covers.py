"""미리 준비한 대표 이미지 묶음을 제품에 적용한다. 기본은 미리보기이며 아무것도 쓰지 않는다.

묶음은 `manifest.json` 과 배경을 다듬은 이미지 파일로 이루어진다. 준비한 뒤 이름이나
빈티지가 바뀐 제품, 지워진 제품, 사용자가 직접 고른 대표 이미지는 건너뛴다. 중간에 멈추면
같은 명령을 다시 실행해 이어 간다. 몇 분이 걸리므로 처리한 수를 알린다. 출력에는 술 이름을
남기지 않는다.

사용 예:
    python scripts/import_covers.py /tmp/covers            # 미리보기
    python scripts/import_covers.py /tmp/covers --apply    # 적용
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import sys
import uuid
from collections import Counter
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from sooljang.application.covers import CoverSource, apply_cover, live_cover
from sooljang.config import get_settings
from sooljang.infrastructure.database.models import Product
from sooljang.infrastructure.database.session import get_session_factory
from sooljang.infrastructure.media import InvalidImageError, process_cover_image

#: 이만큼 처리할 때마다 진행을 알린다.
PROGRESS_EVERY = 50

LABELS = {
    "ready": "적용할 이미지",
    "applied": "적용함",
    "same": "이미 적용됨",
    "chosen": "직접 고른 대표가 있어 건너뜀",
    "changed": "이름·빈티지가 달라졌거나 지워진 제품이라 건너뜀",
    "broken": "읽을 수 없는 이미지",
}


class CoverItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: uuid.UUID
    #: 준비할 때의 이름과 빈티지. 다른 술에 잘못 붙지 않게 대조한다.
    name: str
    vintage: int | None
    file: str = Field(pattern=r"^[0-9A-Za-z_-]+\.(webp|png|jpg)$")
    file_sha256: str
    source: CoverSource


class CoverBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CoverItem]


async def _place(session: AsyncSession, bundle: Path, item: CoverItem, *, write: bool) -> str:
    product = await session.get(Product, item.product_id)
    if (
        product is None
        or product.deleted_at is not None
        or (product.name, product.vintage) != (item.name, item.vintage)
    ):
        return "changed"
    current = await live_cover(session, user_id=product.user_id, product_id=product.id)
    if current is not None and current.source is not None:
        if current.source.get("match") == "chosen":
            return "chosen"
        if current.source == item.source.model_dump(mode="json"):
            return "same"
    try:
        raw = (bundle / item.file).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item.file_sha256:
            return "broken"
        image = await asyncio.to_thread(process_cover_image, raw, isolate=False)
    except OSError, InvalidImageError:
        return "broken"
    if not write:
        return "ready"
    await apply_cover(
        session,
        user_id=product.user_id,
        product_id=product.id,
        image=image,
        source=item.source,
        upload_dir=get_settings().upload_dir,
    )
    return "applied"


async def import_covers(bundle: Path, *, write: bool) -> dict[str, list[uuid.UUID]]:
    manifest = CoverBundle.model_validate_json((bundle / "manifest.json").read_bytes())
    counts = Counter(item.product_id for item in manifest.items)
    if repeated := [str(key) for key, count in counts.items() if count > 1]:
        raise ValueError(f"같은 제품이 두 번 들어 있습니다: {', '.join(repeated)}")
    results: dict[str, list[uuid.UUID]] = {}
    for done, item in enumerate(manifest.items, 1):
        async with get_session_factory()() as session:
            state = await _place(session, bundle, item, write=write)
        results.setdefault(state, []).append(item.product_id)
        if done % PROGRESS_EVERY == 0:
            print(f"{done}/{len(manifest.items)}", file=sys.stderr, flush=True)
    return results


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="대표 이미지 묶음을 제품에 적용한다")
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--apply", action="store_true", help="미리보기 대신 실제로 저장한다")
    options = parser.parse_args(argv)
    try:
        results = await import_covers(options.bundle, write=options.apply)
    except (OSError, ValidationError, ValueError) as error:
        print(f"묶음을 읽을 수 없습니다: {error}", file=sys.stderr)
        return 2
    for state, label in LABELS.items():
        products = results.get(state, [])
        print(f"{label}: {len(products)}")
        if state in {"changed", "broken"}:
            for product_id in products:
                print(f"  {product_id}")
    return int("broken" in results)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
