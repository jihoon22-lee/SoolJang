import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api } from "@/api/client";
import type { ShellQuickActions } from "@/components/AppShell";
import { AuthGate } from "@/components/AuthGate";
import { ToastProvider } from "@/components/ui/Toast";
import { ThemeProvider } from "@/lib/theme";
import { CellarPage } from "./CellarPage";
import { HomePage } from "./HomePage";
import { InsightsWishPage } from "./InsightsWishPage";
import { ProductDetailPage } from "./ProductDetailPage";
import { SettingsPage } from "./SettingsPage";
import { TastingLogPage } from "./TastingLogPage";

vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="chart">{children}</div>
  ),
  AreaChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Area: () => null,
  BarChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Bar: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  PieChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Pie: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  Cell: () => null,
  RadarChart: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  PolarGrid: () => null,
  PolarAngleAxis: () => null,
  Radar: () => null,
}));

vi.mock("@/api/client", async (orig) => {
  const actual = await orig<typeof import("@/api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      setupStatus: vi.fn(),
      me: vi.fn(),
      health: vi.fn(),
      updateProfile: vi.fn(),
      changePassword: vi.fn(),
      statsSummary: vi.fn(),
      statsByCategory: vi.fn(),
      statsTimeseries: vi.fn(),
      statsFlavors: vi.fn(),
      statsRankings: vi.fn(),
      statsInsights: vi.fn(),
      statsPivot: vi.fn(),
      statsRebuyCandidates: vi.fn(),
      listDrinkableBottles: vi.fn(),
      listDrinkSoonBottles: vi.fn(),
      listTastings: vi.fn(),
      tastingCalendar: vi.fn(),
      updateTasting: vi.fn(),
      deleteTasting: vi.fn(),
      listDeletedTastings: vi.fn(),
      restoreTasting: vi.fn(),
      listProducts: vi.fn(),
      getProduct: vi.fn(),
      similarProducts: vi.fn(),
      updateProduct: vi.fn(),
      deleteProduct: vi.fn(),
      bulkUpdateProducts: vi.fn(),
      setProductCover: vi.fn(),
      addSku: vi.fn(),
      listBottles: vi.fn(),
      openBottle: vi.fn(),
      finishBottle: vi.fn(),
      giftBottle: vi.fn(),
      reopenBottle: vi.fn(),
      setRemaining: vi.fn(),
      moveBottleLocation: vi.fn(),
      listPurchases: vi.fn(),
      createPurchase: vi.fn(),
      deletePurchase: vi.fn(),
      listAttachments: vi.fn(),
      uploadAttachment: vi.fn(),
      deleteAttachment: vi.fn(),
      listCategories: vi.fn(),
      createCategory: vi.fn(),
      listStorageLocations: vi.fn(),
      createStorageLocation: vi.fn(),
      deleteStorageLocation: vi.fn(),
      listTags: vi.fn(),
      createTag: vi.fn(),
      deleteTag: vi.fn(),
      listVendors: vi.fn(),
      createVendor: vi.fn(),
      mergeVendor: vi.fn(),
      listWishlist: vi.fn(),
      createWishlist: vi.fn(),
      deleteWishlist: vi.fn(),
      convertWishlist: vi.fn(),
      aiLookupProduct: vi.fn(),
      aiSettings: vi.fn(),
      upsertAiSetting: vi.fn(),
      listAiModels: vi.fn(),
      testAiSetting: vi.fn(),
      qualityReport: vi.fn(),
      analyzeLegacyCsv: vi.fn(),
      commitLegacyCsv: vi.fn(),
    },
  };
});

const SAMPLE_PRODUCT = {
  id: "p1",
  name: "글렌알라키 15년",
  name_en: "GlenAllachie 15",
  producer_name: "GlenAllachie",
  country: "Scotland",
  abv: "46.0",
  vintage: 2024,
  personal_rating: 9,
  avg_tasting_rating: "9.0",
  effective_rating: "9",
  tasting_count: 2,
  note: "셰리 풍미가 진하다",
  category_path: ["위스키", "싱글몰트"],
  cover_attachment_id: "att-1",
  tags: [{ id: "tg1", name: "셰리", color: null }],
  skus: [
    {
      id: "s1",
      volume_ml: 700,
      barcode: "5060568320014",
      barcode_type: "ean13",
      package_note: null,
    },
  ],
  metrics: {
    purchased_count: 2,
    in_stock_count: 1,
    opened_count: 1,
    consumed_count: 1,
    avg_paid_price: "130000",
    avg_list_price: "150000",
    discount_rate: "0.133",
    price_per_100ml: "18571",
    price_per_100ml_list: "21428",
    value_for_money: "0.69",
  },
} as never;

const QUICK_MOCK: ShellQuickActions = {
  openQuickPour: vi.fn(),
  openQuickIntake: vi.fn(),
  openSommelier: vi.fn(),
  openBarcodeScan: vi.fn(),
};

function wrap(ui: React.ReactNode, initialEntries = ["/"]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <ThemeProvider>
      <ToastProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
        </QueryClientProvider>
      </ToastProvider>
    </ThemeProvider>,
  );
}

