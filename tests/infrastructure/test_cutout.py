"""상품 사진에서 배경만 덜어내고, 병 안쪽의 흰 부분은 남긴다."""

import io

import pytest
from PIL import Image, ImageDraw

from sooljang.infrastructure.cutout import remove_plain_background
from sooljang.infrastructure.media import InvalidImageError, process_cover_image

WHITE = (255, 255, 255)


def _photo(background: tuple[int, int, int] = WHITE, size: tuple[int, int] = (400, 800)):
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)
    draw.rectangle((140, 80, 260, 720), fill=(110, 30, 40))
    # 병 안쪽의 흰 라벨. 배경과 같은 색이지만 바깥과 이어지지 않는다.
    draw.rectangle((150, 400, 250, 560), fill=WHITE)
    return image, draw


def _pixel(image: Image.Image, x: int, y: int) -> tuple[int, ...]:
    value = image.getpixel((x, y))
    assert isinstance(value, tuple)
    return tuple(int(channel) for channel in value)


def _alpha(image: Image.Image, x: int, y: int) -> int:
    return _pixel(image, x, y)[3]


def _encoded(image: Image.Image, fmt: str = "PNG") -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.mark.parametrize("background", [WHITE, (12, 12, 14), (236, 231, 222)])
def test_plain_background_becomes_transparent_and_the_bottle_stays(
    background: tuple[int, int, int],
) -> None:
    image, _ = _photo(background)
    cut = remove_plain_background(image)
    assert cut is not None and cut.mode == "RGBA" and cut.size == image.size
    assert _alpha(cut, 10, 10) == 0 and _alpha(cut, 390, 790) == 0
    assert _alpha(cut, 200, 200) == 255


def test_white_label_inside_the_bottle_is_kept() -> None:
    cut = remove_plain_background(_photo()[0])
    assert cut is not None
    assert _alpha(cut, 200, 480) == 255
    assert _pixel(cut, 200, 480)[:3] == WHITE


def test_edges_do_not_keep_a_rim_of_the_background_colour() -> None:
    """어두운 화면에 올렸을 때 흰 테두리가 보이지 않아야 한다."""
    cut = remove_plain_background(_photo()[0])
    assert cut is not None
    dark = Image.new("RGBA", cut.size, (20, 20, 20, 255))
    dark.alpha_composite(cut)
    assert max(min(_pixel(dark, x, 240)[:3]) for x in range(130, 271)) < 90


def test_separate_logo_and_soft_floor_shadow_are_dropped() -> None:
    image, draw = _photo()
    draw.rectangle((20, 20, 70, 50), fill=(200, 20, 20))
    for step in range(50):  # 바닥 쪽으로 옅어져 흰 배경과 이어지는 그림자
        shade = 200 + step
        draw.rectangle((120, 721 + step, 280, 721 + step), fill=(shade, shade, shade))
    cut = remove_plain_background(image)
    assert cut is not None
    assert _alpha(cut, 45, 35) == 0
    assert _alpha(cut, 200, 745) == 0
    assert _alpha(cut, 200, 200) == 255


def test_two_large_objects_are_both_kept() -> None:
    """병과 상자를 나란히 찍은 사진에서는 둘 다 남긴다."""
    image, draw = _photo()
    draw.rectangle((290, 100, 390, 720), fill=(30, 60, 90))
    cut = remove_plain_background(image)
    assert cut is not None
    assert _alpha(cut, 200, 200) == 255 and _alpha(cut, 340, 200) == 255


def _pale_can(outline: tuple[int, int, int] | None) -> Image.Image:
    """흰 배경 위의 흰 캔. 옆면이 배경과 천천히 이어지고 위아래 테두리와 글자만 짙다."""
    image = Image.new("RGB", (400, 800), WHITE)
    draw = ImageDraw.Draw(image)
    for x in range(140, 261):
        shade = 254 - (x - 140) * 26 // 120
        draw.line((x, 80, x, 720), fill=(shade, shade, shade))
    draw.rectangle((140, 80, 260, 96), fill=(90, 90, 96))
    draw.rectangle((140, 704, 260, 720), fill=(90, 90, 96))
    draw.rectangle((170, 300, 230, 380), fill=(20, 90, 160))
    if outline is not None:
        draw.rectangle((140, 80, 260, 720), outline=outline, width=3)
    return image


def test_photo_is_kept_whole_when_the_cut_would_eat_into_a_white_can() -> None:
    """윤곽이 없는 흰 캔은 배경과 가를 수 없다. 반쯤 파먹은 그림보다 원래 사진이 낫다."""
    assert remove_plain_background(_pale_can(outline=None)) is None
    cover = process_cover_image(_encoded(_pale_can(outline=None)))
    assert (cover.width, cover.height) == (400, 800)


def test_white_can_with_a_visible_outline_is_cut() -> None:
    cut = remove_plain_background(_pale_can(outline=(120, 124, 130)))
    assert cut is not None
    assert _alpha(cut, 150, 500) == 255 and _alpha(cut, 20, 500) == 0


