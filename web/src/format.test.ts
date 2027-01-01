import { describe, expect, it } from "vitest";
import {
  categoryAccentOf,
  formatAbv,
  formatBottleStatus,
  formatCategoryPath,
  formatCount,
  formatDate,
  formatDays,
  formatMoney,
  formatPercent,
  formatPoints,
  formatRating,
  formatValueForMoney,
  formatVendorKind,
  formatVolume,
  MAX_RATING,
  NO_PRICE_LABEL,
  NO_PRICE_SHORT,
  plainDate,
  spokenDate,
  todayLocal,
} from "@/format";

it("가까운 날은 말로, 먼 날은 해까지 읽는다", () => {
  const dates = ["2026-12-31", "2026-12-30", "2026-12-03", "2025-01-09"];
  expect(dates.map((date) => spokenDate(date, "2026-12-31"))).toEqual([
    "오늘",
    "어제",
    "12월 3일",
    "2025년 1월 9일",
  ]);
  expect(spokenDate("2026-12-31", "2027-01-01")).toBe("어제");
  // "…부터"처럼 기간을 적을 때는 오늘도 날짜로 적는다.
  expect(plainDate("2027-01-01", "2027-01-01")).toBe("1월 1일");
  expect(plainDate("2026-12-31", "2027-01-01")).toBe("2026년 12월 31일");
});

it("수는 천 단위로 끊고, 모르는 수를 0이라고 적지 않는다", () => {
  expect(formatCount(1730)).toBe("1,730");
  expect(formatCount(0)).toBe("0");
  expect(formatCount(undefined)).toBe("—");
});

describe("formatMoney", () => {
  it("금액에 천 단위 구분과 원 단위를 붙인다", () => {
    expect(formatMoney("150000.00")).toBe("150,000원");
    expect(formatMoney("2433.33")).toBe("2,433원");
  });

  it("null 은 0원이 아니라 가격 정보 없음으로 표시한다", () => {
    // 무료로 받은 술과 가격을 기록하지 않은 술을 구분해야 한다.
    expect(formatMoney(null)).toBe(NO_PRICE_LABEL);
    expect(formatMoney(null)).not.toContain("0원");
  });

  it("좁은 열에서는 짧은 표기를 쓴다", () => {
    expect(formatMoney(null, { short: true })).toBe(NO_PRICE_SHORT);
  });

  it("0원은 실제 0으로 표시한다", () => {
    // 0원은 "무료로 받았다" 는 정보다. 없음과 달라야 한다.
    expect(formatMoney("0")).toBe("0원");
  });

  it("숫자로 해석할 수 없으면 없음으로 처리한다", () => {
    expect(formatMoney("알 수 없음")).toBe(NO_PRICE_LABEL);
    expect(formatMoney("")).toBe(NO_PRICE_LABEL);
  });
});

describe("formatVolume", () => {
  it("ml 과 L 을 상황에 맞게 쓴다", () => {
    expect(formatVolume(750)).toBe("750ml");
    expect(formatVolume(1000)).toBe("1L");
    expect(formatVolume(1500)).toBe("1,500ml");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatVolume(null)).toBe("—");
  });
});

describe("formatAbv", () => {
  it("불필요한 0을 제거한다", () => {
    expect(formatAbv("46.00")).toBe("46%");
    expect(formatAbv("14.50")).toBe("14.5%");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatAbv(null)).toBe("—");
    expect(formatAbv("")).toBe("—");
  });
});

describe("formatRating", () => {
  it("10점 만점을 함께 보여준다", () => {
    expect(MAX_RATING).toBe(10);
    expect(formatRating("8.5")).toBe("8.5 / 10");
    expect(formatRating(10)).toBe("10 / 10");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatRating(null)).toBe("—");
  });
});

