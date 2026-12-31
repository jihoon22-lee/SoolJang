import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { ToastProvider } from "@/components/ui/Toast";
import { EditTastingModal } from "./EditTastingModal";
import { QuickIntakeDrawer } from "./QuickIntakeDrawer";
import { QuickTastingDrawer } from "./QuickTastingDrawer";
import { SommelierDrawer } from "./SommelierDrawer";
import { StoreScanDrawer } from "./StoreScanDrawer";

vi.mock("@/api/client", async (orig) => {
  const actual = await orig<typeof import("@/api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      listDrinkableBottles: vi.fn(),
      listProducts: vi.fn(),
      listTastings: vi.fn(),
      tastingTaxonomy: vi.fn(),
      createTasting: vi.fn(),
      updateTasting: vi.fn(),
      aiSuggestFlavors: vi.fn(),
      listCategories: vi.fn(),
      listVendors: vi.fn(),
      createProduct: vi.fn(),
      createPurchase: vi.fn(),
      createVendor: vi.fn(),
      getProduct: vi.fn(),
      purchaseBasis: vi.fn(),
      addSku: vi.fn(),
      uploadAttachment: vi.fn(),
      aiExtractIntake: vi.fn(),
      aiSommelier: vi.fn(),
      lookupBarcode: vi.fn(),
      aiLookupProduct: vi.fn(),
      createWishlist: vi.fn(),
    },
  };
});

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <ToastProvider>
      <QueryClientProvider client={qc}>
        <MemoryRouter>{ui}</MemoryRouter>
      </QueryClientProvider>
    </ToastProvider>,
  );
}

