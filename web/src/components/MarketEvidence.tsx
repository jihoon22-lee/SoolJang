import { ExternalLink } from "lucide-react";
import type { ProductLookupResult } from "@/api/client";
import { Badge } from "@/components/ui/primitives";
import { formatMoney, formatVolume, safeHttpUrl } from "@/format";

const STATUS = {
  disabled: "웹 검색 미사용",
  unconfigured: "검색 제공자 미설정",
  empty: "검색 결과 없음",
  error: "웹 검색 실패",
  partial: "일부 검색 실패",
  ok: "웹 검색 완료",
};

/** 판본이 제품명과 별도 필드에 저장된 경우에도 검색어 길이 안에 포함한다. */
export function productLookupQuery(
  name: string,
  vintage?: number | null,
  ageYears?: string | null,
) {
  const base = name.trim();
  const suffix: string[] = [];
  const age = Number(ageYears);
  const ageIncluded = Array.from(
    base.matchAll(/(\d+(?:\.\d+)?)\s*(?:년|y\.?\s*o\.?|years?\b)/gi),
  ).some((match) => Number(match[1]) === age);
  if (Number.isFinite(age) && age > 0 && !ageIncluded) suffix.push(`${age}년`);
  if (vintage && !base.match(/\d+/g)?.includes(String(vintage))) suffix.push(String(vintage));
  const extra = suffix.length ? ` ${suffix.join(" ")}` : "";
  return (
    Array.from(base)
      .slice(0, 200 - extra.length)
      .join("")
      .trimEnd() + extra
  );
}

/** 시세 추정과 같은 제품·규격의 출처가 확인된 가격을 구별한다. */
export function matchedRange(
  info: ProductLookupResult | null,
  volumeMl: number | null | undefined,
) {
  if (
    !info ||
    info.price_evidence !== "matched" ||
    !info.used_web_search ||
    (info.search_status !== "ok" && info.search_status !== "partial") ||
    !info.searched_at ||
    !Number.isFinite(Date.parse(info.searched_at)) ||
    !volumeMl ||
    info.volume_ml !== volumeMl ||
    !info.sources?.some((s) => s.matched_price && safeHttpUrl(s.url))
  )
    return null;
  const min = Number(info.market_price_min_krw);
  const max = Number(info.market_price_max_krw);
  if (!Number.isFinite(min) || !Number.isFinite(max) || min <= 0 || max < min) return null;
  return { min, max };
}

export function MarketEvidence({
  info,
  volumeMl,
}: {
  info: ProductLookupResult;
  volumeMl?: number | null | undefined;
}) {
  const range = matchedRange(info, volumeMl);
  const links = new Map<string, NonNullable<ProductLookupResult["sources"]>[number]>();
  for (const source of info.sources ?? []) {
    const href = safeHttpUrl(source.url);
    if (href && (!links.has(href) || source.matched_price)) links.set(href, source);
  }
  return (
    <div className="space-y-2 text-xs">
      <p className="leading-relaxed text-[var(--ink)]">{info.summary}</p>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={range ? "accent" : "warn"}>
          {range
            ? "웹 검색 근거 포함"
            : info.price_evidence === "estimated"
              ? "AI 추정 · 비교 제외"
              : "가격 근거 미확인"}
        </Badge>
        <span className="text-[var(--ink-muted)]">
          {STATUS[info.search_status] ?? "검색 상태 미확인"}
        </span>
        {info.searched_at && Number.isFinite(Date.parse(info.searched_at)) && (
          <time dateTime={info.searched_at} className="text-[var(--ink-muted)]">
            {new Date(info.searched_at).toLocaleString("ko-KR")} 조회
          </time>
        )}
      </div>
      {range ? (
        <div>
          <p className="tabular-nums font-semibold">
            {formatVolume(volumeMl)} 확인 가격 {formatMoney(range.min)}
            {range.max !== range.min ? ` ~ ${formatMoney(range.max)}` : ""}
          </p>
          {info.market_price_note && (
            <p className="text-[var(--ink-muted)]">{info.market_price_note}</p>
          )}
          <p className="text-[var(--ink-muted)]">
            구매 전 원문에서 판본·할인 조건·배송비를 다시 확인하세요.
          </p>
        </div>
      ) : (
        <p className="text-[var(--warn)]">
          같은 제품·용량의 판매가를 확인하지 못해 가격 비교에서 제외했습니다.
        </p>
      )}
      {links.size > 0 && (
        <div className="space-y-1 border-t border-[var(--border)] pt-2">
          <p className="text-[11px] font-medium text-[var(--ink-muted)]">참고 출처</p>
          <ul>
            {Array.from(links, ([href, src]) => (
              <li key={href}>
                <a
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-11 max-w-full flex-wrap items-center gap-x-2 gap-y-1 py-1.5 text-[var(--accent)] underline"
                >
                  <ExternalLink className="h-3 w-3 shrink-0" />
                  <span className="min-w-0 break-words">{src.title || src.domain || href}</span>
                  {src.domain && src.domain !== src.title && (
                    <span className="min-w-0 break-words text-[11px] text-[var(--ink-muted)]">
                      {src.domain}
                    </span>
                  )}
                  {src.matched_price && range && <Badge tone="accent">가격 근거</Badge>}
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
