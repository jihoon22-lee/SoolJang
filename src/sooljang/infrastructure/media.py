"""미디어(이미지) 처리 파이프라인.

업로드 이미지를 받아 EXIF(GPS·기기 정보)를 완전히 제거하고, 회전 방향을 보정한 뒤
브라우저 호환 WebP 썸네일(400px)·미디엄(1200px) 변형을 생성한다.
HEIC(아이폰 사진)도 자동으로 WebP 로 변환해 모든 브라우저에서 깨지지 않게 한다.
"""

from __future__ import annotations

import hashlib
import io
from contextlib import closing
from dataclasses import dataclass

import pillow_heif
from PIL import Image, ImageDraw, ImageFont, ImageOps

from sooljang.infrastructure.cutout import drop_small_parts, remove_plain_background

pillow_heif.register_heif_opener()

THUMB_MAX_PX = 400
MEDIUM_MAX_PX = 1200
ORIGINAL_MAX_PX = 2400
#: AI 가 라벨을 읽을 수 있으면서 토큰을 아끼는 크기.
TILE_MAX_PX = 640
#: 배경을 덜어내는 작업 해상도. 저장은 MEDIUM_MAX_PX 까지만 한다.
COVER_WORK_PX = 1600
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_DIMENSION = 10_000

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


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
    #: 배경 없이 술만 남은 그림인지.
    cut_out: bool = False


def _validate_dimensions(img: Image.Image) -> None:
    w, h = img.size
    if w <= 0 or h <= 0 or w > MAX_IMAGE_DIMENSION or h > MAX_IMAGE_DIMENSION:
        raise InvalidImageError("이미지 해상도가 허용 범위를 초과했습니다")
    if w * h > MAX_IMAGE_PIXELS:
        raise InvalidImageError("이미지 픽셀 수가 허용 상한(25MP)을 초과했습니다")


def _decode_clean(raw_bytes: bytes, *, vision_max_px: int | None = None) -> Image.Image:
    """전체 해상도를 먼저 검증하고 방향 보정·필요한 색상 변환만 수행한다."""
    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            _validate_dimensions(opened)
            if vision_max_px is not None and opened.format == "JPEG" and opened.mode == "RGB":
                # OCR만 JPEG 디코더 단계에서 축소한다. 4000×3000은 2000×1500으로
                # 읽은 뒤 LANCZOS로 1200×900까지 줄인다. 저장용 사진은 원 해상도로 읽는다.
                opened.thumbnail(
                    (vision_max_px, vision_max_px), Image.Resampling.LANCZOS, reducing_gap=1.25
                )
            ImageOps.exif_transpose(opened, in_place=True)
            mode = "RGBA" if opened.has_transparency_data else "RGB"
            clean = opened if opened.mode == mode else opened.convert(mode)
            clean.info.clear()
            return clean
    except InvalidImageError:
        raise
    except Exception as error:
        raise InvalidImageError("이미지를 디코딩할 수 없습니다") from error


def _encode_webp_inplace(img: Image.Image, *, max_px: int, quality: int, method: int = 2) -> bytes:
    """이미지를 제자리(cascade) 축소하며 WebP 바이트로 인코딩한다."""
    try:
        if max(img.size) > max_px:
            img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(
            buf, format="WEBP", quality=quality, method=method, exif=b"", icc_profile=b"", xmp=b""
        )
        return buf.getvalue()
    except (OSError, ValueError) as error:
        raise InvalidImageError("이미지를 WebP로 변환할 수 없습니다") from error


def process_uploaded_image(raw_bytes: bytes) -> ProcessedImage:
    """업로드된 이미지 바이트에서 EXIF 를 제거하고 원본·미디엄·썸네일 WebP 를 생성한다."""
    with closing(_decode_clean(raw_bytes)) as clean:
        original_bytes = _encode_webp_inplace(clean, max_px=ORIGINAL_MAX_PX, quality=88)
        width, height = clean.size
        medium_bytes = _encode_webp_inplace(clean, max_px=MEDIUM_MAX_PX, quality=82)
        thumb_bytes = _encode_webp_inplace(clean, max_px=THUMB_MAX_PX, quality=76)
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


