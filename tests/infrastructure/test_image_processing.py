"""합성 사진의 방향·색상·투명도 보존과 대용량/손상 입력 처리."""

import hashlib
import io
import os
import uuid
from pathlib import Path
from typing import Any

import pillow_heif
import pytest
from PIL import Image

from sooljang.infrastructure.media import (
    MAX_IMAGE_DIMENSION,
    InvalidImageError,
    process_candidate_image,
    process_uploaded_image,
    process_vision_image,
)
from sooljang.infrastructure.storage import (
    UploadTooLargeError,
    read_upload_within_limit,
    save_upload,
    sniff_image_extension,
)


def _raw(image: Image.Image, fmt: str = "PNG", **options: Any) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format=fmt, **options)
    return buf.getvalue()


def test_large_exif_rotated_label_has_same_direction_and_no_metadata_in_every_output() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "SyntheticCamera"
    with Image.new("RGB", (3200, 3000), "blue") as label:
        label.paste("red", (0, 0, 1600, 3000))
        raw = _raw(label, "JPEG", exif=exif, icc_profile=b"SyntheticProfile", xmp=b"SyntheticXMP")
    result = process_uploaded_image(raw)
    assert (result.width, result.height) == (2250, 2400)
    assert result.sha256 == hashlib.sha256(result.original_bytes).hexdigest()
    assert result.etag == result.sha256[:32]
    for encoded, size in (
        (result.original_bytes, (2250, 2400)),
        (result.medium_bytes, (1125, 1200)),
        (result.thumb_bytes, (375, 400)),
        (process_vision_image(raw), (1125, 1200)),
    ):
        assert all(
            tag not in encoded for tag in (b"SyntheticCamera", b"SyntheticProfile", b"SyntheticXMP")
        )
        with Image.open(io.BytesIO(encoded)) as saved:
            assert saved.format == "WEBP" and saved.size == size
            assert not saved.getexif() and not saved.info.keys() & {"icc_profile", "xmp"}
            top = saved.getpixel((20, 20))
            bottom = saved.getpixel((20, saved.height - 20))
            assert isinstance(top, tuple) and top[0] > 240
            assert isinstance(bottom, tuple) and bottom[2] > 240


@pytest.mark.parametrize("mode", ["LA", "P", "RGBA", "RGB", "L"])
def test_small_png_alpha_is_preserved_even_for_palette_or_transparent_color(mode: str) -> None:
    with Image.new(mode, (64, 32)) as image:
        options: dict[str, Any] = {}
        if mode == "P":
            image.putpalette([0, 0, 0, 255, 255, 255])
            options["transparency"] = 0
        if mode in ("RGB", "L"):
            options["transparency"] = (0, 0, 0) if mode == "RGB" else 0
        image.paste(1 if mode == "P" else "white", (32, 0, 64, 32))
        raw = _raw(image, **options)
    processed = process_uploaded_image(raw)
    for encoded in (
        processed.original_bytes,
        processed.medium_bytes,
        processed.thumb_bytes,
        process_vision_image(raw),
    ):
        with Image.open(io.BytesIO(encoded)) as saved:
            assert saved.size == (64, 32)
            assert saved.mode == "RGBA"
            assert saved.getchannel("A").getpixel((5, 5)) == 0
            assert saved.getchannel("A").getpixel((55, 5)) == 255


@pytest.mark.parametrize(
    ("mode", "fmt", "extension"),
    [
        ("L", "JPEG", ".jpg"),
        ("CMYK", "JPEG", ".jpg"),
        ("RGB", "WEBP", ".webp"),
        ("RGB", "HEIF", ".heic"),
    ],
)
def test_phone_and_grayscale_images_produce_decodable_webp(
    mode: str, fmt: str, extension: str
) -> None:
    if fmt == "HEIF" and not pillow_heif.libheif_info().get("HEIF"):
        pytest.skip("이 환경에는 합성 HEIC fixture 생성용 인코더가 없음")
    with Image.new(mode, (301, 105)) as label:
        raw = _raw(label, fmt)
    assert sniff_image_extension(raw) == extension
    assets = process_uploaded_image(raw)
    for encoded in (assets.original_bytes, process_vision_image(raw)):
        with Image.open(io.BytesIO(encoded)) as saved:
            saved.load()
            assert saved.mode == "RGB" and saved.size == (301, 105)
            assert not saved.getexif()


