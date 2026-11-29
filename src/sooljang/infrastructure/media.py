"""미디어(이미지) 처리 파이프라인.

업로드 이미지를 받아 EXIF(GPS·기기 정보)를 완전히 제거하고, 회전 방향을 보정한 뒤
브라우저 호환 WebP 썸네일(400px)·미디엄(1200px) 변형을 생성한다.
HEIC(아이폰 사진)도 자동으로 WebP 로 변환해 모든 브라우저에서 깨지지 않게 한다.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import pillow_heif
from PIL import Image, ImageOps

pillow_heif.register_heif_opener()

THUMB_MAX_PX = 400
MEDIUM_MAX_PX = 1200
ORIGINAL_MAX_PX = 2400


class InvalidImageError(Exception):
    """손상되었거나 디코딩할 수 없는 이미지."""


@dataclass(frozen=True, slots=True)
class ProcessedImage:
    """EXIF 가 제거되고 변형이 생성된 이미지 결과."""

    original_bytes: bytes
    original_content_type: str
    original_extension: str
    thumb_bytes: bytes
    medium_bytes: bytes
    width: int
    height: int
    sha256: str
    etag: str


def _to_rgb_clean(img: Image.Image) -> Image.Image:
    """EXIF 방향 보정 후 메타데이터 없는 깨끗한 RGB/RGBA 이미지로 복사한다."""
    transposed = ImageOps.exif_transpose(img)
    if transposed.mode in ("RGBA", "LA") or (
        transposed.mode == "P" and "transparency" in transposed.info
    ):
        rgba = transposed.convert("RGBA")
        clean = Image.new("RGBA", rgba.size)
        clean.paste(rgba)
        return clean
    rgb = transposed.convert("RGB")
    clean = Image.new("RGB", rgb.size)
    clean.paste(rgb)
    return clean


def _encode_webp(img: Image.Image, *, max_px: int, quality: int) -> bytes:
    copy = img.copy()
    if max(copy.size) > max_px:
        copy.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def process_uploaded_image(raw_bytes: bytes) -> ProcessedImage:
    """업로드된 이미지 바이트에서 EXIF 를 제거하고 원본·미디엄·썸네일 WebP 를 생성한다."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            opened.load()
            clean = _to_rgb_clean(opened)
    except Exception as error:
        raise InvalidImageError("이미지를 디코딩할 수 없습니다") from error

    width, height = clean.size
    original_bytes = _encode_webp(clean, max_px=ORIGINAL_MAX_PX, quality=88)
    medium_bytes = _encode_webp(clean, max_px=MEDIUM_MAX_PX, quality=82)
    thumb_bytes = _encode_webp(clean, max_px=THUMB_MAX_PX, quality=76)
    sha256 = hashlib.sha256(original_bytes).hexdigest()
    return ProcessedImage(
        original_bytes=original_bytes,
        original_content_type="image/webp",
        original_extension=".webp",
        thumb_bytes=thumb_bytes,
        medium_bytes=medium_bytes,
        width=width,
        height=height,
        sha256=sha256,
        etag=sha256[:32],
    )