def _bottle() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """흰 배경 위의 목이 가는 병."""
    image = Image.new("RGB", (400, 800), WHITE)
    draw = ImageDraw.Draw(image)
    draw.rectangle((175, 80, 225, 260), fill=(70, 40, 20))
    draw.rectangle((130, 260, 270, 720), fill=(70, 40, 20))
    return image, draw


@pytest.mark.parametrize(
    "white_part",
    [
        pytest.param((130, 400, 240, 520), id="옆면까지 이어진 흰 라벨"),
        pytest.param((170, 200, 230, 262), id="목을 가로지르는 흰 띠"),
        pytest.param((185, 80, 215, 240), id="속이 비치는 병목"),
    ],
)
def test_photo_is_kept_whole_when_part_of_the_bottle_would_be_lost(
    white_part: tuple[int, int, int, int],
) -> None:
    """배경색과 같은 부분으로 배경이 새어 들면 한쪽이 파이거나 목이 떨어져 나간다."""
    image, draw = _bottle()
    assert remove_plain_background(image) is not None
    draw.rectangle(white_part, fill=WHITE)
    assert remove_plain_background(image) is None


def test_notch_under_a_plastic_bottle_is_not_damage() -> None:
    image, draw = _bottle()
    draw.polygon([(180, 720), (220, 720), (200, 680)], fill=WHITE)
    cut = remove_plain_background(image)
    assert cut is not None
    assert _alpha(cut, 200, 715) == 0 and _alpha(cut, 200, 600) == 255


def test_opaque_photo_with_transparent_margins_loses_its_background_too() -> None:
    """투명한 여백 안에 흰 배경 사진이 통째로 든 그림."""
    image = Image.new("RGBA", (600, 1000), (0, 0, 0, 0))
    image.paste(_photo()[0], (100, 100))
    cover = process_cover_image(_encoded(image))
    assert 640 <= cover.height <= 680 and 120 <= cover.width <= 150


def test_uneven_background_is_left_alone() -> None:
    image = Image.effect_noise((300, 400), 90).convert("RGB")
    assert remove_plain_background(image) is None


@pytest.mark.parametrize("color", [WHITE, (90, 20, 30)])
def test_blank_picture_is_left_alone(color: tuple[int, int, int]) -> None:
    assert remove_plain_background(Image.new("RGB", (200, 300), color)) is None


def test_cover_is_trimmed_to_the_bottle_and_keeps_transparency() -> None:
    cover = process_cover_image(_encoded(_photo()[0]))
    with Image.open(io.BytesIO(cover.original_bytes)) as image:
        assert image.format == "WEBP" and image.has_transparency_data
        assert image.size == (cover.width, cover.height)
        # 640px 높이 병이 여백 없이 화면을 채운다.
        assert 640 <= cover.height <= 680 and 120 <= cover.width <= 150
    with Image.open(io.BytesIO(cover.thumb_bytes)) as thumb:
        assert max(thumb.size) == 400 and thumb.has_transparency_data
    assert cover.medium_bytes == cover.original_bytes
    assert cover.original_content_type == "image/webp" and len(cover.sha256) == 64


def test_transparent_source_is_trimmed_without_cutting_again() -> None:
    image = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((100, 100, 199, 499), fill=(255, 255, 255, 255))
    cover = process_cover_image(_encoded(image))
    assert 400 <= cover.height <= 430 and 100 <= cover.width <= 110


def test_prepared_image_keeps_every_part() -> None:
    """미리 다듬은 이미지는 다시 판단하지 않고 여백만 자른다."""
    image = Image.new("RGBA", (300, 600), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((100, 100, 199, 499), fill=(110, 30, 40, 255))
    draw.rectangle((240, 100, 259, 119), fill=(200, 20, 20, 255))
    kept = process_cover_image(_encoded(image), isolate=False)
    assert kept.width >= 160
    assert process_cover_image(_encoded(image)).width <= 110


def test_fully_transparent_image_is_refused() -> None:
    with pytest.raises(InvalidImageError, match="보이는 내용"):
        process_cover_image(_encoded(Image.new("RGBA", (40, 40), (0, 0, 0, 0))))


def test_photo_with_a_scene_is_kept_whole() -> None:
    image = Image.effect_noise((900, 600), 90).convert("RGB")
    cover = process_cover_image(_encoded(image, "JPEG"))
    assert (cover.width, cover.height) == (900, 600)


def test_large_cover_is_limited_to_1200px() -> None:
    cover = process_cover_image(_encoded(_photo(size=(400, 800))[0].resize((2000, 4000))))
    assert cover.height == 1200


def test_broken_image_is_refused() -> None:
    with pytest.raises(InvalidImageError):
        process_cover_image(b"\x89PNG\r\n\x1a\nbroken")