def test_corrupt_oversized_and_impossible_dimensions_fail_before_conversion() -> None:
    with Image.new("1", (5001, 5000)) as too_many:
        over_pixels = _raw(too_many)
    with Image.new("1", (MAX_IMAGE_DIMENSION + 1, 1)) as too_wide:
        over_dimension = _raw(too_wide)
    with Image.new("RGB", (50, 30)) as valid:
        small = _raw(valid, "JPEG")
    for convert in (process_uploaded_image, process_vision_image):
        with (
            pytest.warns(Image.DecompressionBombWarning),
            pytest.raises(InvalidImageError, match="25MP"),
        ):
            convert(over_pixels)
        with pytest.raises(InvalidImageError, match="해상도"):
            convert(over_dimension)
        with pytest.raises(InvalidImageError):
            convert(small[:-50])
    with pytest.raises(InvalidImageError):
        process_vision_image(small, max_px=0)


def test_candidate_views_number_the_picture_and_put_transparency_on_white() -> None:
    with Image.new("RGBA", (900, 1800)) as bottle:
        bottle.paste("navy", (300, 0, 600, 1800))
        raw = _raw(bottle)
    one, many = (process_candidate_image(raw, number=number) for number in (1, 12))
    assert (one.width, one.height) == (900, 1800)
    with Image.open(io.BytesIO(one.preview)) as preview:
        assert preview.mode == "RGB" and preview.size == (200, 400)
        corner, middle = preview.getpixel((5, 5)), preview.getpixel((100, 200))
    assert isinstance(corner, tuple) and min(corner) > 245
    assert isinstance(middle, tuple) and middle[2] > 100 and middle[0] < 30

    def ink(encoded: bytes) -> int:
        with Image.open(io.BytesIO(encoded)) as tile:
            assert tile.size == (320, 688)
            return sum(tile.crop((0, 0, 320, 44)).convert("L").histogram()[:80])

    # 번호는 그림을 가리지 않게 위쪽 흰 띠에만 있고, 번호마다 다르다.
    assert 0 < ink(one.tile) < ink(many.tile)
    assert one.preview == many.preview


def test_encoder_failure_does_not_return_partial_images(monkeypatch: pytest.MonkeyPatch) -> None:
    with Image.new("RGB", (30, 30)) as label:
        raw = _raw(label)

    def fail_save(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("test encoder failure")

    monkeypatch.setattr(Image.Image, "save", fail_save)
    for convert in (process_uploaded_image, process_vision_image):
        with pytest.raises(InvalidImageError):
            convert(raw)


class _File:
    def __init__(self, data: bytes) -> None:
        self.stream = io.BytesIO(data)

    async def read(self, size: int = -1) -> bytes:
        return self.stream.read(size)


async def test_bounded_upload_accepts_exact_size_and_stops_on_first_excess_byte() -> None:
    raw = bytes(1024 * 1024 + 100)
    for limit in (0, 3, 1024 * 1024, 1024 * 1024 + 32):
        assert await read_upload_within_limit(_File(raw[:limit]), max_bytes=limit) == raw[:limit]
        file = _File(raw)
        with pytest.raises(UploadTooLargeError):
            await read_upload_within_limit(file, max_bytes=limit)
        assert file.stream.tell() == limit + 1
    with pytest.raises(UploadTooLargeError):
        await read_upload_within_limit(_File(b""), max_bytes=-1)


def test_rejected_storage_write_cleans_temporary_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_move(*_args: Any) -> None:
        raise OSError("temporary failure")

    owner = uuid.uuid4()
    monkeypatch.setattr(os, "replace", fail_move)
    with pytest.raises(OSError):
        save_upload(str(tmp_path), user_id=owner, sha256="0" * 64, extension=".webp", data=b"x")
    assert not list((tmp_path / str(owner)).iterdir())


def test_signatures_distinguish_supported_uploads_and_incomplete_headers() -> None:
    assert sniff_image_extension(b"\0\0\0\x18ftypheic") == ".heic"
    assert sniff_image_extension(b"RIFF0000WEBP") == ".webp"
    assert sniff_image_extension(b"\xff\xd8\xff") == ".jpg"
    assert sniff_image_extension(b"\x89PNG\r\n\x1a\n") == ".png"
    assert sniff_image_extension(b"RIFF0000") is None
