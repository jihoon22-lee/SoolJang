"""OCR 사진 전처리의 입력 경계와 비동기 실행을 외부 서비스 없이 확인한다."""

import asyncio
import io
import threading
from typing import Any

import pytest
from fastapi import UploadFile
from PIL import Image

from sooljang.api.errors import ValidationFailedError
from sooljang.api.routes import ai
from tests.infrastructure.test_media_and_search import _make_jpeg_with_exif


async def test_two_photos_are_encoded_once_each_off_the_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    photos = [
        UploadFile(file=io.BytesIO(_make_jpeg_with_exif(width, height)), filename="label.jpg")
        for width, height in ((1600, 1200), (1200, 1600))
    ]
    loop_thread = threading.get_ident()
    encodes: list[tuple[int, tuple[int, int], int]] = []
    save = Image.Image.save

    def record_save(image: Image.Image, *args: Any, **kwargs: Any) -> None:
        assert kwargs["format"] == "WEBP"
        encodes.append((threading.get_ident(), image.size, kwargs["quality"]))
        save(image, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", record_save)
    try:
        prepared = await asyncio.gather(
            ai._prepare_vision_image(photos[0]),
            ai._prepare_vision_image(photos[1], optional=True),
        )
    finally:
        for upload in photos:
            await upload.close()
    assert sorted(size for _, size, _ in encodes) == [(900, 1200), (1200, 900)]
    assert all(thread != loop_thread and quality == 82 for thread, _, quality in encodes)
    for item in prepared:
        assert item is not None and item.media_type == "image/webp"
        assert b"SecretCameraMake" not in item.data


async def test_optional_empty_receipt_is_omitted_but_malformed_photos_fail_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await ai._prepare_vision_image(UploadFile(file=io.BytesIO()), optional=True) is None
    monkeypatch.setattr(ai, "MAX_OCR_IMAGE_BYTES", 32)
    for raw in (b"", b"not an image", b"RIFF0000WEBP", b"0" * 33):
        with pytest.raises(ValidationFailedError):
            await ai._prepare_vision_image(UploadFile(file=io.BytesIO(raw)), optional=bool(raw))
