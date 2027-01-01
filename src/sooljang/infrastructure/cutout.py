"""배경이 고른 상품 사진에서 술만 남긴다.

축소본의 가장자리부터 배경색과 비슷한 화소를 따라가 "바깥"을 정한다. 병 안쪽의 흰 라벨이나
투명한 유리는 바깥과 이어지지 않으므로 남는다. 원래 해상도에서는 바깥과 맞닿은 몇 화소만
배경색과의 차이로 다듬는다. 배경이 고르지 않은 사진과, 윤곽이 없어 병을 파먹거나 병의 일부를
잃게 되는 사진은 건드리지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from PIL import Image, ImageChops, ImageFilter

type Color = tuple[int, int, int]

_WORK_PX = 640
#: 배경으로 보는 색 차이. JPEG 잡티보다 크고 옅은 병 윤곽보다 작다.
_SAME_COLOR = 14
#: 가장자리 화소 중 이만큼은 배경색이어야 한다. 병이 위아래나 양옆에 닿는 사진은 통과한다.
_EVEN_BORDER = 0.7
#: 가장 큰 덩어리의 이 비율보다 작은 조각은 상점 로고나 수상 메달로 보고 버린다.
_SMALL_PART = 0.22
_BACKGROUND_SHARE = (0.05, 0.97)
#: 잘린 자리의 안쪽이 배경과 이만큼도 다르지 않으면 병의 윤곽이 아니다. 그런 자리가 이 비율을
#: 넘으면 흰 병이나 흰 라벨을 배경으로 보고 파먹은 것이다. 실제 상품 사진 이백여 장으로 정했다.
_CLEAR_EDGE = 32
_FAINT_SHARE = 0.1
#: 병은 좌우가 같고 가운데가 차 있다. 그렇지 않은 줄이 이 비율을 넘으면 배경색과 같은 라벨이나
#: 투명한 유리로 배경이 새어 든 것이다. 실제 상품 사진 559장으로 정했다.
_BROKEN_ROWS = 0.03


def remove_plain_background(image: Image.Image) -> Image.Image | None:
    """배경을 투명하게 만든 같은 크기의 RGBA 이미지. 깨끗하게 오릴 수 없으면 None."""
    rgb = image.convert("RGB")
    small = rgb.copy()
    small.thumbnail((_WORK_PX, _WORK_PX), Image.Resampling.BOX)
    color, evenness = _border_color(small)
    if evenness < _EVEN_BORDER:
        return None
    outside = _outside(small, color)
    low, high = _BACKGROUND_SHARE
    if not low <= sum(outside) / len(outside) <= high:
        return None
    parts = _large_parts(outside, small.width)
    solid = _mask(parts, small.size)
    if _faint_share(small, outside, solid, color) > _FAINT_SHARE:
        return None
    if _broken_rows(outside, parts[0], small.width) > _BROKEN_ROWS:
        return None
    return _refine(rgb, solid.filter(ImageFilter.MedianFilter(3)), color)


def drop_small_parts(image: Image.Image) -> Image.Image:
    """이미 배경이 투명한 이미지에서 떨어져 있는 작은 조각만 지운다."""
    alpha = image.getchannel("A")
    small = alpha.copy()
    small.thumbnail((_WORK_PX, _WORK_PX), Image.Resampling.BOX)
    empty = bytearray(value < 24 for value in small.tobytes())
    if all(empty):
        return image
    kept = _mask(_large_parts(empty, small.width), small.size).filter(ImageFilter.MaxFilter(5))
    result = image.copy()
    result.putalpha(ImageChops.darker(alpha, kept.resize(image.size, Image.Resampling.BILINEAR)))
    return result


def _border_color(image: Image.Image) -> tuple[Color, float]:
    """네 변 중 가장 고른 변의 색과, 전체 가장자리에서 그 색이 차지하는 비율."""
    width, height = image.size
    data = image.tobytes()

    def pixels(xs: Iterable[int], ys: Iterable[int]) -> list[Color]:
        starts = [(y * width + x) * 3 for y in ys for x in xs]
        return [(data[i], data[i + 1], data[i + 2]) for i in starts]

    def near(pixel: Color, color: Color) -> bool:
        return max(abs(a - b) for a, b in zip(pixel, color, strict=True)) <= _SAME_COLOR

    sides = [
        pixels(range(width), range(min(2, height))),
        pixels(range(width), range(max(0, height - 2), height)),
        pixels(range(min(2, width)), range(height)),
        pixels(range(max(0, width - 2), width), range(height)),
    ]
    middles = [sorted(side, key=sum)[len(side) // 2] for side in sides]
    color = max(
        zip(sides, middles, strict=True),
        key=lambda pair: sum(near(p, pair[1]) for p in pair[0]) / len(pair[0]),
    )[1]
    border = [pixel for side in sides for pixel in side]
    return color, sum(near(pixel, color) for pixel in border) / len(border)


def _difference(image: Image.Image, color: Color) -> Image.Image:
    red, green, blue = ImageChops.difference(image, Image.new("RGB", image.size, color)).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _spread(
    marked: bytearray, start: Iterable[int], width: int, joins: Callable[[int, int], bool]
) -> list[int]:
    """`start` 에서 상하좌우로 이어지는 화소를 표시하고, 새로 표시한 것을 돌려준다."""
    total = len(marked)
    stack = list(start)
    added: list[int] = []
    while stack:
        here = stack.pop()
        column = here % width
        for there, exists in (
            (here - 1, column > 0),
            (here + 1, column < width - 1),
            (here - width, here >= width),
            (here + width, here < total - width),
        ):
            if exists and not marked[there] and joins(here, there):
                marked[there] = 1
                added.append(there)
                stack.append(there)
    return added


def _outside(image: Image.Image, color: Color) -> bytearray:
    """가장자리와 이어진 배경. 술 아래쪽의 옅은 그림자와 반사도 함께 넣는다."""
    width, height = image.size
    total = width * height
    distance = _difference(image, color).tobytes()
    edge = {*range(width), *range(total - width, total)}
    edge |= {*range(0, total, width), *range(width - 1, total, width)}
    seeds = [i for i in edge if distance[i] <= _SAME_COLOR]
    outside = bytearray(total)
    for i in seeds:
        outside[i] = 1
    _spread(outside, seeds, width, lambda _, there: distance[there] <= _SAME_COLOR)

    first, last = outside.find(0), outside.rfind(0)
    if first < 0:
        return outside
    top, bottom = first // width, last // width
    floor = (bottom - (bottom - top) // 6) * width
    red, green, blue = image.split()
    saturation = ImageChops.subtract(
        ImageChops.lighter(ImageChops.lighter(red, green), blue),
        ImageChops.darker(ImageChops.darker(red, green), blue),
    ).tobytes()
    light = image.convert("L").tobytes()

    def is_shadow(here: int, there: int) -> bool:
        # 그림자는 색이 없고 이웃과 천천히 이어진다. 병의 윤곽은 급하게 바뀐다.
        return (
            there >= floor
            and distance[there] <= 90
            and saturation[there] <= 14
            and abs(light[there] - light[here]) <= 5
        )

    _spread(outside, [i for i in range(floor, total) if outside[i]], width, is_shadow)
    return outside


def _large_parts(empty: bytearray, width: int) -> list[list[int]]:
    """`empty` 가 아닌 화소의 덩어리 가운데 큰 것. 가장 큰 것이 맨 앞이다."""
    visited = bytearray(empty)
    parts: list[list[int]] = []
    start = visited.find(0)
    while start >= 0:
        visited[start] = 1
        parts.append([start, *_spread(visited, [start], width, lambda _here, _there: True)])
        start = visited.find(0, start)
    parts.sort(key=len, reverse=True)
    return [part for part in parts if len(part) >= len(parts[0]) * _SMALL_PART]


def _mask(parts: Iterable[list[int]], size: tuple[int, int]) -> Image.Image:
    kept = bytearray(size[0] * size[1])
    for part in parts:
        for i in part:
            kept[i] = 255
    return Image.frombytes("L", size, bytes(kept))


def _faint_share(image: Image.Image, outside: bytearray, parts: Image.Image, color: Color) -> float:
    """잘린 자리 가운데 배경과 거의 구별되지 않는 화소의 비율."""
    empty = Image.frombytes("L", image.size, bytes(255 if value else 0 for value in outside))
    edge = ImageChops.darker(parts, empty.filter(ImageFilter.MaxFilter(3)))
    inner = ImageChops.darker(_difference(image, color), parts).filter(ImageFilter.MaxFilter(5))
    counts = inner.histogram(edge)
    return sum(counts[:_CLEAR_EDGE]) / max(1, sum(counts))


def _broken_rows(outside: bytearray, body: list[int], width: int) -> float:
    """병의 높이에서 한쪽이 파이거나 가운데가 빈 줄과, 위로 떨어져 나간 목이 차지하는 비율."""
    kept = bytearray(len(outside))
    for i in body:
        kept[i] = 1
    top, bottom = min(body) // width, max(body) // width + 1
    rows = [kept[y * width : (y + 1) * width] for y in range(top, bottom)]
    edges = [(row.find(1), row.rfind(1)) for row in rows]
    axis = sorted(left + right for left, right in edges)[len(edges) // 2] / 2
    span = max(right - left for left, right in edges) + 1

    def near_axis(reach: float) -> slice:
        return slice(max(0, int(axis - reach * span)), int(axis + reach * span) + 1)

    middle, neck = near_axis(0.02), near_axis(0.05)
    filled = [any(row[middle]) for row in rows]
    # 페트병 바닥의 홈은 파인 것이 아니므로 가운데가 마지막으로 차 있는 줄까지만 본다.
    base = len(filled) - filled[::-1].index(True) if any(filled) else len(filled)
    broken = sum(
        abs((left + right) / 2 - axis) > 0.06 * span or (y < base and not filled[y])
        for y, (left, right) in enumerate(edges)
    )
    lost = sum(not all(outside[y * width : (y + 1) * width][neck]) for y in range(top))
    return (broken + lost) / len(rows)


def _refine(rgb: Image.Image, solid: Image.Image, color: Color) -> Image.Image:
    """축소본에서 정한 윤곽을 원래 해상도로 옮기고 경계의 배경색을 걷어낸다."""
    reach = max(3, round(rgb.width / solid.width * 1.6) * 2 + 1)
    full = solid.resize(rgb.size, Image.Resampling.BILINEAR)
    inside = full.filter(ImageFilter.MinFilter(reach)).point(lambda v: 255 if v > 250 else 0)
    around = full.filter(ImageFilter.MaxFilter(3)).point(lambda v: 255 if v > 4 else 0)
    ramp = _difference(rgb, color).point(lambda v: min(255, max(0, (v - 18) * 255 // 60)))
    alpha = ImageChops.lighter(inside, ImageChops.darker(around, ramp))
    alpha = alpha.filter(ImageFilter.GaussianBlur(0.6))
    # 경계 화소에는 배경색이 섞여 있다. 밝은 배경이면 어두운 이웃, 어두운 배경이면 밝은 이웃의
    # 색을 써서 다른 색 위에 올려도 테두리가 보이지 않게 한다.
    neighbour = rgb.filter(
        ImageFilter.MinFilter(5) if sum(color) >= 384 else ImageFilter.MaxFilter(5)
    )
    core = alpha.filter(ImageFilter.MinFilter(5)).point(lambda v: 255 if v > 250 else 0)
    result = Image.composite(rgb, neighbour, core.filter(ImageFilter.GaussianBlur(0.8)))
    result.putalpha(alpha)
    return result