def process_cover_image(raw_bytes: bytes, *, isolate: bool = True) -> ProcessedImage:
    """인터넷 상품 사진에서 배경과 여백을 덜어내 대표 이미지를 만든다.

    배경이 고르지 않아 덜어낼 수 없으면 사진 전체를 그대로 쓴다. 배경을 미리 다듬은 이미지는
    `isolate=False` 로 투명한 여백만 자른다. 화면에 필요한 크기만 저장하므로 원본과 미디엄은
    같은 파일이다.
    """
    with closing(_decode_clean(raw_bytes)) as clean:
        clean.thumbnail((COVER_WORK_PX, COVER_WORK_PX), Image.Resampling.LANCZOS)
        cover = _trim(_isolate_bottle(clean) if isolate else clean)
        full_bytes = _encode_webp_inplace(cover, max_px=MEDIUM_MAX_PX, quality=86, method=4)
        width, height = cover.size
        thumb_bytes = _encode_webp_inplace(cover, max_px=THUMB_MAX_PX, quality=80, method=4)
        cut_out = cover.mode == "RGBA"
    sha256 = hashlib.sha256(full_bytes).hexdigest()
    return ProcessedImage(
        original_bytes=full_bytes,
        original_content_type="image/webp",
        original_extension=".webp",
        thumb_bytes=thumb_bytes,
        medium_bytes=full_bytes,
        width=width,
        height=height,
        sha256=sha256,
        etag=sha256[:32],
        cut_out=cut_out,
    )


@dataclass(frozen=True, slots=True)
class CandidateViews:
    """내려받은 후보 한 장의 크기와 두 가지 보기."""

    width: int
    height: int
    #: 화면에서 고를 때 보이는 작은 그림.
    preview: bytes
    #: AI 가 비교할 그림. 위쪽 흰 띠에 번호가 있다.
    tile: bytes


def process_candidate_image(raw_bytes: bytes, *, number: int) -> CandidateViews:
    """대표 이미지 후보를 한 번만 해독해 비교용 그림과 미리보기를 만든다."""
    with closing(_decode_clean(raw_bytes)) as clean:
        width, height = clean.size
        clean.thumbnail((TILE_MAX_PX, TILE_MAX_PX), Image.Resampling.LANCZOS)
        flat = Image.new("RGB", clean.size, "white")
        flat.paste(clean, mask=clean.getchannel("A") if clean.mode == "RGBA" else None)
    with closing(flat):
        # 모델이 순서를 세다 번호를 밀리지 않도록 그림마다 번호를 새긴다.
        tile = Image.new("RGB", (max(flat.width, 96), flat.height + 48), "white")
        tile.paste(flat, ((tile.width - flat.width) // 2, 48))
        ImageDraw.Draw(tile).text(
            (8, 4), str(number), fill="black", font=ImageFont.load_default(36)
        )
        tile_bytes = _encode_webp_inplace(tile, max_px=TILE_MAX_PX + 48, quality=82)
        return CandidateViews(
            width=width,
            height=height,
            preview=_encode_webp_inplace(flat, max_px=THUMB_MAX_PX, quality=76),
            tile=tile_bytes,
        )


def _isolate_bottle(image: Image.Image) -> Image.Image:
    if image.mode == "RGBA":
        # 투명한 여백 안에 흰 배경 사진이 통째로 든 그림은 여백만 버리고 일반 사진으로 다룬다
        image = image.crop(image.getchannel("A").getbbox())
        lowest, _ = image.getchannel("A").getextrema()
        if isinstance(lowest, int) and lowest < 16:
            return drop_small_parts(image)
    cut = remove_plain_background(image)
    return image.convert("RGB") if cut is None else cut


def _trim(image: Image.Image) -> Image.Image:
    """투명한 여백을 잘라 병이 화면을 채우게 한다."""
    if image.mode != "RGBA":
        return image
    box = image.getchannel("A").point(lambda value: 255 if value > 24 else 0).getbbox()
    if box is None:
        raise InvalidImageError("이미지에 보이는 내용이 없습니다")
    left, top, right, bottom = box
    margin = max(2, max(right - left, bottom - top) // 100)
    return image.crop(
        (
            max(0, left - margin),
            max(0, top - margin),
            min(image.width, right + margin),
            min(image.height, bottom + margin),
        )
    )


def process_vision_image(raw_bytes: bytes, *, max_px: int = MEDIUM_MAX_PX) -> bytes:
    """AI 비전 OCR 전용 단일 패스 WebP 전처리(불필요한 2400px·400px 인코딩 제거)."""
    if not 1 <= max_px <= MAX_IMAGE_DIMENSION:
        raise InvalidImageError("이미지 목표 해상도가 허용 범위를 벗어났습니다")
    with closing(_decode_clean(raw_bytes, vision_max_px=max_px)) as clean:
        return _encode_webp_inplace(clean, max_px=max_px, quality=82, method=2)
