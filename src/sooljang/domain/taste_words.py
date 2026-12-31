"""적어 둔 글에서 맛 표현을 찾는다. 외부 의존성과 외부 전송이 없는 순수 함수다.

낱말 표 하나를 두 곳에서 쓴다. 인사이트는 글·태그·감각 점수를 같은 이름으로 세고,
시음 기록은 적은 말에 맞는 향미 태그를 제안한다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache, lru_cache
from typing import Any, Literal

Level = Literal["high", "mid", "low"]


@dataclass(frozen=True, slots=True)
class TasteTerm:
    """같은 맛을 가리키는 낱말 묶음."""

    #: 묶어서 부르는 이름. 비어 있으면 태그 제안에만 쓴다(맛이 아니라 재료·숙성통을 가리키는 말).
    name: str
    words: tuple[str, ...]
    tags: tuple[str, ...] = ()
    #: 낱말을 품고 있지만 맛이 아닌 말.
    but: tuple[str, ...] = ()
    #: 낱말 자체에 세기가 담겨 있을 때.
    level: Level | None = None


TASTE_TERMS: tuple[TasteTerm, ...] = (
    TasteTerm(
        "단맛",
        ("단맛", "단 맛", "달달", "달큰", "달큼", "달콤", "달짝", "달착", "당도", "잔당")
        + ("달고", "달다", "달지", "달게", "달면", "달았"),
        but=("달지나", "달고나", "매달", "일단 맛", "식당도", "해당도"),
    ),
    TasteTerm(
        "산미",
        ("산미", "산도", "새콤", "상큼", "신맛", "신 맛"),
        ("산미/요거트",),
        but=("탄산도", "마신맛", "마신 맛"),
    ),
    TasteTerm("산미", ("시큼", "사워"), ("사워/펑키", "산미/요거트")),
    TasteTerm("쓴맛", ("쓴맛", "쓴 맛", "씁쓸", "씁쓰", "쌉싸", "쌉쌀", "쓰게", "쓰고")),
    TasteTerm("알코올", ("알코올", "알콜", "부즈", "타격감")),
    TasteTerm("탄산", ("탄산", "톡쏘", "톡 쏘"), but=("탄산수", "무탄산")),
    TasteTerm("탄산", ("청량", "크리스프"), ("크리스프",), but=("청량리",)),
    TasteTerm("탄닌", ("탄닌", "타닌", "떫")),
    TasteTerm("바디", ("바디",)),
    TasteTerm("바디", ("묵직", "무거운", "무겁"), level="high"),
    # "가볍게 한 잔"처럼 마시는 모양을 꾸미는 말은 맛이 아니다.
    TasteTerm("바디", ("가볍", "가벼", "묽"), but=("가볍게",), level="low"),
    TasteTerm("부드러움", ("부드러", "부드럽")),
    TasteTerm("부드러움", ("크리미",), ("크리미",)),
    TasteTerm("여운", ("피니시", "피니쉬", "여운", "잔향")),
    TasteTerm("여운", ("긴 피니시", "긴 피니쉬", "긴 여운", "긴 잔향"), level="high"),
    TasteTerm(
        "깔끔함",
        ("깔끔", "드라이", "담백"),
        ("드라이/깔끔", "깔끔/드라이"),
        but=("드라이호핑", "드라이 호핑"),
    ),
    TasteTerm(
        "짠맛",
        ("짠맛", "짠 맛", "짠내", "짠 향", "짠 냄새", "짭짤", "짭쪼", "바다 향", "바다향"),
        ("바다/짠맛",),
    ),
    TasteTerm("감칠맛", ("감칠맛", "우마미"), ("감칠맛(우마미)",)),
    TasteTerm(
        "향신료",
        ("스파이시", "스파이스", "향신료", "후추", "시나몬", "계피", "맵싸", "알싸"),
        ("향신료/시나몬", "후추/스파이스", "스파이스"),
    ),
    TasteTerm("향신료", ("정향",), ("향신료/시나몬", "후추/스파이스", "스파이스", "바나나/정향")),
    TasteTerm("꿀", ("꿀", "조청"), ("꿀", "꿀/조청"), but=("꿀꺽", "꿀떡")),
    TasteTerm(
        "말린 과일",
        ("건포도", "건과일", "건자두", "건살구", "말린 과일", "말린과일", "말린 자두", "말린 살구")
        + ("무화과", "대추"),
        ("셰리/건포도", "건과일/오크"),
    ),
    TasteTerm("", ("셰리", "쉐리"), ("셰리/건포도",)),
    TasteTerm(
        "열대과일",
        ("열대과일", "열대 과일", "파인애플", "망고", "코코넛", "패션프루트"),
        ("열대과일", "열대과일/망고", "열대과일/당밀"),
    ),
    TasteTerm("열대과일", ("멜론",), ("멜론", "열대과일", "열대과일/망고", "열대과일/당밀")),
    TasteTerm("열대과일", ("바나나",), ("바나나", "바나나/정향", "열대과일", "열대과일/당밀")),
    TasteTerm(
        "감귤",
        ("시트러스", "레몬", "오렌지", "자몽", "라임", "감귤", "유자"),
        ("시트러스", "시트러스/자몽"),
        but=("오렌지 와인", "오렌지와인", "프라임", "라임스톤", "보유자", "소유자"),
    ),
    TasteTerm(
        "사과·배",
        ("사과", "서양배", " 배향", " 배 향", " 배맛", " 배 맛"),
        ("청사과/배", "배/사과"),
        but=(" 배 맛있",),
    ),
    TasteTerm(
        "복숭아·살구",
        ("복숭아", "살구", "매실"),
        ("복숭아/살구", "복숭아/자두"),
        but=("건살구", "말린 살구"),
    ),
    TasteTerm("복숭아·살구", ("자두",), ("자두", "복숭아/자두"), but=("건자두", "말린 자두")),
    TasteTerm(
        "베리",
        ("블랙베리", "블루베리", "커런트", "복분자", "검은 과실", "검은 과일"),
        ("블랙베리",),
    ),
    TasteTerm("베리", ("딸기", "체리", "라즈베리", "붉은 과실", "붉은 과일"), ("체리/라즈베리",)),
    TasteTerm(
        "포도",
        ("포도",),
        but=("건포도", "포도주", "포도밭", "포도로", "포도가", "포도를", "포도 품종", "포도품종"),
    ),
    TasteTerm(
        "꽃",
        ("꽃", "플로럴", "화사", "장미"),
        ("플로럴", "꽃향"),
        but=("불꽃", "눈꽃", "꽃등심", "꽃게"),
    ),
    TasteTerm(
        "견과",
        ("견과", "너티", "아몬드", "땅콩", "호두", "헤이즐넛", "밤맛", "밤 맛"),
        ("견과류", "고소한 견과"),
        but=("밤 맛있",),
    ),
    TasteTerm("바닐라·카라멜", ("바닐라",), ("바닐라", "오크/바닐라", "바닐라/카라멜")),
    TasteTerm(
        "바닐라·카라멜",
        ("카라멜", "캐러멜", "토피", "버터스카치"),
        ("카라멜/토피", "카라멜", "바닐라/카라멜"),
    ),
    TasteTerm(
        "오크",
        ("오크", "우디", "나무 향", "나무향", "나무 맛", "나무맛"),
        ("오크/우디", "오크/바닐라", "건과일/오크"),
        but=("오크통", "오크숙성", "오크 숙성"),
    ),
    TasteTerm("초콜릿·커피", ("초콜릿", "초코", "카카오"), ("다크초콜릿", "초콜릿")),
    TasteTerm("초콜릿·커피", ("커피", "로스트", "로스팅", "에스프레소"), ("로스트/커피",)),
    TasteTerm(
        "피트·훈연",
        ("피트", "스모크", "스모키", "훈제", "훈연", "담배", "시가 향", "시가향"),
        ("피트/스모크", "스모키"),
        but=("논피트", "논 피트", "언피트"),
    ),
    TasteTerm("가죽·흙", ("가죽", "흙"), ("가죽/흙내", "아가베/어시")),
    TasteTerm(
        "풀·허브",
        ("풀 냄새", "풀냄새", "풀 향", "풀향", "풀 맛", "풀맛", "풀 내음", "풀내음")
        + ("허브", "약초", "약재", "민트"),
        ("허브/그린", "허브", "솔향/허브", "송엽/허브", "허브/보태니컬"),
    ),
    TasteTerm(
        "풀·허브",
        ("솔향", "솔 향", "솔잎", "송진", "송엽"),
        ("솔향/허브", "송엽/허브", "주니퍼/솔향"),
    ),
    TasteTerm("홉", ("홉",)),
    TasteTerm(
        "고소함",
        ("고소", "구수", "비스킷", "곡물", "맥아", "몰트 향", "몰트향", "몰트 맛", "몰트맛"),
        ("몰트/비스킷", "쌀/곡물"),
        but=("싱글몰트", "싱글 몰트"),
    ),
    TasteTerm("고소함", ("쌀 향", "쌀향", "쌀 맛", "쌀맛"), ("쌀/곡물", "누룩/곡물")),
    TasteTerm("누룩", ("누룩",), ("누룩/곡물",)),
    TasteTerm("요거트", ("요거트", "요구르트"), ("산미/요거트",)),
    TasteTerm(
        "버터·빵",
        ("버터", "브리오슈", "빵 향", "빵향", "빵 냄새"),
        ("버터/브리오슈",),
        but=("버터스카치",),
    ),
    TasteTerm("미네랄", ("미네랄", "부싯돌"), ("미네랄/부싯돌",)),
    TasteTerm("쿰쿰함", ("쿰쿰", "펑키"), ("사워/펑키",)),
    TasteTerm("", ("주니퍼", "노간주"), ("주니퍼/솔향",)),
    TasteTerm("", ("보태니컬",), ("허브/보태니컬",)),
    TasteTerm("", ("아가베",), ("아가베/어시",)),
    TasteTerm("", ("당밀", "흑설탕"), ("열대과일/당밀",)),
)

#: 세기에 따라 뜻이 갈리는 맛의 이름 (뚜렷할 때, 약할 때).
_BY_LEVEL: dict[str, tuple[str, str]] = {
    "단맛": ("단맛", "약한 단맛"),
    "산미": ("산미", "약한 산미"),
    "쓴맛": ("쓴맛", "약한 쓴맛"),
    "알코올": ("알코올 느낌", "약한 알코올 느낌"),
    "탄산": ("탄산", "약한 탄산"),
    "탄닌": ("탄닌", "약한 탄닌"),
    "바디": ("묵직함", "가벼움"),
    "여운": ("긴 여운", "짧은 여운"),
}
#: 세기를 적지 않으면 어느 쪽인지 알 수 없는 맛.
_NEEDS_LEVEL = frozenset({"바디", "여운"})

#: 5점 감각 점수를 같은 이름으로 옮긴다. 향 강도는 어떤 향인지 말하지 않으므로 뺀다.
_AXIS_NAMES = {"body": "바디", "sweetness": "단맛", "acidity": "산미", "finish": "여운"}

# 한 문장에 여러 맛이 이어질 때 다른 맛의 세기를 끌어오지 않도록 끊는 자리.
# "피니시에 은은한 바닐라"의 은은함은 바닐라의 것이다.
_BREAK = re.compile(
    r"[.,!?\n;/()~]|지만|으나|면서도?|[인는은]데|며|함께|고(?=\s)|나(?=\s)|(?<=[가-힣])[와과](?=\s)"
    r"|에(?:서|는|도|선)?(?=\s)"
)
# "전체적으로", "종류별로", "넘길 때"처럼 다른 낱말에 든 글자는 세기가 아니다.
_LOW = re.compile(
    r"은은|은근|약간|살짝|조금(?! ?더)|좀 ?(?:약|덜)|미약|미세|미량|덜|옅|연한|연하|슬쩍|살며시"
    r"|약(?:하|한|했|함)|낮(?!에|술)|그다지|거의|떨어지|짧"
    r"|(?<![가-힣])(?:적(?:고|은|었|어|으|게)|별로)"
    r"|(?:강하|과하|심하|진하|높|많|크|세)지(?:는|도)? ?않"
)
_HIGH = re.compile(
    r"강하(?!지)|강한|강렬|강력|강했|강함|진하(?!지)|진한|상당|꽤|제법|굉장|매우|아주|정말|훨씬"
    r"|확연|확실|확 |뚜렷|두드러|풍부|가득|듬뿍|지배|(?<!도)메인|많(?!지)|높(?!지)|세고|세게|센 "
    r"|(?<![가-힣])길"
)
# "강하지 않다"는 약하다는 말이고, "단맛보다는 산미"는 단맛이 아니라는 말이다.
# "끝없이 이어진다"는 없다는 말이 아니다.
_NONE = re.compile(
    r"전혀|없(?!이 )|^[^.,]{0,4}(?<![끝한])없이|^[^.,]{0,5}보(?:단|다는)|^(?:는|도)? ?않"
    r"|^[^.,뿐]{0,4}아니(?:고|라|다|며)"
    r"|(?:안|못) (?:느[껴꼈끼낀낌]|나[는고며]|난다|났|보이|보여|찾)"
    r"|(?<!강하)(?<!과하)(?<!심하)(?<!진하)(?<!높)(?<!많)(?<!크)(?<!세)지(?:는|도)? ?않"
)
_ALMOST = re.compile(r"(?<![가-힣])별로|크게|그다지|거의|그렇게|생각보다")
_NOT = re.compile(r"(?<![가-힣])안 $")
# 재료나 기대를 적은 말은 맛본 것이 아니다.
_NOT_TASTED = re.compile(
    r"[^.,]{0,7}(?:들어(?:가|간|갔|감)|첨가|로 (?:만|빚)|사용|넣(?!은 (?:듯|것 같))|함유|기대)"
)

# 태그를 제안할 때 거르는, 그 맛이 없었다는 말. 화면에서도 쓰므로 뒤돌아보는 문법은 쓰지 않는다.
_DENIED = (
    r"(?:[^.,!?\n]{0,5}(?:전혀|(?:거의 )?없(?!이)|(?:느껴지|나|보이)지(?:는|도)? ?않"
    r"|(?:안|못) (?:느|나[는고며]|난|났))|[^.,!?\n]{0,3} 없이)"
)

_RANK: dict[Level, int] = {"high": 3, "low": 2, "mid": 1}
_BEFORE, _AFTER = 16, 18
_QUOTE = 60


@dataclass(frozen=True, slots=True)
class TasteHit:
    """찾은 맛 하나. 인용구는 적은 문장 그대로다."""

    level: Level
    quote: str = ""


def _pattern(terms: Sequence[TasteTerm], denied: str = "(?!)") -> str:
    """첫 묶음이 잡히면 맛을 가리키는 말이다. 맛이 아닌 말을 먼저 대 보아 그 안에서 찾지 않는다."""
    but = "|".join(word for term in terms for word in term.but) or "(?!)"
    words = "|".join(word for term in terms for word in term.words)
    return f"(?:{but})|(?:{words}){denied}|({words})"


@cache
def _patterns() -> tuple[tuple[TasteTerm, re.Pattern[str]], ...]:
    return tuple((term, re.compile(_pattern([term]))) for term in TASTE_TERMS if term.name)


def _clause(text: str, start: int, end: int) -> tuple[str, str]:
    """낱말 앞뒤에서 같은 마디에 있는 부분."""
    head, tail = max(0, start - _BEFORE), min(len(text), end + _AFTER)
    for mark in _BREAK.finditer(text, head, tail):
        if mark.end() <= start:
            head = mark.end()
        elif mark.end() >= end:  # "달지만", "달고"처럼 낱말 안에서 마디가 끝나기도 한다.
            tail = mark.end()
            break
    return text[head:start], text[end:tail]


def _strength(before: str, after: str) -> Level | None:
    """낱말에서 가장 가까운 꾸밈말로 세기를 정한다. 없다고 적었으면 ``None``."""
    if _NONE.search(after) or _NOT.search(before):
        return "low" if _ALMOST.search(before + after) else None
    near: list[tuple[int, Level]] = []
    marks: tuple[tuple[re.Pattern[str], Level], ...] = ((_LOW, "low"), (_HIGH, "high"))
    for pattern, level in marks:
        for match in pattern.finditer(before):
            near.append((len(before) - match.end(), level))
        if match := pattern.search(after):
            # 우리말 서술어는 뒤에 오므로 조사 길이만큼 뒤쪽을 가깝게 본다.
            near.append((match.start() - 2, level))
    return min(near)[1] if near else "mid"


def _quote(text: str, start: int, end: int) -> str:
    """낱말이 든 문장. 길면 낱말 둘레만 남긴다."""
    head = max(text.rfind(mark, 0, start) for mark in ".!?\n") + 1
    tail = min((at for mark in ".!?\n" if (at := text.find(mark, end)) >= 0), default=len(text))
    first = max(head, start - _QUOTE // 3) if tail - head > _QUOTE else head
    last = min(tail, first + _QUOTE)
    piece = text[first:last].strip()
    return f"{'…' if first > head else ''}{piece}{'…' if last < tail else ''}"


@lru_cache(maxsize=16_384)
def find_taste_words(text: str) -> Mapping[str, TasteHit]:
    """글에서 찾은 맛과 세기. 같은 맛을 여러 번 적었으면 세기를 밝힌 쪽을 남긴다.

    적어 둔 글은 거의 바뀌지 않아 한 번 읽은 결과를 메모리에 두고 다시 쓴다. 글이 이 수를 넘으면
    볼 때마다 처음부터 읽게 되므로 넉넉히 잡는다(한 건에 약 1.5KB).
    """
    # 글머리에서도 앞이 빈 낱말(" 배향")을 찾도록 한 칸 띄운다.
    padded = f" {text}"
    found: list[dict[str, TasteHit]] = []
    for term, pattern in _patterns():
        if not any(word in padded for word in term.words):
            continue  # 정규식보다 훨씬 빠른 확인으로 대부분의 묶음을 거른다.
        for match in pattern.finditer(padded):
            if match.group(1) is None:
                continue
            start, end = match.span(1)
            before, after = _clause(padded, start, end)
            level = None if _NOT_TASTED.match(after) else _strength(before, after)
            if level is None:
                continue
            if term.level:
                # 낱말이 이미 세기를 말한다. "살짝 묵직"은 어느 쪽으로도 세지 않는다.
                level = "mid" if level == "low" else term.level
            found.append({term.name: TasteHit(level, _quote(padded, start, end))})
    return merge_tastes(found)


@cache
def _names_by_tag() -> dict[str, tuple[str, ...]]:
    names: dict[str, dict[str, None]] = {}
    for term in TASTE_TERMS:
        for tag in term.tags:
            if term.name:
                names.setdefault(tag, {})[term.name] = None
    return {tag: tuple(found) for tag, found in names.items()}


def tastes_of_tags(tags: Iterable[str]) -> dict[str, TasteHit]:
    """고른 향미 태그를 같은 이름의 맛으로 옮긴다. 직접 적은 태그는 글처럼 읽는다."""
    found: list[Mapping[str, TasteHit]] = []
    for tag in tags:
        names = _names_by_tag().get(tag)
        found.append(
            {name: TasteHit("mid") for name in names}
            if names is not None
            else {name: TasteHit(hit.level) for name, hit in find_taste_words(tag).items()}
        )
    return merge_tastes(found)


def tastes_of_axes(axes: Mapping[str, Any] | None) -> dict[str, TasteHit]:
    """1~5점 감각 점수를 세기로 옮긴다. 3점은 어느 쪽도 아니다."""
    found = {}
    for axis, name in _AXIS_NAMES.items():
        value = (axes or {}).get(axis)
        if type(value) is int and 1 <= value <= 5 and value != 3:
            found[name] = TasteHit("high" if value > 3 else "low")
    return found


def merge_tastes(parts: Iterable[Mapping[str, TasteHit]]) -> dict[str, TasteHit]:
    """여러 기록에서 찾은 맛을 한 술의 맛으로 모은다. 세기가 같으면 인용구가 있는 쪽이다."""
    merged: dict[str, TasteHit] = {}
    for part in parts:
        for name, hit in part.items():
            best = merged.get(name)
            if best is None or (_RANK[hit.level], bool(hit.quote)) > (
                _RANK[best.level],
                bool(best.quote),
            ):
                merged[name] = hit
    return merged


def taste_labels(tastes: Mapping[str, TasteHit]) -> dict[str, str]:
    """사람이 읽는 맛 이름과 인용구. 세기에 따라 뜻이 갈리는 맛은 이름을 나눈다."""
    labels = {}
    for name, hit in tastes.items():
        if name in _NEEDS_LEVEL and hit.level == "mid":
            continue
        clear, weak = _BY_LEVEL.get(name, (name, name))
        labels[weak if hit.level == "low" else clear] = hit.quote
    return labels


@cache
def tag_patterns() -> dict[str, str]:
    """향미 태그마다 글에서 찾을 말의 정규식. 화면이 적은 말에 맞는 태그를 제안할 때 쓴다."""
    terms: dict[str, list[TasteTerm]] = {}
    for term in TASTE_TERMS:
        for tag in term.tags:
            terms.setdefault(tag, []).append(term)
    return {tag: _pattern(found, _DENIED) for tag, found in terms.items()}
