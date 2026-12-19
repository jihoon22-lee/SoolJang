import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { api, type ProductLookupResult } from "@/api/client";
import { MarketEvidence, matchedRange, productLookupQuery } from "./MarketEvidence";

const source = {
  title: "판매 원문",
  domain: "shop.example",
  url: "https://shop.example/item",
  matched_price: true,
};
const result: ProductLookupResult = {
  query: "테스트 15년 2020",
  summary: "합성 설명",
  volume_ml: 700,
  market_price_min_krw: "75000",
  market_price_max_krw: "90000",
  price_evidence: "matched",
  searched_at: "2026-12-01T03:00:00Z",
  search_status: "ok",
  used_web_search: true,
  sources: [source],
  provider: "openai",
  model: "test",
};

describe("판본과 시세 근거", () => {
  it("빈티지와 연산을 한 번씩 명시하고 이름이 길어도 판본을 남긴다", () => {
    expect(productLookupQuery("테스트", 2020, "15.00")).toBe("테스트 15년 2020");
    expect(productLookupQuery("테스트 15년 2020", 2020, "15")).toBe("테스트 15년 2020");
    expect(productLookupQuery("Sample 12 y.o.", null, "12")).toBe("Sample 12 y.o.");
    expect(productLookupQuery("테스트 115년", null, "15")).toBe("테스트 115년 15년");
    expect(productLookupQuery("가".repeat(220), 2020, "15")).toBe(`${"가".repeat(191)} 15년 2020`);
  });

  const cases: [string, Partial<ProductLookupResult>][] = [
    ["추정가", { price_evidence: "estimated" }],
    ["미확인", { price_evidence: "unavailable" }],
    ["검색 미사용", { used_web_search: false }],
    ["검색 실패", { search_status: "error" }],
    ["조회 시각 없음", { searched_at: null }],
    ["잘못된 조회 시각", { searched_at: "invalid" }],
    ["다른 규격", { volume_ml: 750 }],
    ["원문 없음", { sources: [] }],
    ["가격 불일치", { sources: [{ ...source, matched_price: false }] }],
    ["원문 경로 오류", { sources: [{ ...source, url: "about:blank" }] }],
    ["무료", { market_price_min_krw: "0" }],
    ["가격 역전", { market_price_max_krw: "50000" }],
    ["가격 하단 누락", { market_price_min_krw: null }],
    ["가격 상단 누락", { market_price_max_krw: null }],
    ["숫자가 아닌 하단", { market_price_min_krw: "NaN" }],
    ["숫자가 아닌 상단", { market_price_max_krw: "Infinity" }],
  ];
  it.each(cases)("%s이면 가격 판단을 보류한다", (_label, overrides) => {
    expect(matchedRange({ ...result, ...overrides }, 700)).toBeNull();
  });
  it("판매가와 용량이 확인된 원문만 근거로 표시하고 중복 링크와 유효하지 않은 주소를 거른다", () => {
    expect(matchedRange(result, null)).toBeNull();
    expect(matchedRange(result, 700)).toEqual({ min: 75000, max: 90000 });
    render(
      <MarketEvidence
        volumeMl={700}
        info={{
          ...result,
          search_status: "partial",
          market_price_note: "조건 확인",
          sources: [
            { ...source, matched_price: false, title: "중복" },
            source,
            {
              ...source,
              url: "https://reference.example",
              title: "",
              domain: "reference.example",
              matched_price: false,
            },
            { ...source, url: "about:blank", title: "경로 오류" },
          ],
        }}
      />,
    );
    expect(screen.getByText("일부 검색 실패")).toBeInTheDocument();
    expect(screen.getByText("700ml 확인 가격 75,000원 ~ 90,000원")).toBeInTheDocument();
    expect(screen.getByText("조건 확인")).toBeInTheDocument();
    expect(screen.getByText("가격 근거").closest("a")).toHaveAttribute("href", source.url);
    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(screen.queryByText("경로 오류")).toBeNull();
    expect(screen.getByText(/조회/)).toHaveAttribute("datetime", result.searched_at);
  });
  it("단일 판매가는 한 번만 쓰고 근거가 사라지면 판매가와 조건 설명을 함께 지운다", () => {
    const { rerender } = render(
      <MarketEvidence volumeMl={700} info={{ ...result, market_price_max_krw: "75000" }} />,
    );
    expect(screen.getByText("700ml 확인 가격 75,000원")).toBeInTheDocument();
    rerender(
      <MarketEvidence
        volumeMl={700}
        info={{
          ...result,
          search_status: "unconfigured",
          price_evidence: "estimated",
          market_price_note: "75000원",
          sources: [],
        }}
      />,
    );
    expect(screen.getByText("검색 제공자 미설정")).toBeInTheDocument();
    expect(screen.getByText("AI 추정 · 비교 제외")).toBeInTheDocument();
    expect(screen.queryByText(/75,?000/)).toBeNull();
  });
  it("구매 근거 조회와 추천 평가 철회에 같은 기준 제품을 전달한다", async () => {
    const send = vi.fn().mockImplementation(async () => Response.json({}));
    vi.stubGlobal("fetch", send);
    try {
      await api.purchaseBasis("p1");
      await api.rateRecommendation("p1", "p2", null);
      expect(send.mock.calls[0]?.[0]).toBe("/api/v1/products/p1/purchase-basis");
      expect(send.mock.calls[1]?.[0]).toBe("/api/v1/products/p1/similar/p2/feedback");
      expect(send.mock.calls[1]?.[1].method).toBe("PUT");
      expect(JSON.parse(send.mock.calls[1]?.[1].body)).toEqual({ feedback: null });
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