describe("v2 Drawers", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.purchaseBasis).mockResolvedValue([]);
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    localStorage.clear();
  });

  it("QuickTastingDrawer logs owned bottle & uses AI flavor suggest", async () => {
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([
      {
        id: "b1",
        purchase_id: "pu1",
        label_no: 1,
        status: "open",
        remaining_ml: 450,
        volume_ml: 700,
        product_id: "p1",
        product_name: "글렌알라키 15년",
        category_path: ["위스키"],
        storage_location_name: "거실 장식장",
      },
    ] as never);
    vi.mocked(api.listProducts).mockResolvedValue({
      items: [{ id: "p1", name: "글렌알라키 15년", category_path: ["위스키"] }],
      total: 1,
      next_cursor: null,
    } as never);
    vi.mocked(api.tastingTaxonomy).mockResolvedValue({
      flavors: { whisky: ["바닐라", "꿀", "셰리"] },
      tag_patterns: {},
      sensory_axes: [{ key: "body", label: "바디감", low: "가벼움", high: "묵직함" }],
    });
    vi.mocked(api.aiSuggestFlavors).mockResolvedValue({
      flavor_tags: ["셰리", "건포도"],
      sensory_profile: { body: 4 },
      provider: "openai",
      model: "gpt-4.1-mini",
    });
    vi.mocked(api.createTasting).mockResolvedValue({ id: "t1" } as never);
    vi.mocked(api.getProduct).mockResolvedValue({
      id: "p1",
      name: "글렌알라키 15년",
      category_path: ["위스키"],
    } as never);

    const onOpenChange = vi.fn();
    const u1 = wrap(
      <QuickTastingDrawer open onOpenChange={onOpenChange} target={{ bottleId: "b1" }} />,
    );

    expect(await screen.findByText("한 잔 기록")).toBeInTheDocument();
    // 맛의 세부는 접혀 있고, 펴기 전에는 추천도 태그도 보이지 않는다.
    expect(screen.queryByRole("button", { name: /AI 향미 추천/ })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: /향·맛·여운 자세히/ }));
    fireEvent.click(await screen.findByRole("button", { name: "#바닐라" }));
    fireEvent.change(screen.getByLabelText("시음 메모"), {
      target: { value: "진한 셰리와 꿀 향이 좋아요" },
    });
    expect(api.aiSuggestFlavors).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /AI 향미 추천/ }));
    expect(await screen.findByText(/향미 태그 2개를 추천/)).toBeInTheDocument();
    expect(api.aiSuggestFlavors).toHaveBeenCalledWith({
      note: "진한 셰리와 꿀 향이 좋아요",
      category_path: ["위스키"],
    });

    fireEvent.click(screen.getByRole("button", { name: "기록 저장" }));
    await waitFor(() => expect(api.createTasting).toHaveBeenCalledTimes(1));
    expect(api.createTasting).toHaveBeenCalledWith(
      expect.objectContaining({
        flavor_tags: ["바닐라", "셰리", "건포도"],
        sensory_profile: { body: 4 },
      }),
      expect.any(String),
    );
    expect(onOpenChange).toHaveBeenCalledWith(false);
    u1.unmount();

    // 병 없이 마신 한 잔도 같은 칸으로 자세히 적는다.
    wrap(<QuickTastingDrawer open onOpenChange={vi.fn()} target={{ productId: "p1" }} />);
    await screen.findByText("글렌알라키 15년");
    fireEvent.click(screen.getByRole("button", { name: /^두 잔/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "장소" }), {
      target: { value: "몰트바" },
    });
    fireEvent.click(screen.getByRole("button", { name: "누구와" }));
    fireEvent.change(screen.getByRole("textbox", { name: "함께한 사람" }), {
      target: { value: "친구" },
    });
    fireEvent.click(screen.getByRole("button", { name: /향·맛·여운 자세히/ }));
    fireEvent.change(screen.getByLabelText("향"), { target: { value: "바닐라" } });
    fireEvent.change(screen.getByLabelText("맛"), { target: { value: "꿀" } });
    fireEvent.change(screen.getByLabelText("여운"), { target: { value: "스모키" } });
    fireEvent.click(await screen.findByRole("button", { name: "바디감 5 묵직함" }));
    fireEvent.click(screen.getByRole("button", { name: "바디감 4" }));
    const typed = screen.getByLabelText("향미 태그");
    fireEvent.change(typed, { target: { value: "#훈연, 소금" } });
    fireEvent.keyDown(typed, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "#소금" }));
    fireEvent.click(screen.getByRole("button", { name: "기록 저장" }));
    await waitFor(() => expect(api.createTasting).toHaveBeenCalledTimes(2));
    expect(api.createTasting).toHaveBeenLastCalledWith(
      expect.objectContaining({
        bottle_id: null,
        product_id: "p1",
        poured_ml: 60,
        place: "몰트바",
        companions: "친구",
        nose: "바닐라",
        palate: "꿀",
        finish: "스모키",
        flavor_tags: ["훈연"],
        sensory_profile: { body: 4 },
      }),
      expect.any(String),
    );
  });

  it("QuickIntakeDrawer registers a new product with purchase and supports AI OCR", async () => {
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
    vi.mocked(api.listVendors).mockResolvedValue([
      { id: "v1", name: "보틀샵", kind: "bottle_shop", url: null, note: null, purchase_count: 1 },
    ]);
    vi.mocked(api.aiExtractIntake).mockResolvedValue({
      name: "라가불린 16년",
      name_en: "Lagavulin 16",
      producer_name: "Lagavulin",
      country: "Scotland",
      abv: "43",
      volume_ml: 700,
      quantity: 1,
      unit_paid_price: "125000",
      currency: "KRW",
      vendor_name: "보틀샵",
      duplicate_candidates: [],
      confidence: "high",
      provider: "gemini",
      model: "gemini-2.5-flash",
    });
    vi.mocked(api.createProduct).mockResolvedValue({
      id: "p-new",
      name: "라가불린 16년",
      skus: [{ id: "sku-1", volume_ml: 700 }],
    } as never);
    vi.mocked(api.uploadAttachment).mockResolvedValue({ id: "att-1" } as never);
    vi.mocked(api.createPurchase).mockResolvedValue({ id: "pu-new" } as never);

    const onOpenChange = vi.fn();
    const u1 = wrap(
      <QuickIntakeDrawer open onOpenChange={onOpenChange} prefill={{ name: "초기이름" }} />,
    );

    expect(await screen.findByText("산 술 등록 · AI 원샷 OCR")).toBeInTheDocument();
    const labelInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const imgFile = new File(["fake"], "label.jpg", { type: "image/jpeg" });
    fireEvent.change(labelInput, { target: { files: [imgFile] } });

    fireEvent.click(screen.getByRole("button", { name: "AI 분석하기" }));
    expect(await screen.findByDisplayValue("라가불린 16년")).toBeInTheDocument();

    // Exercise form fields for product & purchase details
    fireEvent.change(screen.getByPlaceholderText("GlenAllachie 15"), {
      target: { value: "Lagavulin 16" },
    });
    fireEvent.change(screen.getByPlaceholderText("46.0"), { target: { value: "43.0" } });
    fireEvent.change(screen.getByPlaceholderText("2020"), { target: { value: "2024" } });
    fireEvent.change(screen.getByPlaceholderText("Springbank"), { target: { value: "Lagavulin" } });
    fireEvent.change(screen.getByPlaceholderText("스코틀랜드"), {
      target: { value: "스코틀랜드" },
    });
    fireEvent.change(screen.getByPlaceholderText("EAN-13 / UPC"), {
      target: { value: "5000281005409" },
    });
    fireEvent.change(screen.getByPlaceholderText("셰리, 데일리"), {
      target: { value: "피트, 스모키" },
    });
    fireEvent.change(screen.getByPlaceholderText("배치 번호, 구매 이유 등"), {
      target: { value: "면세점 구입" },
    });
    fireEvent.change(screen.getByPlaceholderText("135000"), { target: { value: "125000" } });
    fireEvent.change(screen.getByPlaceholderText("150000"), { target: { value: "145000" } });
    fireEvent.change(screen.getByPlaceholderText("목록에 없으면 입력"), {
      target: { value: "신세계 면세점" },
    });
    vi.mocked(api.createVendor).mockResolvedValue({
      id: "v-new",
      name: "신세계 면세점",
      kind: "other",
      url: null,
      note: null,
      purchase_count: 0,
    });

    fireEvent.click(screen.getByRole("button", { name: "술장에 등록" }));
    await waitFor(() => expect(api.createProduct).toHaveBeenCalledTimes(1));
    expect(api.createPurchase).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
    u1.unmount();

    // Duplicate candidate match + gift toggle path
    vi.mocked(api.aiExtractIntake).mockResolvedValueOnce({
      name: "라가불린 16년",
      quantity: 1,
      currency: "KRW",
      duplicate_candidates: [{ product_id: "p-dup", name: "라가불린 16년", in_stock_count: 1 }],
      provider: "openai",
      model: "gpt-4.1-mini",
    });
    vi.mocked(api.getProduct).mockResolvedValueOnce({
      id: "p-dup",
      name: "라가불린 16년",
      skus: [{ id: "sku-dup", volume_ml: 700 }],
    } as never);

    const onOpenDup = vi.fn();
    wrap(<QuickIntakeDrawer open onOpenChange={onOpenDup} />);
    const inputs = document.querySelectorAll('input[type="file"]');
    const dupFileInput = inputs[inputs.length - 2] as HTMLInputElement;
    fireEvent.change(dupFileInput, { target: { files: [imgFile] } });
    const analyzeBtns = screen.getAllByRole("button", { name: "AI 분석하기" });
    const lastAnalyze = analyzeBtns[analyzeBtns.length - 1];
    if (lastAnalyze) fireEvent.click(lastAnalyze);
    fireEvent.click(await screen.findByRole("button", { name: /라가불린 16년/ }));
    const submitBtns = screen.getAllByRole("button", { name: "술장에 등록" });
    const lastSubmit = submitBtns[submitBtns.length - 1];
    if (lastSubmit) fireEvent.click(lastSubmit);
    await waitFor(() => expect(api.getProduct).toHaveBeenCalledWith("p-dup"));
  });

  it("SommelierDrawer recommends bottles and triggers quick pour", async () => {
    vi.mocked(api.aiSommelier).mockResolvedValue({
      summary: "비 오는 날엔 피트 위스키가 잘 어울립니다.",
      picks: [
        {
          product_id: "p1",
          bottle_id: "b1",
          product_name: "아드벡 10년",
          reason: "스모키한 피트와 바다 내음",
          serving_tip: "니트로 천천히",
        },
      ],
      provider: "claude",
      model: "claude-sonnet-4-5",
    } as never);

    const onPourBottle = vi.fn();
    wrap(<SommelierDrawer open onOpenChange={vi.fn()} onPourBottle={onPourBottle} />);

    fireEvent.click(screen.getByRole("button", { name: "비 오는 밤 묵직하고 스모키하게" }));
    fireEvent.click(screen.getByRole("button", { name: /내 술장에서 추천받기/ }));
    expect(await screen.findByText("아드벡 10년")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^한 잔$/ }));
    expect(onPourBottle).toHaveBeenCalledWith("b1", { productId: "p1" });
  });

  it("StoreScanDrawer looks up external barcode, runs AI lookup, and adds to wishlist", async () => {
    vi.mocked(api.lookupBarcode).mockResolvedValueOnce({
      barcode: "8801234567890",
      normalized: "8801234567890",
      barcode_type: "ean13",
      source: "external",
      external_suggestion: {
        name: "발베니 12년 더블우드",
        brand: "Balvenie",
        volume_ml: 700,
        abv: "40",
        source_url: "https://world.openfoodfacts.org/product/8801234567890",
      },
    } as never);
    vi.mocked(api.aiLookupProduct).mockResolvedValueOnce({
      query: "발베니 12년 더블우드",
      name_ko: "발베니 12년 더블우드",
      summary: "꿀과 바닐라 향의 부드러운 싱글몰트",
      market_price_min_krw: 95000,
      market_price_max_krw: 115000,
      sources: [],
      provider: "openai",
      model: "gpt-4.1-mini",
    } as never);
    vi.mocked(api.createWishlist).mockResolvedValueOnce({ id: "w1" } as never);

    const onRegisterPrefill = vi.fn();
    wrap(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={onRegisterPrefill} />);

    fireEvent.change(screen.getByLabelText("바코드 직접 입력"), {
      target: { value: "8801234567890" },
    });
    fireEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByText("발베니 12년 더블우드")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /AI 시세·정보 조회/ }));
    expect(await screen.findByText(/꿀과 바닐라 향의 부드러운 싱글몰트/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /위시 담기/ }));
    await waitFor(() => expect(api.createWishlist).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByRole("button", { name: /바로 등록/ }));
    expect(onRegisterPrefill).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "발베니 12년 더블우드",
        barcode: "8801234567890",
      }),
    );

    // Also test local match
    vi.mocked(api.lookupBarcode).mockResolvedValueOnce({
      barcode: "5060568320014",
      normalized: "5060568320014",
      barcode_type: "ean13",
      source: "local",
      local_match: {
        product_id: "p1",
        sku_id: "s1",
        volume_ml: 700,
        product_name: "글렌알라키 15년",
      },
    } as never);
    vi.mocked(api.getProduct).mockResolvedValueOnce({
      id: "p1",
      name: "글렌알라키 15년",
      effective_rating: "9",
      metrics: { in_stock_count: 2, avg_paid_price: "130000" },
    } as never);
    fireEvent.change(screen.getByLabelText("바코드 직접 입력"), {
      target: { value: "5060568320014" },
    });
    fireEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByText("내 술장 보유/기록 있음")).toBeInTheDocument();

    // Not-found barcode + camera start error fallback
    vi.mocked(api.lookupBarcode).mockResolvedValueOnce({
      barcode: "0000000000000",
      normalized: "0000000000000",
      barcode_type: "other",
      source: "not_found",
    } as never);
    fireEvent.change(screen.getByLabelText("바코드 직접 입력"), {
      target: { value: "0000000000000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByText(/미등록 바코드/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /카메라 스캔 시작/ }));
    expect(await screen.findByText(/카메라를 시작할 수 없습니다/)).toBeInTheDocument();
  });

  it("StoreScanDrawer compares the same SKU paid median and supported web prices", async () => {
    vi.mocked(api.purchaseBasis).mockResolvedValueOnce([
      {
        sku_id: "s1",
        volume_ml: 700,
        sample_count: 1,
        median_price: "100000",
        free_count: 0,
        missing_count: 0,
        min_price: "100000",
        min_date: null,
        min_vendor: null,
        recent_price: "100000",
        recent_date: null,
        recent_vendor: null,
      },
    ]);
    vi.mocked(api.lookupBarcode).mockResolvedValueOnce({
      barcode: "5060568320014",
      normalized: "5060568320014",
      barcode_type: "ean13",
      source: "local",
      local_match: {
        product_id: "p1",
        sku_id: "s1",
        volume_ml: 700,
        product_name: "글렌알라키 15년",
      },
    } as never);
    vi.mocked(api.getProduct).mockResolvedValueOnce({
      id: "p1",
      name: "글렌알라키 15년",
      effective_rating: "9",
      metrics: { in_stock_count: 1, avg_paid_price: "100000" },
      sku_summaries: [
        { sku_id: "s1", volume_ml: 700, metrics: { in_stock_count: 1, avg_paid_price: "100000" } },
      ],
    } as never);

    wrap(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("바코드 직접 입력"), {
      target: { value: "5060568320014" },
    });
    fireEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByText("글렌알라키 15년")).toBeInTheDocument();

    const priceInput = screen.getByLabelText(/매장 판매가/);
    fireEvent.change(priceInput, { target: { value: "85000" } });
    expect(await screen.findByText(/같은 규격 중앙값보다 15% 저렴/)).toBeInTheDocument();

    fireEvent.change(priceInput, { target: { value: "102000" } });
    expect(screen.getByText(/중앙값 수준/)).toBeInTheDocument();

    fireEvent.change(priceInput, { target: { value: "130000" } });
    expect(screen.getByText(/같은 규격 중앙값보다 30% 비쌈/)).toBeInTheDocument();

    // AI range verdict branches + sources + web search badge
    vi.mocked(api.lookupBarcode).mockResolvedValueOnce({
      barcode: "9999999999999",
      normalized: "9999999999999",
      barcode_type: "ean13",
      source: "not_found",
    } as never);
    vi.mocked(api.aiLookupProduct).mockResolvedValueOnce({
      query: "9999999999999",
      name_ko: "미등록 위스키",
      summary: "시세 요약",
      volume_ml: 700,
      price_evidence: "matched",
      search_status: "ok",
      searched_at: "2026-12-01T00:00:00Z",
      market_price_min_krw: 100000,
      market_price_max_krw: 150000,
      used_web_search: true,
      sources: [
        {
          title: "공식몰",
          url: "https://shop.example.com/item",
          domain: "shop.example.com",
          matched_price: true,
        },
        { title: "잘못된링크", url: "javascript:alert(1)", domain: "bad" },
      ],
      provider: "openai",
      model: "gpt-4.1-mini",
    } as never);
    fireEvent.change(screen.getByLabelText("바코드 직접 입력"), {
      target: { value: "9999999999999" },
    });
    fireEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByText(/미등록 바코드/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("매장 규격 (ml)"), { target: { value: "700" } });
    fireEvent.click(screen.getByRole("button", { name: /AI 시세·정보 조회/ }));
    expect(await screen.findByText("웹 검색 근거 포함")).toBeInTheDocument();
    expect(screen.getByText("공식몰")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/매장 판매가/), { target: { value: "80000" } });
    expect(screen.getByText(/확인 가격 하단 미만/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/매장 판매가/), { target: { value: "120000" } });
    expect(screen.getByText(/확인 가격 범위 안/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/매장 판매가/), { target: { value: "180000" } });
    expect(screen.getByText(/확인 가격 상단 초과/)).toBeInTheDocument();
  });

  it("QuickIntakeDrawer supports FX purchase, receipt upload, and EditTastingModal saves edits", async () => {
    vi.mocked(api.listCategories).mockResolvedValue({ items: [], max_depth: 0, depth_limit: 4 });
    vi.mocked(api.listVendors).mockResolvedValue([]);
    vi.mocked(api.createProduct).mockResolvedValueOnce({
      id: "p-fx",
      skus: [{ id: "sku-fx", volume_ml: 700 }],
    } as never);
    vi.mocked(api.createPurchase).mockResolvedValueOnce({ id: "pu-fx" } as never);
    vi.mocked(api.uploadAttachment).mockRejectedValueOnce(new Error("upload-err"));

    const onOpenChange = vi.fn();
    const uIntake = wrap(<QuickIntakeDrawer open onOpenChange={onOpenChange} />);
    fireEvent.change(screen.getByLabelText("제품명 *"), { target: { value: "야마자키 12년" } });
    fireEvent.click(screen.getByRole("button", { name: /외화 구매/ }));
    fireEvent.change(screen.getByLabelText("통화"), { target: { value: "JPY" } });
    fireEvent.change(screen.getByLabelText("외화 단가"), { target: { value: "15000" } });
    fireEvent.change(screen.getByLabelText("환율 (원)"), { target: { value: "9.2" } });
    expect(screen.getByText(/환산 138,000원/)).toBeInTheDocument();

    const fileInputs = document.querySelectorAll('input[type="file"]');
    const receiptInput = fileInputs[1] as HTMLInputElement;
    fireEvent.change(receiptInput, {
      target: { files: [new File(["rcpt"], "receipt.jpg", { type: "image/jpeg" })] },
    });

    fireEvent.click(screen.getByRole("button", { name: "술장에 등록" }));
    await waitFor(() =>
      expect(api.createPurchase).toHaveBeenCalledWith(
        expect.objectContaining({
          currency: "JPY",
          fx_rate: "9.2",
          foreign_unit_price: "15000",
          unit_paid_price: "138000",
        }),
        expect.stringMatching(/^[0-9a-f]+-purchase$/),
      ),
    );
    expect(await screen.findByText(/영수증 사진 업로드에 실패했습니다/)).toBeInTheDocument();
    uIntake.unmount();

    // EditTastingModal update flow
    vi.mocked(api.updateTasting).mockResolvedValueOnce({ id: "t-edit" } as never);
    const onClose = vi.fn();
    const onSaved = vi.fn();
    wrap(
      <EditTastingModal
        tasting={
          {
            id: "t-edit",
            product_id: "p1",
            product_name: "글렌알라키 15년",
            tasted_on: "2026-11-20",
            poured_ml: 30,
            rating: 8,
            place: "집",
            companions: "혼술",
            nose: "바닐라",
            palate: "꿀",
            finish: "오크",
            note: "기존 메모",
            flavor_tags: ["셰리", "꿀"],
          } as never
        }
        onClose={onClose}
        onSaved={onSaved}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /^날짜/ }));
    fireEvent.change(screen.getByLabelText("시음 날짜"), { target: { value: "2026-11-21" } });
    fireEvent.change(screen.getByLabelText("마신 양 (ml)"), { target: { value: "45" } });
    // 적어 둔 향과 맛이 있으면 접지 않고 보여 준다.
    fireEvent.change(screen.getByLabelText("향"), { target: { value: "꿀" } });
    fireEvent.change(screen.getByLabelText("맛"), { target: { value: "셰리" } });
    fireEvent.change(screen.getByLabelText("여운"), { target: { value: "길다" } });
    fireEvent.click(screen.getByRole("button", { name: "장소 집" }));
    fireEvent.change(screen.getByRole("textbox", { name: "장소" }), { target: { value: "바" } });
    fireEvent.click(screen.getByRole("button", { name: "누구와 혼술" }));
    fireEvent.change(screen.getByRole("textbox", { name: "함께한 사람" }), {
      target: { value: "친구" },
    });
    fireEvent.change(screen.getByLabelText("시음 메모"), { target: { value: "수정된 메모" } });
    fireEvent.click(screen.getByRole("button", { name: "#꿀" }));
    fireEvent.change(screen.getByLabelText("향미 태그"), { target: { value: "초콜릿" } });
    fireEvent.blur(screen.getByLabelText("향미 태그"));
    fireEvent.click(screen.getByRole("button", { name: "수정 저장" }));
    await waitFor(() =>
      expect(api.updateTasting).toHaveBeenCalledWith(
        "t-edit",
        expect.objectContaining({
          tasted_on: "2026-11-21",
          poured_ml: 45,
          nose: "꿀",
          palate: "셰리",
          finish: "길다",
          place: "바",
          companions: "친구",
          note: "수정된 메모",
          flavor_tags: ["셰리", "초콜릿"],
        }),
      ),
    );
    expect(vi.mocked(api.updateTasting).mock.calls[0]?.[1]).not.toHaveProperty("rating");
    expect(onSaved).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("handles EditTastingModal error and QuickIntakeDrawer duplicate FX validation", async () => {
    // EditTastingModal error branch + null tasting
    vi.mocked(api.updateTasting).mockRejectedValueOnce(new Error("upd-fail"));
    const uEditErr = wrap(
      <EditTastingModal
        tasting={
          { id: "t-e2", product_id: "p1", product_name: "테스트", tasted_on: "2026-11-20" } as never
        }
        onClose={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText("시음 메모"), { target: { value: "수정" } });
    fireEvent.click(screen.getByRole("button", { name: "수정 저장" }));
    expect(await screen.findByText("시음 수정에 실패했습니다")).toBeInTheDocument();
    uEditErr.unmount();

    // QuickIntakeDrawer FX validation error + duplicate candidate existing product flow
    vi.mocked(api.listCategories).mockResolvedValue({ items: [], max_depth: 0, depth_limit: 4 });
    vi.mocked(api.listVendors).mockResolvedValue([]);
    vi.mocked(api.aiExtractIntake).mockResolvedValueOnce({
      provider: "openai",
      name: "기존 위스키",
      duplicate_candidates: [{ product_id: "p-dup", name: "기존 위스키", in_stock_count: 1 }],
    } as never);
    vi.mocked(api.getProduct).mockResolvedValueOnce({
      id: "p-dup",
      skus: [{ id: "sku-dup", volume_ml: 700 }],
    } as never);
    vi.mocked(api.createPurchase).mockResolvedValueOnce({ id: "pu-dup" } as never);
    const uDup = wrap(<QuickIntakeDrawer open onOpenChange={vi.fn()} />);
    const dupInputs = document.querySelectorAll('input[type="file"]');
    fireEvent.change(dupInputs[0] as HTMLInputElement, {
      target: { files: [new File(["lbl"], "label.jpg", { type: "image/jpeg" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: "AI 분석하기" }));
    const dupBtn = await screen.findByRole("button", { name: /기존 위스키 \(보유 1병\)/ });
    fireEvent.click(dupBtn);
    expect(screen.getByLabelText("규격 용량 (ml)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /외화 구매/ }));
    fireEvent.change(screen.getByLabelText("외화 단가"), { target: { value: "10000" } });
    fireEvent.click(screen.getByRole("button", { name: "술장에 등록" }));
    expect((await screen.findAllByText(/환율이 필요합니다/)).length).toBeGreaterThanOrEqual(1);
    fireEvent.change(screen.getByLabelText("환율 (원)"), { target: { value: "9.5" } });
    fireEvent.click(screen.getByRole("button", { name: "술장에 등록" }));
    await waitFor(() => expect(api.createPurchase).toHaveBeenCalled());
    uDup.unmount();
  });

  it("handles drawer validation and error branches cleanly", async () => {
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([]);
    vi.mocked(api.listProducts).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.tastingTaxonomy).mockResolvedValue({
      flavors: {},
      tag_patterns: {},
      sensory_axes: [],
    });

    const u1 = wrap(<QuickTastingDrawer open onOpenChange={vi.fn()} />);
    expect(await screen.findByText(/보유한 병이 없습니다/)).toBeInTheDocument();
    const form = document.querySelector("form");
    if (form) fireEvent.submit(form);
    expect(await screen.findByText("무엇을 마셨는지 먼저 골라 주세요")).toBeInTheDocument();
    u1.unmount();

    // Sommelier pairing input + open_only checkbox + error toast
    vi.mocked(api.aiSommelier).mockRejectedValueOnce(new Error("fail"));
    const u2 = wrap(<SommelierDrawer open onOpenChange={vi.fn()} onPourBottle={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("안주 · 식사 페어링"), {
      target: { value: "다크 초콜릿" },
    });
    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);
    fireEvent.click(screen.getByRole("button", { name: /내 술장에서 추천받기/ }));
    expect(await screen.findByText("소믈리에 추천에 실패했습니다")).toBeInTheDocument();
    u2.unmount();

    // QuickIntakeDrawer gift toggle, addPurchase toggle, addSku on existing product, and error toast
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
    vi.mocked(api.listVendors).mockResolvedValue([
      { id: "v1", name: "보틀샵", kind: "bottle_shop", url: null, note: null, purchase_count: 1 },
    ]);
    vi.mocked(api.createProduct).mockRejectedValueOnce(new Error("save-fail"));
    const u4 = wrap(<QuickIntakeDrawer open onOpenChange={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("제품명 *"), { target: { value: "테스트 위스키" } });
    fireEvent.change(screen.getByLabelText("주종"), { target: { value: "c1" } });
    const checkboxes = screen.getAllByRole("checkbox");
    // Toggle gift checkbox & purchase checkbox
    if (checkboxes[1]) fireEvent.click(checkboxes[1]);
    if (checkboxes[0]) fireEvent.click(checkboxes[0]);
    if (checkboxes[0]) fireEvent.click(checkboxes[0]);
    fireEvent.click(screen.getByRole("button", { name: "술장에 등록" }));
    expect(await screen.findByText("등록에 실패했습니다")).toBeInTheDocument();
    u4.unmount();
  });
});
