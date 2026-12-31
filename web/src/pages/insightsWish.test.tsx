import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, type WishlistItem } from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { InsightsWishPage } from "./InsightsWishPage";

const sample = {
  id: "w1",
  name: "새 표본",
  currency: "KRW",
  volume_ml: 750,
  target_price: "94000",
  vintage: 2024,
  abv: "43",
  reference_urls: [],
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
} satisfies WishlistItem;
function show(route = "/insights") {
  const qc = createQueryClient();
  qc.setDefaultOptions({
    queries: { retry: false, staleTime: 30000 },
    mutations: { retry: false, networkMode: "always" },
  });
  const tree = render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>
        <ToastProvider>
          <Routes>
            <Route path="/insights" element={<InsightsWishPage onPourBottle={vi.fn()} />} />
            <Route path="/cellar/:productId" element={<p>기존 제품 보기</p>} />
          </Routes>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...tree, qc };
}
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
async function beginConversion(item: WishlistItem = sample) {
  vi.mocked(api.listWishlist).mockResolvedValue([item]);
  const view = show("/insights?tab=wishlist");
  fireEvent.click(await screen.findByRole("button", { name: "구매 전환" }));
  await screen.findByText(`구매 전환: ${item.name}`);
  return view;
}

beforeEach(() => {
  vi.spyOn(api, "listWishlist").mockResolvedValue([sample]);
  vi.spyOn(api, "listVendors").mockResolvedValue([]);
  vi.spyOn(api, "convertWishlist").mockResolvedValue({
    product_id: "p1",
    purchase_id: "pu1",
    sku_id: "s1",
  });
});
afterEach(() => {
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("인사이트와 위시리스트 탭", () => {
  it("위시 탭으로 바로 들어가면 통계 조회를 생략하고 탭 이동 시 요청한다", async () => {
    const story = vi.spyOn(api, "statsStory").mockRejectedValue(new Error("story"));
    const period = vi.spyOn(api, "statsInsights").mockRejectedValue(new Error("period"));
    show("/insights?tab=wishlist");
    await screen.findByText("새 표본");
    expect(story).not.toHaveBeenCalled();
    expect(period).not.toHaveBeenCalled();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "인사이트 · 취향" }), { button: 0 });
    expect(await screen.findByRole("region", { name: "기간별 기록" })).toBeInTheDocument();
    expect(story).toHaveBeenCalledTimes(1);
    expect(period).toHaveBeenCalledTimes(1);
    fireEvent.mouseDown(screen.getByRole("tab", { name: "위시리스트" }), { button: 0 });
    expect(await screen.findByText("새 표본")).toBeInTheDocument();
  });
});