describe("v2 Pages", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listCategories).mockResolvedValue({
      items: [
        {
          id: "c1",
          parent_id: null,
          name: "위스키",
          path: ["위스키"],
          depth: 0,
          is_seeded: true,
          sort_order: 0,
          product_count: 1,
          descendant_product_count: 1,
        },
      ],
      max_depth: 1,
      depth_limit: 4,
    });
    vi.mocked(api.listStorageLocations).mockResolvedValue([
      { id: "loc1", name: "거실 장식장", kind: "cabinet", in_stock_count: 3 },
    ]);
    vi.mocked(api.listTags).mockResolvedValue([
      { id: "tg1", name: "셰리", color: null, product_count: 1 } as never,
    ]);
    vi.mocked(api.listVendors).mockResolvedValue([
      { id: "v1", name: "보틀샵", kind: "bottle_shop", url: null, note: null, purchase_count: 1 },
    ]);
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: false });
    vi.mocked(api.me).mockResolvedValue({
      id: "u1",
      email: "owner@test.com",
      display_name: "술장주인",
      role: "owner",
    });
    vi.mocked(api.listDrinkSoonBottles).mockResolvedValue([]);
    vi.mocked(api.similarProducts).mockResolvedValue([]);
    vi.mocked(api.statsRebuyCandidates).mockResolvedValue([]);
    vi.mocked(api.statsPivot).mockResolvedValue([]);
  });

  it("HomePage displays KPIs, open bottles, recent tastings, and empty states", async () => {
    vi.mocked(api.statsSummary).mockResolvedValue({
      product_count: 12,
      purchased_count: 20,
      in_stock_count: 8,
      unopened_count: 6,
      opened_count: 2,
      consumed_count: 12,
      vendor_count: 4,
      paid_total: "1800000",
      list_total: "2000000",
      inventory_value_at_cost: "950000",
      avg_price_per_100ml: "18000",
      avg_personal_rating: "8.2",
    } as never);
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([
      {
        id: "b1",
        purchase_id: "pu1",
        label_no: 1,
        status: "open",
        remaining_ml: 350,
        volume_ml: 700,
        product_id: "p1",
        product_name: "글렌알라키 15년",
        category_path: ["위스키"],
        storage_location_name: "거실 장식장",
        shelf_life_advice: { level: "drink_soon", label: "곧 마시기 추천", days_open: 200 },
      },
    ] as never);
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [
        {
          id: "t1",
          bottle_id: "b1",
          product_id: "p1",
          product_name: "글렌알라키 15년",
          tasted_on: "2026-11-28",
          poured_ml: 30,
          rating: 9,
          place: "집",
          note: "꿀과 건포도",
          flavor_tags: ["셰리", "꿀"],
        },
      ],
      next_cursor: null,
    } as never);

    const onPourBottle = vi.fn();
    wrap(<HomePage quickActions={QUICK_MOCK} onPourBottle={onPourBottle} />);

    expect(await screen.findByText("오늘 어떤 한 잔으로 시작할까요?")).toBeInTheDocument();
    expect(await screen.findByText("곧 마시기 추천")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^한 잔$/ }));
    expect(onPourBottle).toHaveBeenCalledWith("b1");
  });

  it("CellarPage filters, sorts, exports CSV, toggles grid/table, and runs bulk update", async () => {
    vi.mocked(api.listProducts).mockResolvedValue({
      items: [SAMPLE_PRODUCT],
      next_cursor: null,
    });
    vi.mocked(api.bulkUpdateProducts).mockResolvedValue({ updated: 1 });
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:csv");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    wrap(<CellarPage quickActions={QUICK_MOCK} />);
    expect(await screen.findByText("글렌알라키 15년")).toBeInTheDocument();

    // CSV export while item is loaded
    fireEvent.click(screen.getByRole("button", { name: /CSV/ }));
    expect(URL.createObjectURL).toHaveBeenCalled();

    // Select & bulk update
    fireEvent.click(screen.getByLabelText("글렌알라키 15년 선택"));
    expect(screen.getByText("1개 선택됨")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("추가할 태그 (쉼표)"), {
      target: { value: "피트" },
    });
    fireEvent.click(screen.getByRole("button", { name: "일괄 적용" }));
    await waitFor(() => expect(api.bulkUpdateProducts).toHaveBeenCalledTimes(1));

    // Table view
    fireEvent.click(screen.getByLabelText("테이블 보기"));
    expect(screen.getByRole("table")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("갤러리 카드 보기"));

    // Search + Sort + Filters
    fireEvent.change(screen.getByPlaceholderText("이름, 영문명, 초성(ㄱㄹㅇㄹㅋ) 검색..."), {
      target: { value: "글렌" },
    });
    fireEvent.change(screen.getByLabelText("정렬 기준"), {
      target: { value: "avg_paid_price:desc" },
    });
    fireEvent.click(screen.getByRole("button", { name: /필터/ }));
    fireEvent.change(await screen.findByLabelText("보관 위치"), { target: { value: "loc1" } });
    fireEvent.change(screen.getByLabelText("주종"), { target: { value: "c1" } });
    fireEvent.change(screen.getByLabelText("태그"), { target: { value: "tg1" } });
  });

  it("ProductDetailPage handles overview, bottles, photos, tastings, purchases, edit, AI, and delete", async () => {
    vi.mocked(api.getProduct).mockResolvedValue(SAMPLE_PRODUCT);
    vi.mocked(api.listBottles).mockResolvedValue([
      { id: "b1", purchase_id: "pu1", label_no: 1, status: "unopened", storage_location_id: null },
      {
        id: "b2",
        purchase_id: "pu1",
        label_no: 2,
        status: "finished",
        storage_location_id: "loc1",
      },
    ] as never);
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [
        {
          id: "t1",
          bottle_id: null,
          product_id: "p1",
          product_name: "글렌알라키 15년",
          tasted_on: "2026-11-15",
          poured_ml: 30,
          rating: 9,
          place: "몰트바",
          nose: "셰리",
          palate: "꿀",
          finish: "긴 여운",
          note: "훌륭함",
          flavor_tags: ["셰리"],
        },
      ],
      next_cursor: null,
    } as never);
    vi.mocked(api.listPurchases).mockResolvedValue([
      {
        id: "pu1",
        sku_id: "s1",
        vendor_name: "보틀샵",
        volume_ml: 700,
        quantity: 1,
        unit_paid_price: "130000",
        unit_list_price: "150000",
        currency: "KRW",
        purchased_on: "2026-10-01",
        discount_note: "할인",
      },
    ] as never);
    vi.mocked(api.listAttachments).mockResolvedValue([
      { id: "att-1", kind: "label", content_type: "image/webp", size_bytes: 12000 },
      { id: "att-2", kind: "bottle", content_type: "image/webp", size_bytes: 12000 },
    ] as never);
    vi.mocked(api.openBottle).mockResolvedValue({ id: "b1", status: "open" } as never);
    vi.mocked(api.finishBottle).mockResolvedValue({ id: "b1", status: "finished" } as never);
    vi.mocked(api.giftBottle).mockResolvedValue({ id: "b1", status: "gifted" } as never);
    vi.mocked(api.reopenBottle).mockResolvedValue({ id: "b2", status: "open" } as never);
    vi.mocked(api.moveBottleLocation).mockResolvedValue({ id: "b1", status: "unopened" } as never);
    vi.mocked(api.setProductCover).mockResolvedValue(SAMPLE_PRODUCT);
    vi.mocked(api.deleteAttachment).mockResolvedValue(undefined);
    vi.mocked(api.uploadAttachment).mockResolvedValue({ id: "att-3" } as never);
    vi.mocked(api.aiLookupProduct).mockResolvedValue({
      query: "글렌알라키 15년",
      summary: "셰리 캐스크 숙성 스페이사이드 싱글몰트",
      tasting_notes: "건포도, 초콜릿",
      market_price_min_krw: 120000,
      market_price_max_krw: 150000,
      sources: [{ title: "리뷰", url: "https://example.com", domain: "example.com" }],
      provider: "openai",
      model: "gpt-4.1-mini",
    } as never);
    vi.mocked(api.updateProduct).mockResolvedValue(SAMPLE_PRODUCT);
    vi.mocked(api.createPurchase).mockResolvedValue({ id: "pu2" } as never);
    vi.mocked(api.deletePurchase).mockResolvedValue(undefined);
    vi.mocked(api.deleteTasting).mockResolvedValue(undefined);
    vi.mocked(api.deleteProduct).mockResolvedValue(undefined);

    // Overview tab
    const { unmount } = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
        <Route path="/cellar" element={<div>셀러 목록</div>} />
      </Routes>,
      ["/cellar/p1"],
    );

    expect(await screen.findByText("글렌알라키 15년")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "개봉하기" }));
    await waitFor(() => expect(api.openBottle).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "다 마심" }));
    await waitFor(() => expect(api.finishBottle).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "증여" }));
    await waitFor(() => expect(api.giftBottle).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "개봉으로 되돌리기" }));
    await waitFor(() => expect(api.reopenBottle).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText("병 1 보관 위치"), { target: { value: "loc1" } });
    await waitFor(() => expect(api.moveBottleLocation).toHaveBeenCalled());

    // Gallery actions
    fireEvent.click(screen.getByRole("button", { name: "대표로 지정" }));
    await waitFor(() => expect(api.setProductCover).toHaveBeenCalledWith("p1", "att-2"));
    const delAttBtns = screen.getAllByLabelText("사진 삭제");
    if (delAttBtns[0]) fireEvent.click(delAttBtns[0]);
    expect(await screen.findByText("이 사진을 삭제할까요?")).toBeInTheDocument();
    const confirmAttBtns = screen.getAllByRole("button", { name: /^삭제$/ });
    fireEvent.click(confirmAttBtns[confirmAttBtns.length - 1] as HTMLButtonElement);
    await waitFor(() => expect(api.deleteAttachment).toHaveBeenCalled());

    // AI lookup + Edit modal + Add Purchase drawer
    fireEvent.click(screen.getByRole("button", { name: /AI 시세·정보/ }));
    expect(await screen.findByText(/셰리 캐스크 숙성/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /정보 편집/ }));
    expect(await screen.findByText("제품 정보 편집")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("제품명"), {
      target: { value: "글렌알라키 15년 배치" },
    });
    fireEvent.change(screen.getByLabelText("영문명"), { target: { value: "GlenAllachie 15" } });
    fireEvent.change(screen.getByLabelText("국가"), { target: { value: "Scotland" } });
    fireEvent.change(screen.getByLabelText("도수 (%)"), { target: { value: "46" } });
    fireEvent.change(screen.getByLabelText("태그 (쉼표 구분)"), {
      target: { value: "셰리, 달콤" },
    });
    fireEvent.change(screen.getByLabelText("메모"), { target: { value: "수정 메모" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(api.updateProduct).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: /구매 추가/ }));
    expect(await screen.findByText("구매 기록 추가")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("병수"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("병당 실구매가 (원)"), { target: { value: "120000" } });
    fireEvent.change(screen.getByLabelText("병당 정가 (원)"), { target: { value: "150000" } });
    fireEvent.click(screen.getByRole("button", { name: "구매 저장" }));
    await waitFor(() => expect(api.createPurchase).toHaveBeenCalledTimes(1));

    const photoInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(photoInput, {
      target: { files: [new File(["img"], "bottle.jpg", { type: "image/jpeg" })] },
    });
    await waitFor(() => expect(api.uploadAttachment).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: /^삭제$/ }));
    expect(await screen.findByText("이 제품을 삭제할까요?")).toBeInTheDocument();
    const delBtns = screen.getAllByRole("button", { name: /^삭제$/ });
    const confirmDel = delBtns[delBtns.length - 1];
    if (confirmDel) fireEvent.click(confirmDel);
    await waitFor(() => expect(api.deleteProduct).toHaveBeenCalledWith("p1"));

    unmount();

    // Tastings tab
    const u2 = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
      </Routes>,
      ["/cellar/p1?tab=tastings"],
    );
    expect(await screen.findByText("훌륭함")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("시음 삭제"));
    expect(await screen.findByText("이 시음 기록을 삭제할까요?")).toBeInTheDocument();
    const confirmTastBtns = screen.getAllByRole("button", { name: /^삭제$/ });
    fireEvent.click(confirmTastBtns[confirmTastBtns.length - 1] as HTMLButtonElement);
    await waitFor(() => expect(api.deleteTasting).toHaveBeenCalledWith("t1"));
    u2.unmount();

    // Purchases tab + product delete
    wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
        <Route path="/cellar" element={<div>셀러 목록</div>} />
      </Routes>,
      ["/cellar/p1?tab=purchases"],
    );
    expect(await screen.findByText(/보틀샵/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("구매 삭제"));
    expect(await screen.findByText("이 구매 기록을 삭제할까요?")).toBeInTheDocument();
    const confirmPuBtns = screen.getAllByRole("button", { name: /^삭제$/ });
    fireEvent.click(confirmPuBtns[confirmPuBtns.length - 1] as HTMLButtonElement);
    await waitFor(() => expect(api.deletePurchase).toHaveBeenCalledWith("pu1"));
  });

  it("TastingLogPage navigates months, filters by day, and deletes tasting", async () => {
    vi.mocked(api.tastingCalendar).mockResolvedValue([
      { date: "2026-11-15", count: 2, total_poured_ml: 60, avg_rating: "9.0" },
    ]);
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [
        {
          id: "t1",
          bottle_id: null,
          product_id: "p1",
          product_name: "글렌알라키 15년",
          tasted_on: "2026-11-15",
          poured_ml: 30,
          rating: 9,
          place: "몰트바",
          companions: "친구",
          nose: "바닐라",
          palate: "꿀",
          finish: "오크",
          note: "바에서 한 잔",
          flavor_tags: ["셰리"],
        },
      ],
      next_cursor: null,
    } as never);
    vi.mocked(api.deleteTasting).mockResolvedValue(undefined);

    wrap(<TastingLogPage onOpenQuickPour={vi.fn()} />);
    expect(await screen.findByText("바에서 한 잔")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("이전 달"));
    fireEvent.click(screen.getByLabelText("다음 달"));
    fireEvent.click(screen.getByLabelText("시음 삭제"));
    expect(await screen.findByText("이 시음 기록을 삭제할까요?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^삭제$/ }));
    await waitFor(() => expect(api.deleteTasting).toHaveBeenCalledWith("t1"));
  });

  it("InsightsWishPage renders insights periods & wishlist AI/convert/delete flows", async () => {
    vi.mocked(api.statsInsights).mockResolvedValue({
      spend_total: "750000",
      bottles_bought: 8,
      tastings_count: 10,
      poured_ml_total: 300,
      avg_tasting_rating: "8.5",
      missing_price_purchases_count: 1,
      unrated_in_stock_count: 2,
      monthly_series: [{ month: "2026-11", paid_total: "200000", tasting_count: 4 }],
    } as never);
    vi.mocked(api.statsByCategory).mockResolvedValue([
      {
        category_id: "c1",
        name: "위스키",
        path: ["위스키"],
        product_count: 5,
        purchased_count: 8,
        in_stock_count: 5,
        total_spend: "750000",
      },
    ] as never);
    vi.mocked(api.statsTimeseries).mockResolvedValue([
      {
        bucket: "2026-11",
        purchase_count: 2,
        bottle_count: 2,
        paid_amount: "200000",
        tasting_count: 4,
      },
    ] as never);
    vi.mocked(api.statsFlavors).mockResolvedValue({
      top_flavors: [{ tag: "셰리", count: 5, avg_rating: "9.0" }],
      sensory_averages: [
        { key: "body", label: "바디감", average: 4.2, count: 5 },
        { key: "sweetness", label: "당도", average: 3.5, count: 5 },
      ],
      total_tastings: 10,
    } as never);
    vi.mocked(api.statsRankings).mockResolvedValue({
      by_personal_rating: [{ product_id: "p1", product_name: "글렌알라키 15년", value: "9" }],
      by_value_for_money: [{ product_id: "p1", product_name: "글렌알라키 15년", value: "0.7" }],
      by_bottle_price: [{ product_id: "p1", product_name: "글렌알라키 15년", value: "130000" }],
      by_price_per_100ml: [{ product_id: "p1", product_name: "글렌알라키 15년", value: "18571" }],
    } as never);
    vi.mocked(api.listWishlist).mockResolvedValue([
      {
        id: "w1",
        name: "스프링뱅크 15년",
        target_price: "220000",
        currency: "KRW",
        reference_urls: ["https://example.com"],
        note: "보틀샵 대기",
      },
    ] as never);
    vi.mocked(api.createWishlist).mockResolvedValue({ id: "w2", name: "아드벡 우거달" } as never);
    vi.mocked(api.aiLookupProduct).mockResolvedValue({
      query: "스프링뱅크 15년",
      summary: "캠벨타운 대표 셰리 싱글몰트",
      market_price_min_krw: 200000,
      market_price_max_krw: 250000,
      sources: [],
      provider: "openai",
      model: "gpt-4.1-mini",
    } as never);
    vi.mocked(api.convertWishlist).mockResolvedValue({
      product_id: "p1",
      purchase_id: "pu1",
      sku_id: "s1",
    } as never);
    vi.mocked(api.deleteWishlist).mockResolvedValue(undefined);

    // Insights tab + period switches
    const u1 = wrap(<InsightsWishPage />, ["/insights"]);
    expect(await screen.findByText("최고 평점 TOP 5")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "올해" }));
    fireEvent.click(screen.getByRole("button", { name: "최근 6개월" }));
    u1.unmount();

    // Wishlist tab: add + AI lookup + convert modal + delete
    wrap(
      <Routes>
        <Route path="/insights" element={<InsightsWishPage />} />
        <Route path="/cellar/:id" element={<div>전환 완료</div>} />
      </Routes>,
      ["/insights?tab=wishlist"],
    );
    expect(await screen.findByText("스프링뱅크 15년")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("술 이름 *"), { target: { value: "아드벡 우거달" } });
    fireEvent.change(screen.getByLabelText("목표가 (원)"), { target: { value: "140000" } });
    fireEvent.change(screen.getByLabelText("참고 링크"), {
      target: { value: "https://shop.test" },
    });
    fireEvent.change(screen.getByLabelText("메모"), { target: { value: "면세점 체크" } });
    fireEvent.click(screen.getByRole("button", { name: /위시리스트 담기/ }));
    await waitFor(() => expect(api.createWishlist).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByLabelText("위시 삭제"));
    expect(await screen.findByText("위시리스트 항목을 삭제할까요?")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^삭제$/ }));
    await waitFor(() => expect(api.deleteWishlist).toHaveBeenCalledWith("w1"));

    fireEvent.click(screen.getByRole("button", { name: /AI 시세 조회/ }));
    expect(await screen.findByText(/캠벨타운 대표 셰리/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /구매 전환/ }));
    expect(await screen.findByText(/구매 전환: 스프링뱅크 15년/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("용량 (ml)"), { target: { value: "700" } });
    fireEvent.change(screen.getByLabelText("병수"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("병당 실구매가 (원)"), { target: { value: "215000" } });
    fireEvent.change(screen.getByLabelText("구매일"), { target: { value: "2026-11-29" } });
    fireEvent.click(screen.getByRole("button", { name: "내 술장에 추가" }));
    await waitFor(() => expect(api.convertWishlist).toHaveBeenCalledTimes(1));
  });

  it("SettingsPage covers all 4 tabs: AI/Search, Appearance/Account, Master Data, Maintenance", async () => {
    vi.mocked(api.aiSettings).mockResolvedValue({
      active_ai_provider: "claude",
      active_ai_model: "claude-sonnet-4-5",
      providers: [
        {
          provider: "openai",
          kind: "ai",
          label: "OpenAI",
          configured: true,
          source: "env",
          api_key_hint: "1234",
          model: "gpt-4.1-mini",
          recommended_models: ["gpt-4.1-mini", "gpt-4.1"],
          is_default: false,
          is_enabled: true,
          decryption_error: false,
        },
        {
          provider: "naver_hub",
          kind: "search",
          label: "Naver Search",
          configured: false,
          source: "none",
          api_key_hint: null,
          model: null,
          recommended_models: [],
          is_default: false,
          is_enabled: false,
          decryption_error: false,
        },
      ],
    });
    vi.mocked(api.upsertAiSetting).mockResolvedValue({
      provider: "openai",
      configured: true,
    } as never);
    vi.mocked(api.listAiModels).mockResolvedValue({
      provider: "openai",
      models: ["gpt-6-luna", "gpt-6.2-sol"],
      fetched_live: true,
      detail: "OpenAI에서 2개 모델을 불러왔습니다",
    });
    vi.mocked(api.testAiSetting).mockResolvedValue({
      provider: "openai",
      ok: true,
      detail: "OpenAI 연결 성공",
    });
    vi.mocked(api.health).mockResolvedValue({
      status: "ok",
      version: "2.0.0",
      environment: "production",
      database_connected: true,
      schema_ready: true,
      migration_revision: "0022_v2_renewal",
      supported_revisions: ["0022_v2_renewal"],
      migration_revisions: ["0022_v2_renewal"],
    });
    vi.mocked(api.updateProfile).mockResolvedValue({
      id: "u1",
      email: "owner@test.com",
      display_name: "새이름",
      role: "owner",
    });
    vi.mocked(api.changePassword).mockResolvedValue(undefined);
    vi.mocked(api.createStorageLocation).mockResolvedValue({
      id: "loc2",
      name: "와인셀러",
      kind: "cabinet",
      in_stock_count: 0,
    });
    vi.mocked(api.deleteStorageLocation).mockResolvedValue(undefined);
    vi.mocked(api.createTag).mockResolvedValue({
      id: "tg2",
      name: "피트",
      product_count: 0,
    } as never);
    vi.mocked(api.deleteTag).mockResolvedValue(undefined);
    vi.mocked(api.createCategory).mockResolvedValue({ id: "c2", name: "진" } as never);
    vi.mocked(api.createVendor).mockResolvedValue({ id: "v2", name: "면세점" } as never);
    vi.mocked(api.qualityReport).mockResolvedValue({
      missing_category: [],
      missing_price: [],
      missing_vendor: [],
      missing_volume: [],
      duplicate_vendors: [],
    });
    vi.mocked(api.listDeletedTastings).mockResolvedValue([
      { id: "dt1", product_name: "맥캘란 12년", tasted_on: "2026-10-01" },
    ] as never);
    vi.mocked(api.restoreTasting).mockResolvedValue({ id: "dt1" } as never);
    vi.mocked(api.commitLegacyCsv).mockResolvedValue({
      products_created: 3,
      purchases_created: 4,
      bottles_created: 5,
    } as never);

    // Tab 1: AI & Search
    const u1 = wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=ai"],
    );
    expect(await screen.findByText("OpenAI")).toBeInTheDocument();
    expect(screen.getByText("Naver Search")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "최신 목록 조회" }));
    expect(await screen.findByText("OpenAI에서 2개 모델을 불러왔습니다")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "직접 입력" }));
    fireEvent.change(screen.getByLabelText("모델"), { target: { value: "gpt-6.2-sol" } });
    fireEvent.click(screen.getByRole("button", { name: "목록에서 선택" }));
    const saveBtns = screen.getAllByRole("button", { name: "저장" });
    if (saveBtns[0]) fireEvent.click(saveBtns[0]);
    await waitFor(() => expect(api.upsertAiSetting).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: "기본 AI로 지정" }));
    const testBtns = screen.getAllByRole("button", { name: "연결 테스트" });
    if (testBtns[0]) fireEvent.click(testBtns[0]);
    expect(await screen.findByText("OpenAI 연결 성공")).toBeInTheDocument();
    u1.unmount();

    // Tab 2: Appearance & Account
    const u2 = wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=appearance"],
    );
    expect(await screen.findByText("테마 · 화면 스타일")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Tasting Light" }));
    fireEvent.change(screen.getByLabelText("표시 이름"), { target: { value: "새이름" } });
    fireEvent.click(screen.getByRole("button", { name: "이름 저장" }));
    await waitFor(() => expect(api.updateProfile).toHaveBeenCalledWith("새이름"));
    fireEvent.change(screen.getByPlaceholderText("현재 비밀번호"), {
      target: { value: "oldpassword1" },
    });
    fireEvent.change(screen.getByPlaceholderText("새 비밀번호 (10자 이상)"), {
      target: { value: "newpassword12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "비밀번호 변경" }));
    await waitFor(() => expect(api.changePassword).toHaveBeenCalled());
    u2.unmount();

    // Tab 3: Master Data
    const u3 = wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=master"],
    );
    expect(await screen.findByText("보관 위치")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("예: 거실 장식장, 와인셀러"), {
      target: { value: "와인셀러" },
    });
    const addBtns = screen.getAllByRole("button", { name: "추가" });
    if (addBtns[0]) fireEvent.click(addBtns[0]);
    await waitFor(() => expect(api.createStorageLocation).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("거실 장식장 삭제"));
    await waitFor(() => expect(api.deleteStorageLocation).toHaveBeenCalledWith("loc1"));

    fireEvent.change(screen.getByPlaceholderText("예: 피트, 데일리, 기념일"), {
      target: { value: "피트" },
    });
    if (addBtns[1]) fireEvent.click(addBtns[1]);
    await waitFor(() => expect(api.createTag).toHaveBeenCalled());
    fireEvent.click(screen.getByLabelText("셰리 삭제"));
    await waitFor(() => expect(api.deleteTag).toHaveBeenCalledWith("tg1"));

    fireEvent.change(screen.getByPlaceholderText("최상위 주종 이름"), { target: { value: "진" } });
    if (addBtns[2]) fireEvent.click(addBtns[2]);
    await waitFor(() => expect(api.createCategory).toHaveBeenCalled());

    fireEvent.change(screen.getByPlaceholderText("새 구매처 이름"), {
      target: { value: "면세점" },
    });
    if (addBtns[3]) fireEvent.click(addBtns[3]);
    await waitFor(() => expect(api.createVendor).toHaveBeenCalled());
    u3.unmount();

    // Tab 4: Maintenance
    wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=maintenance"],
    );
    expect(await screen.findByText("데이터 품질 점검 · 빠른 정리")).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: /복구/ }));
    await waitFor(() => expect(api.restoreTasting).toHaveBeenCalledWith("dt1"));

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const csv = new File(["col1,col2\na,b"], "legacy.csv", { type: "text/csv" });
    fireEvent.change(fileInput, { target: { files: [csv] } });
    fireEvent.click(screen.getByRole("button", { name: "가져오기 실행" }));
    await waitFor(() => expect(api.commitLegacyCsv).toHaveBeenCalled());
  });

  it("handles empty states, not-found states, calendar day filter, and error branches across pages", async () => {
    // 1. CellarPage empty state + sold-out item + toggle deselect
    vi.mocked(api.listProducts).mockResolvedValueOnce({ items: [], next_cursor: null });
    const uEmptyCellar = wrap(<CellarPage quickActions={QUICK_MOCK} />);
    expect(await screen.findByText("조건에 맞는 술이 없습니다")).toBeInTheDocument();
    uEmptyCellar.unmount();

    vi.mocked(api.listProducts).mockResolvedValueOnce({
      items: [
        {
          ...(SAMPLE_PRODUCT as Record<string, unknown>),
          id: "p-empty",
          name: "소진된 와인",
          abv: null,
          vintage: null,
          effective_rating: null,
          tags: [],
          metrics: { in_stock_count: 0, avg_paid_price: null, price_per_100ml: null },
        },
      ],
      next_cursor: null,
    } as never);
    const uSoldOut = wrap(<CellarPage quickActions={QUICK_MOCK} />);
    expect(await screen.findByText("소진")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("소진된 와인 선택"));
    fireEvent.click(screen.getByLabelText("소진된 와인 선택"));
    expect(screen.queryByText("1개 선택됨")).toBeNull();
    uSoldOut.unmount();

    // 2. ProductDetailPage not-found + empty sub-tabs + open bottle
    vi.mocked(api.getProduct).mockRejectedValueOnce(
      new ApiError({ status: 404, detail: "제품을 찾을 수 없습니다" }),
    );
    vi.mocked(api.listBottles).mockResolvedValueOnce([]);
    vi.mocked(api.listTastings).mockResolvedValueOnce({ items: [], next_cursor: null });
    vi.mocked(api.listPurchases).mockResolvedValueOnce([]);
    vi.mocked(api.listAttachments).mockResolvedValueOnce([]);
    const uNotFound = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
      </Routes>,
      ["/cellar/missing"],
    );
    expect(await screen.findByText("제품을 찾을 수 없습니다")).toBeInTheDocument();
    uNotFound.unmount();

    // Open bottle + null personal_rating + empty tastings/purchases
    vi.mocked(api.getProduct).mockResolvedValue({
      ...(SAMPLE_PRODUCT as Record<string, unknown>),
      personal_rating: null,
      tasting_count: 0,
      effective_rating: null,
      note: null,
      skus: [],
    } as never);
    vi.mocked(api.listBottles).mockResolvedValue([
      {
        id: "b-open",
        purchase_id: "pu1",
        label_no: 1,
        status: "open",
        remaining_ml: 350,
        opened_on: "2026-11-01",
      },
    ] as never);
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.listPurchases).mockResolvedValue([]);
    vi.mocked(api.listAttachments).mockResolvedValue([]);
    const uOpen = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
      </Routes>,
      ["/cellar/p1?tab=tastings"],
    );
    expect(await screen.findByText("이 술의 시음 기록이 아직 없습니다")).toBeInTheDocument();
    uOpen.unmount();

    const uEmptyPu = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
        />
      </Routes>,
      ["/cellar/p1?tab=purchases"],
    );
    expect(await screen.findByText("구매 이력이 없습니다")).toBeInTheDocument();
    uEmptyPu.unmount();

    // 3. TastingLogPage empty state + day selection filter
    const today = new Date();
    const ym = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}`;
    vi.mocked(api.tastingCalendar).mockResolvedValue([
      { date: `${ym}-10`, count: 1, total_poured_ml: 30, avg_rating: "8.0" },
      { date: `${ym}-11`, count: 3, total_poured_ml: 90, avg_rating: "9.0" },
    ]);
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    const uTast = wrap(<TastingLogPage onOpenQuickPour={vi.fn()} />);
    expect(await screen.findByText("표시할 시음 기록이 없습니다")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^10/ }));
    expect(await screen.findByText(/필터 해제/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /필터 해제/ }));
    uTast.unmount();

    // 4. InsightsWishPage empty charts + empty wishlist
    vi.mocked(api.statsInsights).mockResolvedValue({
      period_spend: "0",
      period_bottles: 0,
      period_tastings: 0,
      avg_paid_price: null,
    } as never);
    vi.mocked(api.statsByCategory).mockResolvedValue([]);
    vi.mocked(api.statsTimeseries).mockResolvedValue([]);
    vi.mocked(api.statsFlavors).mockResolvedValue({
      top_flavors: [],
      sensory_averages: [],
      total_tastings: 0,
    } as never);
    vi.mocked(api.statsRankings).mockResolvedValue({
      by_personal_rating: [],
      by_value_for_money: [],
      by_bottle_price: [],
      by_price_per_100ml: [],
    } as never);
    vi.mocked(api.listWishlist).mockResolvedValue([]);
    const uEmptyIns = wrap(<InsightsWishPage />, ["/insights"]);
    expect(await screen.findByText(/취향 레이더가 완성됩니다/)).toBeInTheDocument();
    uEmptyIns.unmount();

    const uEmptyWish = wrap(<InsightsWishPage />, ["/insights?tab=wishlist"]);
    expect(await screen.findByText("위시리스트가 비어 있습니다")).toBeInTheDocument();
    uEmptyWish.unmount();

    // 5. SettingsPage DB-stored key + failed connection test + empty deleted tastings
    vi.mocked(api.aiSettings).mockResolvedValue({
      active_ai_provider: null,
      active_ai_model: null,
      providers: [
        {
          provider: "claude",
          kind: "ai",
          label: "Anthropic Claude",
          configured: true,
          source: "db",
          api_key_hint: "9999",
          model: "claude-sonnet-4-5",
          recommended_models: ["claude-sonnet-4-5"],
          is_default: true,
          is_enabled: true,
          decryption_error: false,
        },
        {
          provider: "naver_hub",
          kind: "search",
          label: "Naver Search",
          configured: false,
          source: "none",
          api_key_hint: null,
          model: null,
          recommended_models: [],
          is_default: false,
          is_enabled: false,
          decryption_error: false,
        },
      ],
    });
    vi.mocked(api.testAiSetting).mockResolvedValue({
      provider: "claude",
      ok: false,
      detail: "키 오류",
    });
    vi.mocked(api.listDeletedTastings).mockResolvedValue([]);

    const uSetAi = wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=ai"],
    );
    expect(await screen.findByText(/DB 암호화 저장됨/)).toBeInTheDocument();
    vi.mocked(api.listAiModels).mockResolvedValueOnce({
      provider: "claude",
      models: ["claude-sonnet-5-5"],
      fetched_live: false,
      detail: "임시 오류",
    });
    fireEvent.click(screen.getByRole("button", { name: "최신 목록 조회" }));
    expect(await screen.findByText("임시 오류")).toBeInTheDocument();
    vi.mocked(api.listAiModels).mockRejectedValueOnce(new Error("boom"));
    fireEvent.click(screen.getByRole("button", { name: "최신 목록 조회" }));
    expect(await screen.findByText("모델 목록 조회 실패")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "DB 키 삭제 (env 사용)" }));
    await waitFor(() =>
      expect(api.upsertAiSetting).toHaveBeenCalledWith(
        "claude",
        expect.objectContaining({ clear_stored_key: true }),
      ),
    );
    fireEvent.change(screen.getByLabelText("Client Secret"), { target: { value: "sec-123" } });
    fireEvent.change(screen.getByLabelText("모델"), { target: { value: "claude-sonnet-4-5" } });
    fireEvent.click(screen.getAllByRole("button", { name: "연결 테스트" })[0] as HTMLButtonElement);
    expect(await screen.findByText("키 오류")).toBeInTheDocument();
    vi.mocked(api.upsertAiSetting).mockRejectedValueOnce(new Error("err"));
    fireEvent.click(screen.getAllByRole("button", { name: "저장" })[0] as HTMLButtonElement);
    expect(await screen.findByText("저장 실패")).toBeInTheDocument();
    uSetAi.unmount();

    // 6. ProductDetailPage empty skus AddPurchaseDrawer + error toasts + bar pour fallback
    vi.mocked(api.getProduct).mockResolvedValue({
      ...(SAMPLE_PRODUCT as Record<string, unknown>),
      skus: [],
    } as never);
    vi.mocked(api.listBottles).mockResolvedValue([]);
    vi.mocked(api.addSku).mockResolvedValue({
      id: "sku-added",
      volume_ml: 700,
      barcode: null,
      barcode_type: null,
      package_note: null,
    });
    vi.mocked(api.createPurchase).mockResolvedValue({ id: "pu-new" } as never);
    vi.mocked(api.aiLookupProduct).mockRejectedValueOnce(new Error("ai-fail"));
    const onPourBar = vi.fn();
    const uNoSku = wrap(
      <Routes>
        <Route
          path="/cellar/:productId"
          element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={onPourBar} />}
        />
      </Routes>,
      ["/cellar/p1"],
    );
    expect(await screen.findByText("등록된 병이 없습니다")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /한 잔 기록/ }));
    expect(onPourBar).toHaveBeenCalledWith("p1");
    fireEvent.click(screen.getByRole("button", { name: /AI 시세·정보/ }));
    expect(await screen.findByText("AI 조회 실패")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /구매 추가/ }));
    fireEvent.change(await screen.findByLabelText("새 용량 (ml)"), { target: { value: "750" } });
    fireEvent.click(screen.getByRole("button", { name: "구매 저장" }));
    await waitFor(() => expect(api.addSku).toHaveBeenCalled());
    uNoSku.unmount();

    vi.mocked(api.health).mockResolvedValue({
      status: "degraded",
      version: "2.0.0",
      environment: "production",
      database_connected: false,
      schema_ready: false,
      migration_revision: null,
      supported_revisions: [],
      migration_revisions: [],
    });
    vi.mocked(api.updateProfile).mockRejectedValueOnce(new Error("p-err"));
    vi.mocked(api.changePassword).mockRejectedValueOnce(new Error("pw-err"));
    const uDeg = wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=appearance"],
    );
    expect(await screen.findByText("DEGRADED")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "이름 저장" }));
    expect(await screen.findByText("변경 실패")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("현재 비밀번호"), {
      target: { value: "old1234567" },
    });
    fireEvent.change(screen.getByPlaceholderText("새 비밀번호 (10자 이상)"), {
      target: { value: "new1234567" },
    });
    fireEvent.click(screen.getByRole("button", { name: "비밀번호 변경" }));
    expect(await screen.findByText("비밀번호 변경 실패")).toBeInTheDocument();
    uDeg.unmount();

    wrap(
      <AuthGate>
        <SettingsPage />
      </AuthGate>,
      ["/settings?tab=maintenance"],
    );
    expect(await screen.findByText("복구 가능한 삭제 시음 기록이 없습니다.")).toBeInTheDocument();
  });
});