describe("formatPoints", () => {
  it("한국어 문장에 이어 쓰는 점수로 적고, 없으면 지어내지 않는다", () => {
    expect(formatPoints("7.80")).toBe("7.8점");
    expect(formatPoints("9.0")).toBe("9점");
    expect(formatPoints(0)).toBe("0점");
    for (const missing of [null, undefined, "", "bad"]) expect(formatPoints(missing)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("비율을 백분율로 바꾼다", () => {
    expect(formatPercent("0.2000")).toBe("20%");
    expect(formatPercent("0.1425")).toBe("14.3%");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatPercent(null)).toBe("—");
  });
});

describe("formatDate", () => {
  it("구매일이 없으면 미기록임을 알린다", () => {
    // 레거시에 구매일 컬럼이 없어 임포트한 기록은 날짜를 모른다.
    expect(formatDate(null)).toBe("날짜 미기록");
    expect(formatDate("2026-03-01")).toBe("2026-03-01");
  });
});

describe("formatDays", () => {
  it("반올림해 일 단위로 보여준다", () => {
    expect(formatDays("9.40")).toBe("9일");
    expect(formatDays("9.60")).toBe("10일");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatDays(null)).toBe("—");
  });
});

describe("formatValueForMoney", () => {
  it("소수 둘째 자리까지 보여준다", () => {
    expect(formatValueForMoney("0.4250")).toBe("0.43");
    expect(formatValueForMoney("1")).toBe("1");
  });

  it("없으면 대시로 표시한다", () => {
    expect(formatValueForMoney(null)).toBe("—");
  });
});

describe("formatCategoryPath", () => {
  it("계층을 구분자로 이어 붙인다", () => {
    expect(formatCategoryPath(["양주", "위스키", "싱글몰트 위스키"])).toBe(
      "양주 › 위스키 › 싱글몰트 위스키",
    );
  });

  it("비어 있으면 주종 미지정으로 표시한다", () => {
    expect(formatCategoryPath([])).toBe("주종 미지정");
  });
});

describe("라벨 변환", () => {
  it("병 상태를 한글로 표시한다", () => {
    expect(formatBottleStatus("unopened")).toBe("미개봉");
    expect(formatBottleStatus("finished")).toBe("소진");
    expect(formatBottleStatus("gifted")).toBe("증여");
  });

  it("알 수 없는 상태는 원문을 유지한다", () => {
    expect(formatBottleStatus("mystery")).toBe("mystery");
  });

  it("구매처 종류를 한글로 표시한다", () => {
    expect(formatVendorKind("duty_free")).toBe("면세점");
    expect(formatVendorKind("bottle_shop")).toBe("주류샵");
  });
});

describe("todayLocal", () => {
  it("UTC 가 아니라 기기 시간대의 날짜를 쓴다", () => {
    // 2026-10-04 23:30 UTC 는 한국에서 10월 5일 08:30 이다. 지역 시각으로 만든 Date 는
    // 실행 환경 시간대와 상관없이 그 지역 날짜를 돌려줘야 한다.
    expect(todayLocal(new Date(2026, 9, 5, 0, 30))).toBe("2026-10-05");
    expect(todayLocal(new Date(2026, 0, 1, 23, 59))).toBe("2026-01-01");
  });
});

describe("categoryAccentOf", () => {
  it("주종 경로에 맞는 액센트 키를 반환한다", () => {
    expect(categoryAccentOf(["위스키", "싱글몰트"])).toBe("whisky");
    expect(categoryAccentOf(["와인", "레드"])).toBe("wine");
    expect(categoryAccentOf(["사케", "준마이"])).toBe("sake");
    expect(categoryAccentOf(["맥주", "IPA"])).toBe("beer");
    expect(categoryAccentOf(["전통주", "막걸리"])).toBe("traditional");
    expect(categoryAccentOf(["기타"])).toBe("spirits");
    expect(categoryAccentOf(null)).toBe("spirits");
    expect(formatAbv("bad")).toBe("—");
    expect(formatRating("bad")).toBe("—");
    expect(formatPercent("bad")).toBe("—");
    expect(formatDays("bad")).toBe("—");
    expect(formatValueForMoney("bad")).toBe("—");
    expect(formatVendorKind("mystery")).toBe("mystery");
  });
});