describe("위시 전환의 실제 구매 내역", () => {
  it.each([
    ["", null],
    ["0", "0"],
    ["78500", "78500"],
  ])("목표가가 있어도 입력한 실구매가 %s를 그대로 전송한다", async (value, expected) => {
    await beginConversion();
    expect(screen.getByLabelText("병당 실구매가 (원)")).toHaveValue(null);
    if (value) enter("병당 실구매가 (원)", value);
    click("내 술장에 추가");
    await screen.findByText("기존 제품 보기");
    expect(api.convertWishlist).toHaveBeenCalledWith(
      "w1",
      expect.objectContaining({
        volume_ml: 750,
        currency: "KRW",
        unit_paid_price: expected,
        foreign_unit_price: null,
        fx_rate: null,
      }),
    );
  });
  it("용량 없는 위시는 700ml로 추측하지 않고 확인한 규격과 수량을 입력받는다", async () => {
    await beginConversion({ ...sample, volume_ml: null, target_price: null });
    expect(screen.getByLabelText("용량 (ml)")).toHaveValue(null);
    click("내 술장에 추가");
    expect(api.convertWishlist).not.toHaveBeenCalled();
    enter("용량 (ml)", "1000");
    enter("병수", "101");
    click("내 술장에 추가");
    expect(api.convertWishlist).not.toHaveBeenCalled();
    enter("병수", "2");
    click("내 술장에 추가");
    await waitFor(() =>
      expect(api.convertWishlist).toHaveBeenCalledWith(
        "w1",
        expect.objectContaining({ volume_ml: 1000, quantity: 2 }),
      ),
    );
  });
  it("외화 목표는 별도 표시하며 실구매 외화와 환율을 모두 입력한 경우에만 환산한다", async () => {
    await beginConversion({ ...sample, currency: "JPY", target_price: "15000" });
    expect(screen.getByRole("dialog")).toHaveTextContent("목표가 15000 JPY");
    expect(screen.getByLabelText("통화")).toHaveValue("JPY");
    expect(screen.getByLabelText("외화 단가")).toHaveValue(null);
    enter("외화 단가", "12000");
    click("내 술장에 추가");
    expect(api.convertWishlist).not.toHaveBeenCalled();
    enter("환율 (원)", "9.2");
    click("내 술장에 추가");
    await waitFor(() =>
      expect(api.convertWishlist).toHaveBeenCalledWith(
        "w1",
        expect.objectContaining({
          currency: "JPY",
          foreign_unit_price: "12000",
          fx_rate: "9.2",
          unit_paid_price: "110400",
        }),
      ),
    );
  });
  it("외화 목표를 원화로 전환해도 목표가를 실구매가로 채우지 않는다", async () => {
    await beginConversion({ ...sample, currency: "USD", target_price: "95" });
    click(/원화\(KRW\)로 입력하기/);
    click("내 술장에 추가");
    await waitFor(() =>
      expect(api.convertWishlist).toHaveBeenCalledWith(
        "w1",
        expect.objectContaining({
          currency: "KRW",
          unit_paid_price: null,
          fx_rate: null,
          foreign_unit_price: null,
        }),
      ),
    );
  });
  it("응답이 유실되면 보관된 기존 전환을 확인하고 같은 위시를 재전송하지 않는다", async () => {
    vi.mocked(api.convertWishlist).mockRejectedValueOnce(new TypeError("timeout"));
    await beginConversion();
    vi.mocked(api.listWishlist).mockResolvedValueOnce([
      { ...sample, converted_product_id: "p1", converted_purchase_id: "pu1" },
    ]);
    click("내 술장에 추가");
    expect(await screen.findByText("기존 제품 보기")).toBeInTheDocument();
    expect(api.convertWishlist).toHaveBeenCalledTimes(1);
    expect(api.listWishlist).toHaveBeenCalledWith({ include_archived: true });
  });
  it("검증 오류 시 위시의 전환 입력을 유지하고 사용자가 직접 고칠 수 있다", async () => {
    vi.mocked(api.convertWishlist).mockRejectedValueOnce(
      new ApiError({ status: 422, detail: "입력 확인" }),
    );
    await beginConversion();
    enter("병수", "4");
    click("내 술장에 추가");
    expect(await screen.findByText("입력 확인")).toBeInTheDocument();
    expect(screen.getByLabelText("병수")).toHaveValue(4);
    expect(api.listWishlist).toHaveBeenCalledTimes(1);
    click("취소");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("새 위시는 외화 목표·용량·판본을 함께 보존한다", async () => {
    vi.spyOn(api, "createWishlist").mockResolvedValue(sample);
    show("/insights?tab=wishlist");
    await screen.findByText("새 표본");
    enter("술 이름 *", "신규");
    enter("목표 통화", "USD");
    enter("목표가 (USD)", "80.5");
    fireEvent.click(screen.getByText("용량·판본 정보 추가"));
    enter("희망 용량 (ml)", "1000");
    enter("빈티지", "2024");
    enter("도수 (%)", "44");
    click("위시리스트 담기");
    await waitFor(() =>
      expect(api.createWishlist).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "신규",
          currency: "USD",
          target_price: "80.5",
          volume_ml: 1000,
          vintage: 2024,
          abv: "44",
        }),
      ),
    );
  });
  it("오프라인 전환 취소 후 자동 실행하지 않는다", async () => {
    await beginConversion();
    onlineManager.setOnline(false);
    click("내 술장에 추가");
    click("취소");
    await act(async () => onlineManager.setOnline(true));
    expect(api.convertWishlist).not.toHaveBeenCalled();
  });
});

