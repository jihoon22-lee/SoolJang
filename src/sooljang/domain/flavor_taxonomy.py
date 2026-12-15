"""주종별 향미 태그 체계, 5축 감각 스키마, 개봉 후 음용 참고 기준.

외부 의존성이 없는 순수 도메인 정의다. 프론트엔드 향미 칩 UI 와 AI 향미 추천이 같은 기준을 공유한다.
"""

from __future__ import annotations

from dataclasses import dataclass

SENSORY_AXES: tuple[tuple[str, str], ...] = (
    ("body", "바디감"),
    ("sweetness", "당도"),
    ("acidity", "산미"),
    ("intensity", "향 강도"),
    ("finish", "피니시 길이"),
)

FLAVOR_TAXONOMY: dict[str, tuple[str, ...]] = {
    "whisky": (
        "피트/스모크",
        "셰리/건포도",
        "바닐라",
        "카라멜/토피",
        "꿀",
        "오크/우디",
        "시트러스",
        "청사과/배",
        "열대과일",
        "다크초콜릿",
        "향신료/시나몬",
        "견과류",
        "바다/짠맛",
        "플로럴",
    ),
    "wine": (
        "블랙베리",
        "체리/라즈베리",
        "자두",
        "시트러스",
        "청사과/배",
        "복숭아/살구",
        "열대과일",
        "오크/바닐라",
        "버터/브리오슈",
        "미네랄/부싯돌",
        "허브/그린",
        "후추/스파이스",
        "가죽/흙내",
        "꽃향",
    ),
    "sake": (
        "멜론",
        "배/사과",
        "바나나",
        "쌀/곡물",
        "감칠맛(우마미)",
        "꽃향",
        "시트러스",
        "크리미",
        "드라이/깔끔",
        "허브",
    ),
    "beer": (
        "시트러스/자몽",
        "열대과일/망고",
        "솔향/허브",
        "몰트/비스킷",
        "카라멜",
        "로스트/커피",
        "초콜릿",
        "바나나/정향",
        "사워/펑키",
        "크리스프",
    ),
    "traditional": (
        "누룩/곡물",
        "배/사과",
        "복숭아/자두",
        "꿀/조청",
        "꽃향",
        "송엽/허브",
        "산미/요거트",
        "고소한 견과",
        "깔끔/드라이",
    ),
    "spirits": (
        "주니퍼/솔향",
        "시트러스",
        "허브/보태니컬",
        "바닐라/카라멜",
        "아가베/어시",
        "열대과일/당밀",
        "건과일/오크",
        "스파이스",
        "플로럴",
        "스모키",
    ),
}

DEFAULT_FLAVOR_GROUP = "whisky"


@dataclass(frozen=True, slots=True)
class ShelfLifeAdvice:
    """개봉 후 음용 참고 수준 (강제 기한이 아닌 풍미 변화 참고 안내)."""

    level: str  # "fresh" | "watch" | "drink_soon"
    label: str
    reference_days: int | None


def resolve_flavor_group(category_path: tuple[str, ...] | list[str]) -> str:
    """카테고리 경로에서 대표 향미 그룹 키를 결정한다."""
    joined = " ".join(category_path).lower()
    if any(k in joined for k in ("위스키", "whisky", "whiskey", "버번", "싱글몰트", "스카치")):
        return "whisky"
    if any(k in joined for k in ("와인", "wine", "포트", "셰리", "샴페인", "스파클링")):
        return "wine"
    if any(k in joined for k in ("사케", "sake", "니혼슈", "청주")):
        return "sake"
    if any(k in joined for k in ("맥주", "beer", "에일", "라거", "스타우트", "ipa")):
        return "beer"
    if any(k in joined for k in ("전통주", "막걸리", "탁주", "약주", "증류식 소주")):
        return "traditional"
    tokens = {part.strip().lower() for part in category_path}
    if any(
        k in joined for k in ("데낄라", "메즈칼", "보드카", "브랜디", "리큐르", "백주", "증류주")
    ) or bool(tokens & {"진", "럼", "gin", "rum"}):
        return "spirits"
    return DEFAULT_FLAVOR_GROUP


def opened_shelf_life_advice(
    *,
    category_path: tuple[str, ...] | list[str],
    days_open: int | None,
    remaining_ratio: float | None = None,
    abv: float | None = None,
) -> ShelfLifeAdvice | None:
    """개봉 경과일과 잔량 비율로 주종별 풍미 변화 참고 배지를 계산한다."""
    if days_open is None or days_open < 0:
        return None
    group = resolve_flavor_group(category_path)
    joined = " ".join(category_path).lower()

    # 전통주 > 증류주(안동소주·화요 등) 또는 25도 이상 고도수는 장기 보관 증류주로 분류한다.
    is_distilled_traditional = group == "traditional" and (
        any(k in joined for k in ("증류주", "증류식", "소주", "리큐르"))
        or (abv is not None and abv >= 25.0)
    )

    # 주정강화 와인은 일반 와인보다 오래 간다.
    if group == "wine" and any(k in joined for k in ("포트", "셰리", "마데이라", "주정강화")):
        if days_open >= 30:
            return ShelfLifeAdvice("watch", f"개봉 {days_open}일 · 풍미 변화 참고", 30)
        return ShelfLifeAdvice("fresh", f"개봉 {days_open}일", 30)

    thresholds: dict[str, tuple[int, int]] = {
        "wine": (3, 7),
        "beer": (1, 3),
        "sake": (14, 30),
        "traditional": (7, 21),
    }
    if group in thresholds and not is_distilled_traditional:
        watch_days, soon_days = thresholds[group]
        if days_open >= soon_days:
            return ShelfLifeAdvice("drink_soon", f"개봉 {days_open}일 · 빠른 음용 권장", soon_days)
        if days_open >= watch_days:
            return ShelfLifeAdvice("watch", f"개봉 {days_open}일 · 풍미 변화 참고", watch_days)
        return ShelfLifeAdvice("fresh", f"개봉 {days_open}일", soon_days)

    # 고도수 증류주(위스키·스피릿·증류식 전통주): 저잔량(25% 이하) + 장기 개봉 시 산화 참고
    if remaining_ratio is not None and remaining_ratio <= 0.25 and days_open >= 180:
        return ShelfLifeAdvice("watch", f"개봉 {days_open}일 · 저잔량 산화 참고", 180)
    return ShelfLifeAdvice("fresh", f"개봉 {days_open}일", None)
