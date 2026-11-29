"""기존 업로드 첨부 이미지에 WebP 썸네일·미디엄·ETag 를 일괄 생성(멱등 백필)한다.

사용 예:
    uv run python scripts/backfill-thumbnails.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import select

from sooljang.config import get_settings
from sooljang.infrastructure.database.models import Attachment
from sooljang.infrastructure.database.session import get_session_factory
from sooljang.infrastructure.media import InvalidImageError, process_uploaded_image
from sooljang.infrastructure.storage import save_upload


async def main() -> int:
    settings = get_settings()
    factory = get_session_factory()
    processed_count = 0
    skipped_count = 0
    async with factory() as session:
        rows = list(
            await session.scalars(
                select(Attachment).where(
                    Attachment.deleted_at.is_(None),
                    Attachment.thumb_path.is_(None),
                )
            )
        )
        for row in rows:
            src_path = Path(settings.upload_dir) / row.storage_path
            if not src_path.is_file():
                skipped_count += 1
                continue
            try:
                result = process_uploaded_image(src_path.read_bytes())
            except InvalidImageError:
                skipped_count += 1
                continue
            row.medium_path = save_upload(
                settings.upload_dir,
                user_id=row.user_id,
                sha256=row.sha256,
                extension=".webp",
                data=result.medium_bytes,
                suffix="_med",
            )
            row.thumb_path = save_upload(
                settings.upload_dir,
                user_id=row.user_id,
                sha256=row.sha256,
                extension=".webp",
                data=result.thumb_bytes,
                suffix="_thumb",
            )
            row.width = result.width
            row.height = result.height
            row.etag = row.etag or row.sha256[:32]
            processed_count += 1
        await session.commit()
    print(f"썸네일 백필 완료: 생성 {processed_count}건, 건너뜀 {skipped_count}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