describe("위시 목록의 근거 확인과 오류 복구", () => {
  it("외화 목표와 판본은 조회용으로만 사용하고 추정가를 판매가로 보여주지 않는다", async () => {
    vi.mocked(api.listWishlist).mockResolvedValue([
      {
        ...sample,
        currency: "USD",
        target_price: "80",
        age_years: "12.0",
        reference_urls: ["https://example.test/item"],
      },
    ]);
    vi.spyOn(api, "aiLookupProduct").mockRejectedValueOnce(new Error("failed")).mockResolvedValue({
      query: "새 표본 12년 2024",
      volume_ml: 750,
      provider: "openai",
      model: "mock",
      summary: "가상 제품",
      market_price_min_krw: "72000",
      market_price_max_krw: "88000",
      used_web_search: false,
      search_status: "disabled",
      price_evidence: "estimated",
    });
    show("/insights?tab=wishlist");
    await screen.findByText("목표가 80 USD");
    expect(screen.getByText(/12년 숙성/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "참고 링크 열기" })).toHaveAttribute(
      "href",
      "https://example.test/item",
    );
    click("AI 시세 조회");
    await screen.findByText("AI 시세 조회 실패");
    click("AI 시세 조회");
    await screen.findByText("AI 추정 · 비교 제외");
    expect(api.aiLookupProduct).toHaveBeenCalledWith({
      query: "새 표본 12년 2024",
      volume_ml: 750,
      use_web_search: true,
    });
    expect(screen.queryByText(/72,000원/)).toBeNull();
    expect(api.convertWishlist).not.toHaveBeenCalled();
  });
  it("위시 생성 실패는 입력을 그대로 두고 오프라인 중 재시도를 예약하지 않는다", async () => {
    vi.spyOn(api, "createWishlist")
      .mockRejectedValueOnce(new ApiError({ status: 422, detail: "이름을 확인하세요" }))
      .mockResolvedValue(sample);
    vi.mocked(api.listWishlist).mockResolvedValue([]);
    show("/insights?tab=wishlist");
    await screen.findByText("위시리스트가 비어 있습니다");
    enter("술 이름 *", "신규 표본");
    click("위시리스트 담기");
    await screen.findByText("이름을 확인하세요");
    expect(screen.getByLabelText("술 이름 *")).toHaveValue("신규 표본");
    onlineManager.setOnline(false);
    click("위시리스트 담기");
    await screen.findByText(/오프라인입니다/);
    await act(async () => onlineManager.setOnline(true));
    expect(api.createWishlist).toHaveBeenCalledTimes(1);
    click("위시리스트 담기");
    await screen.findByText("위시리스트에 추가했습니다");
    expect(api.createWishlist).toHaveBeenLastCalledWith(
      expect.objectContaining({ name: "신규 표본", target_price: null }),
    );
  });
  it("확인 창에서 삭제를 취소하거나 거절되면 위시를 유지한다", async () => {
    vi.spyOn(api, "deleteWishlist").mockRejectedValue(new Error("failed"));
    show("/insights?tab=wishlist");
    await screen.findByText("새 표본");
    click("위시 삭제");
    click("취소");
    expect(api.deleteWishlist).not.toHaveBeenCalled();
    click("위시 삭제");
    click("삭제");
    await screen.findByText("삭제 실패");
    click("취소");
    expect(screen.getByText("새 표본")).toBeInTheDocument();
  });
  it("전환 확인 조회까지 실패하면 결과 미확인으로 두고 중복으로 보내지 않는다", async () => {
    vi.mocked(api.convertWishlist).mockRejectedValueOnce(new Error("lost"));
    await beginConversion();
    vi.mocked(api.listWishlist).mockRejectedValueOnce(new Error("failed"));
    enter("병당 실구매가 (원)", "70000");
    click("내 술장에 추가");
    await screen.findByText(/전환 여부를 확인하지 못했습니다/);
    expect(screen.getByLabelText("병당 실구매가 (원)")).toHaveValue(70000);
    expect(api.convertWishlist).toHaveBeenCalledTimes(1);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "닫기" }));
    expect(screen.queryByText("내 술장에 추가")).toBeNull();
  });
});
