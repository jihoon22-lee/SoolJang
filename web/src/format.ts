/**
 * 값 표시 형식 (v2.0).
 *
 * - 금액 `null` 은 미기록("가격 미기록" / "—"), `0` 은 무료/선물("0원").
 * - 평점은 10점 체계(`0..10`, 시음 평균은 소수 첫째 자리까지).
 */

export type Money = string | number | null | undefined;

export const NO_PRICE_LABEL = "가격 미기록";
export const NO_PRICE_SHORT = "—";
export const MAX_RATING = 10;

export function formatMoney(value: Money, options?: { short?: boolean }): string {
  if (value === null || value === undefined || value === "") {
    return options?.short ? NO_PRICE_SHORT : NO_PRICE_LABEL;
  }
  const amount = Number(value);
  if (Number.isNaN(amount)) {
    return options?.short ? NO_PRICE_SHORT : NO_PRICE_LABEL;
  }
  return `${amount.toLocaleString("ko-KR", { maximumFractionDigits: 0 })}원`;
}

export function formatVolume(volumeMl: number | null | undefined): string {
  if (volumeMl === null || volumeMl === undefined) return "—";
  if (volumeMl >= 1000 && volumeMl % 1000 === 0) return `${volumeMl / 1000}L`;
  return `${volumeMl.toLocaleString("ko-KR")}ml`;
}

export function formatAbv(abv: string | number | null | undefined): string {
  if (abv === null || abv === undefined || abv === "") return "—";
  const value = Number(abv);
  return Number.isNaN(value) ? "—" : `${trimZeros(value)}%`;
}

export function formatRating(rating: string | number | null | undefined): string {
  if (rating === null || rating === undefined || rating === "") return "—";
  const value = Number(rating);
  return Number.isNaN(value) ? "—" : `${trimZeros(value)} / ${MAX_RATING}`;
}

export function formatPercent(ratio: string | number | null | undefined): string {
  if (ratio === null || ratio === undefined || ratio === "") return "—";
  const value = Number(ratio);
  return Number.isNaN(value) ? "—" : `${Math.round(value * 1000) / 10}%`;
}

export function todayLocal(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

export function formatDate(date: string | null | undefined): string {
  if (!date) return "날짜 미기록";
  return date;
}

export function formatDays(days: string | number | null | undefined): string {
  if (days === null || days === undefined || days === "") return "—";
  const value = Number(days);
  return Number.isNaN(value) ? "—" : `${Math.round(value).toLocaleString("ko-KR")}일`;
}

export function formatValueForMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  return Number.isNaN(num) ? "—" : num.toLocaleString("ko-KR", { maximumFractionDigits: 2 });
}

export function formatCategoryPath(path: string[] | null | undefined): string {
  return !path || path.length === 0 ? "주종 미지정" : path.join(" › ");
}

export function safeHttpUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed || trimmed.length > 2000) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

function trimZeros(value: number): string {
  return String(Number(value.toFixed(2)));
}

const BOTTLE_STATUS_LABELS: Record<string, string> = {
  unopened: "미개봉",
  open: "개봉",
  finished: "소진",
  gifted: "증여",
  sold: "판매",
};

export function formatBottleStatus(status: string): string {
  return BOTTLE_STATUS_LABELS[status] ?? status;
}

const VENDOR_KIND_LABELS: Record<string, string> = {
  mart: "마트",
  online: "온라인",
  duty_free: "면세점",
  bottle_shop: "주류샵",
  bar: "바",
  brewery: "양조장",
  event: "행사",
  gift: "선물",
  other: "기타",
};

export function formatVendorKind(kind: string): string {
  return VENDOR_KIND_LABELS[kind] ?? kind;
}

export type CategoryAccentKey = "whisky" | "wine" | "sake" | "beer" | "traditional" | "spirits";

export function categoryAccentOf(path: string[] | null | undefined): CategoryAccentKey {
  const joined = (path ?? []).join(" ").toLowerCase();
  if (joined.includes("위스키") || joined.includes("whisky") || joined.includes("버번")) {
    return "whisky";
  }
  if (joined.includes("와인") || joined.includes("wine") || joined.includes("샴페인")) {
    return "wine";
  }
  if (joined.includes("사케") || joined.includes("청주") || joined.includes("sake")) {
    return "sake";
  }
  if (joined.includes("맥주") || joined.includes("beer") || joined.includes("에일")) {
    return "beer";
  }
  if (
    joined.includes("전통주") ||
    joined.includes("막걸리") ||
    joined.includes("소주") ||
    joined.includes("탁주")
  ) {
    return "traditional";
  }
  return "spirits";
}
