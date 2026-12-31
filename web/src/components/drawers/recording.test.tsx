import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  api,
  type DrinkableBottleItem,
  type IntakeExtractResult,
  type ProductItem,
  type ProductLookupResult,
  type PurchaseItem,
  type TastingItem,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import * as scanner from "@/barcode/scanner";
import { ToastProvider } from "@/components/ui/Toast";
import { FOREIGN_CURRENCIES } from "@/domain/purchaseFx";
import { OFFLINE_MESSAGE } from "@/lib/recordDraft";
import { EditTastingModal } from "./EditTastingModal";
import { PurchaseDrawer } from "./PurchaseDrawer";
import { QuickIntakeDrawer } from "./QuickIntakeDrawer";
import { QuickTastingDrawer } from "./QuickTastingDrawer";
import { StoreScanDrawer } from "./StoreScanDrawer";
import type { TastingTarget } from "./tastingForm";

const product = {
  id: "p1",
  name: "표본",
  skus: [{ id: "s1", volume_ml: 700 }],
  category_path: ["위스키"],
} as ProductItem;
const bottle = {
  id: "b1",
  label_no: 1,
  product_id: "p1",
  product_name: "표본",
  volume_ml: 700,
  status: "open",
  remaining_ml: 700,
} as DrinkableBottleItem;
const stamp = "2026-12-01T00:00:00Z";
const purchase = {
  id: "pu1",
  sku_id: "s1",
  quantity: 1,
  currency: "KRW",
  purchased_on: "2026-12-01",
  unit_paid_price: "0",
  updated_at: stamp,
} as PurchaseItem;
const tasting = {
  id: "t1",
  bottle_id: "b1",
  product_id: "p1",
  product_name: "표본",
  poured_ml: 30,
  rating: 6,
  tasted_on: "2026-12-01",
  note: "기존",
  flavor_tags: ["과일"],
  updated_at: stamp,
} as TastingItem;

function pending<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

function show(element: ReactNode, user = "u1") {
  const qc = createQueryClient();
  qc.setQueryData(["auth", "me"], { id: user });
  return {
    ...render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>{element}</ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
    qc,
  };
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
function file(index = 0) {
  const input = document.querySelectorAll<HTMLInputElement>('input[type="file"]')[index];
  if (!input) throw new Error("Missing file input");
  fireEvent.change(input, {
    target: { files: [new File(["mock"], "sample.jpg", { type: "image/jpeg" })] },
  });
}
function intake() {
  return show(<QuickIntakeDrawer open onOpenChange={vi.fn()} />);
}
function pour(user = "u1", target: TastingTarget = { bottleId: "b1" }, onClose = vi.fn()) {
  return show(<QuickTastingDrawer open target={target} onOpenChange={onClose} />, user);
}
/** 고른 병을 읽어 와야 저장할 수 있다. */
async function bottleReady() {
  await screen.findByRole("option", { name: /열린 병 #1/ });
}
async function pick(name: string | RegExp) {
  fireEvent.click(await screen.findByRole("button", { name }));
}

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(api, "listCategories").mockResolvedValue({ items: [], max_depth: 0, depth_limit: 8 });
  vi.spyOn(api, "listVendors").mockResolvedValue([]);
  vi.spyOn(api, "listDrinkableBottles").mockResolvedValue([bottle]);
  vi.spyOn(api, "tastingTaxonomy").mockResolvedValue({
    flavors: {},
    tag_patterns: {},
    sensory_axes: [],
  });
  vi.spyOn(api, "listProducts").mockResolvedValue({ items: [product], next_cursor: null });
  vi.spyOn(api, "getProduct").mockResolvedValue(product);
  vi.spyOn(api, "purchaseBasis").mockResolvedValue([]);
  vi.spyOn(api, "createProduct").mockResolvedValue(product);
  vi.spyOn(api, "createPurchase").mockResolvedValue(purchase);
  vi.spyOn(api, "createTasting").mockResolvedValue(tasting);
  vi.spyOn(api, "uploadAttachment").mockResolvedValue({ id: "att1" } as never);
});
afterEach(() => {
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("등록 스냅샷과 재시도", () => {
  it("제품 응답이 유실되면 복구 안내로 이동하며 재진입 후에도 같은 키로 확인한다", async ({
    onTestFinished,
  }) => {
    vi.mocked(api.createProduct).mockRejectedValueOnce(new TypeError("lost response"));
    const scroll = vi.fn();
    const original = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
    Object.defineProperty(Element.prototype, "scrollIntoView", {
      value: scroll,
      configurable: true,
    });
    onTestFinished(() => {
      if (original) Object.defineProperty(Element.prototype, "scrollIntoView", original);
      else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    });
    const first = intake();
    enter("제품명 *", "표본");
    enter("병수", "2");
    expect(screen.getByLabelText("병당 실구매가 (원)")).toHaveAccessibleDescription(
      /미기록, 0원은 무료/,
    );
    expect(screen.getByLabelText("병당 정가 (원)")).toHaveAccessibleDescription(/정가는 선택/);
    click("술장에 등록");
    const alert = await screen.findByText(/이전 요청의 저장 결과/);
    expect(scroll.mock.contexts).toContain(alert.closest('[role="alert"]'));
    first.unmount();
    intake();
    expect(screen.getByLabelText("제품명 *")).toHaveValue("표본");
    click("이전 요청 다시 확인");
    await waitFor(() => expect(api.createPurchase).toHaveBeenCalledTimes(1));
    const [a, b] = vi.mocked(api.createProduct).mock.calls;
    expect(a).toEqual(b);
    expect(a?.[1]).toMatch(/^[a-f0-9]{32}-product$/);
    expect(api.createPurchase).toHaveBeenCalledWith(
      expect.objectContaining({ quantity: 2, sku_id: "s1" }),
      expect.stringMatching(/-purchase$/),
    );
    expect(localStorage.length).toBe(0);
  });
  it("구매 응답만 잃었을 때 새로고침 후 제품·구매처·규격은 재생성하지 않고 동일 구매 요청만 보낸다", async () => {
    vi.spyOn(api, "createVendor").mockResolvedValue({ id: "v1", name: "시내" } as never);
    vi.mocked(api.createPurchase).mockRejectedValueOnce(new Error("timeout"));
    const first = intake();
    enter("제품명 *", "표본");
    enter("새 구매처명", "시내");
    enter("병당 실구매가 (원)", "42000");
    click("술장에 등록");
    await screen.findByText(/이전 요청의 저장 결과/);
    first.unmount();
    intake();
    expect(screen.getByText(/이미 저장한 제품/)).toHaveTextContent("표본");
    click("술장에 등록");
    await waitFor(() => expect(api.createPurchase).toHaveBeenCalledTimes(2));
    expect(api.createProduct).toHaveBeenCalledTimes(1);
    expect(api.createVendor).toHaveBeenCalledTimes(1);
    expect(api.getProduct).not.toHaveBeenCalled();
    const [firstRequest, retry] = vi.mocked(api.createPurchase).mock.calls;
    expect(retry).toEqual(firstRequest);
    expect(retry?.[0].vendor_id).toBe("v1");
  });
  it("구매가 거절된 뒤 용량을 바꾸면 그 규격과 새 키로 재시도하고 구매처는 유지한다", async () => {
    vi.spyOn(api, "createVendor").mockResolvedValue({ id: "v1", name: "시내" } as never);
    vi.spyOn(api, "addSku").mockResolvedValue({ id: "s2", volume_ml: 1000 } as never);
    vi.mocked(api.createPurchase).mockRejectedValueOnce(
      new ApiError({ status: 422, detail: "다시 입력" }),
    );
    intake();
    enter("제품명 *", "표본");
    enter("새 구매처명", "시내");
    click("술장에 등록");
    await screen.findByText("다시 입력");
    enter("규격 용량 (ml)", "1000");
    click("술장에 등록");
    await waitFor(() => expect(api.createPurchase).toHaveBeenCalledTimes(2));
    expect(api.addSku).toHaveBeenCalledWith("p1", { volume_ml: 1000, barcode: null });
    const [a, b] = vi.mocked(api.createPurchase).mock.calls;
    expect(a?.[0].sku_id).toBe("s1");
    expect(b?.[0]).toMatchObject({ sku_id: "s2", vendor_id: "v1" });
    expect(a?.[1]).not.toBe(b?.[1]);
    expect(api.createVendor).toHaveBeenCalledTimes(1);
    expect(api.createProduct).toHaveBeenCalledTimes(1);
  });
  it("제품 상세의 새 규격 구매도 재시도 키와 진행 단계를 보존한다", async () => {
    vi.spyOn(api, "addSku").mockResolvedValue({ id: "s2", volume_ml: 750 } as never);
    vi.mocked(api.createPurchase).mockRejectedValueOnce(new Error("timeout"));
    const showDrawer = () =>
      show(<PurchaseDrawer product={product} onClose={vi.fn()} onSaved={vi.fn()} />);
    const first = showDrawer();
    enter("용량 (SKU)", "");
    enter("새 용량 (ml)", "750");
    click("구매 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    first.unmount();
    showDrawer();
    click("이전 요청 다시 확인");
    await screen.findByText("구매 기록과 병을 추가했습니다");
    expect(api.addSku).toHaveBeenCalledTimes(1);
    const [a, b] = vi.mocked(api.createPurchase).mock.calls;
    expect(a?.[0].sku_id).toBe("s2");
    expect(b).toEqual(a);
  });
  it("영수증은 구매에만 연결하고 촬영한 파일은 초안에 담지 않는다", async () => {
    intake();
    enter("제품명 *", "표본");
    file(1);
    expect(JSON.stringify(localStorage)).not.toContain("sample.jpg");
    click("술장에 등록");
    await waitFor(() => expect(api.uploadAttachment).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(api.uploadAttachment).mock.calls[0]?.[0];
    expect(payload?.get("purchase_id")).toBe("pu1");
    expect(payload?.get("product_id")).toBeNull();
    expect(payload?.get("kind")).toBe("receipt");
  });
  it("제품 생성 중 계정이 바뀌면 다음 단계를 진행하지 않는다", async () => {
    const waiting = pending<ProductItem>();
    vi.mocked(api.createProduct).mockReturnValueOnce(waiting.promise);
    const view = intake();
    enter("제품명 *", "표본");
    click("술장에 등록");
    await waitFor(() => expect(api.createProduct).toHaveBeenCalledTimes(1));
    await act(async () => {
      view.qc.setQueryData(["auth", "me"], { id: "u2" });
      localStorage.clear();
      waiting.resolve(product);
    });
    await waitFor(() => expect(view.qc.isMutating()).toBe(0));
    expect(api.createPurchase).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
  });
  it("영수증만 첨부한 채 구매를 제외하면 제품 저장 전에 안내한다", async () => {
    intake();
    enter("제품명 *", "표본");
    file(1);
    fireEvent.click(screen.getByLabelText(/구매 기록 함께 등록/));
    click("술장에 등록");
    expect(await screen.findByText(/영수증은 구매 기록과 함께/)).toBeInTheDocument();
    expect(api.createProduct).not.toHaveBeenCalled();
  });
});

describe("OCR의 통화와 금액", () => {
  it.each(
    FOREIGN_CURRENCIES,
  )("%s 금액은 환율 확인 전 제출하지 않으며 원화 정가로 복사하지 않는다", async (currency) => {
    vi.spyOn(api, "aiExtractIntake").mockResolvedValue({
      provider: "openai",
      name: "표본",
      currency,
      unit_paid_price: "95",
      unit_list_price: "100",
    } as IntakeExtractResult);
    intake();
    file();
    click("AI 분석하기");
    expect(await screen.findByLabelText("외화 단가")).toHaveValue(95);
    expect(screen.getByLabelText("통화")).toHaveValue(currency);
    expect(screen.getByLabelText("병당 정가 (원)")).toHaveValue(null);
    expect(screen.getByLabelText("병당 실구매가 (원)")).toHaveValue(null);
    click("술장에 등록");
    expect(api.createProduct).not.toHaveBeenCalled();
    enter("환율 (원)", "9.123456");
    click("술장에 등록");
    await waitFor(() =>
      expect(api.createPurchase).toHaveBeenCalledWith(
        expect.objectContaining({
          currency,
          foreign_unit_price: "95",
          fx_rate: "9.123456",
          unit_paid_price: "867",
          unit_list_price: null,
        }),
        expect.any(String),
      ),
    );
  });
  it("OCR 도중 사용자가 수정한 제품명은 늦게 도착한 결과로 덮지 않는다", async () => {
    const result = pending<IntakeExtractResult>();
    vi.spyOn(api, "aiExtractIntake").mockReturnValue(result.promise);
    intake();
    file();
    click("AI 분석하기");
    await waitFor(() => expect(api.aiExtractIntake).toHaveBeenCalled());
    enter("제품명 *", "직접 수정");
    await act(async () => result.resolve({ name: "과거 분석" } as IntakeExtractResult));
    expect(screen.getByLabelText("제품명 *")).toHaveValue("직접 수정");
  });
});

describe("시음 대상과 작성 중 입력", () => {
  it("창을 열거나 술만 고르고 닫으면 초안을 남기지 않으며 계정·진입 대상별로 복원한다", async () => {
    const generic = pour("u1", {});
    await pick(/^표본/);
    expect(screen.getByLabelText("시음 메모")).toHaveValue("");
    click("취소");
    expect(localStorage.length).toBe(0);
    generic.unmount();

    const written = pour("u1", {});
    await pick(/^표본/);
    enter("시음 메모", "기본 초안");
    written.unmount();
    const direct = pour();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("");
    await bottleReady();
    enter("시음 메모", "병별 초안");
    click("기록 저장");
    await screen.findByText("시음 기록을 저장했습니다");
    direct.unmount();
    const another = pour("u2", {});
    expect(screen.queryByLabelText("시음 메모")).toBeNull();
    another.unmount();
    pour("u1", {});
    expect(screen.getByLabelText("시음 메모")).toHaveValue("기본 초안");
    click("초안 초기화");
    click("계속 작성");
    expect(screen.getByLabelText("시음 메모")).toHaveValue("기본 초안");
    click("초안 초기화");
    click("초안 지우기");
    expect(screen.getByRole("searchbox", { name: "술 찾기" })).toBeInTheDocument();
    expect(localStorage.length).toBe(0);
  });
  it("시음 응답 유실 후 바뀐 입력은 자동 제출하지 않고 원본 요청을 재사용한다", async () => {
    vi.mocked(api.createTasting).mockRejectedValueOnce(new Error("timeout"));
    const first = pour();
    await bottleReady();
    enter("시음 메모", "기존");
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    enter("시음 메모", "새 입력");
    first.unmount();
    const closed = vi.fn();
    pour("u1", { bottleId: "b1" }, closed);
    expect(screen.getByRole("button", { name: "기록 저장" })).toBeDisabled();
    click("이전 요청 다시 확인");
    await screen.findByText(/먼저 보낸 기록은 저장/);
    expect(closed).not.toHaveBeenCalled();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("새 입력");
    const [one, two] = vi.mocked(api.createTasting).mock.calls;
    expect(one).toEqual(two);
    expect(one?.[0].note).toBe("기존");
    click("현재 입력을 새 기록으로 준비");
    await bottleReady();
    click("기록 저장");
    await waitFor(() => expect(api.createTasting).toHaveBeenCalledTimes(3));
    expect(vi.mocked(api.createTasting).mock.calls[2]?.[1]).not.toBe(one?.[1]);
    expect(vi.mocked(api.createTasting).mock.calls[2]?.[0].note).toBe("새 입력");
  });
  it("닫아도 답을 못 받은 요청은 남겨 다음에 이어서 확인한다", async () => {
    vi.mocked(api.createTasting).mockRejectedValueOnce(new Error("timeout"));
    const first = pour();
    await bottleReady();
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    click("취소");
    first.unmount();
    pour();
    click("이전 요청 다시 확인");
    await screen.findByText("시음 기록을 저장했습니다");
    const [one, two] = vi.mocked(api.createTasting).mock.calls;
    expect(one).toEqual(two);
    expect(localStorage.length).toBe(0);
  });
  it("시음 저장 중 작성한 메모를 지우거나 닫지 않는다", async () => {
    const waiting = pending<TastingItem>();
    vi.mocked(api.createTasting).mockReturnValueOnce(waiting.promise);
    const close = vi.fn();
    pour("u1", { bottleId: "b1" }, close);
    await bottleReady();
    enter("시음 메모", "첫 요청");
    click("기록 저장");
    await waitFor(() => expect(api.createTasting).toHaveBeenCalled());
    enter("시음 메모", "뒤늦은 추가");
    await act(async () => waiting.resolve(tasting));
    expect(await screen.findByText(/먼저 보낸 기록은 저장/)).toBeInTheDocument();
    expect(close).not.toHaveBeenCalled();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("뒤늦은 추가");
  });
  it("시음 저장 중 다른 탭이 바꾼 초안을 삭제하지 않는다", async () => {
    const waiting = pending<TastingItem>();
    vi.mocked(api.createTasting).mockReturnValueOnce(waiting.promise);
    pour();
    await bottleReady();
    click("기록 저장");
    await waitFor(() => expect(api.createTasting).toHaveBeenCalled());
    const key = localStorage.key(0) ?? "";
    const other = JSON.parse(localStorage.getItem(key) ?? "");
    other.revision = "later";
    other.fields.note = "다른 탭";
    localStorage.setItem(key, JSON.stringify(other));
    await act(async () => waiting.resolve(tasting));
    expect(await screen.findByText(/다른 탭에서 이 초안을 바꿨습니다/)).toBeInTheDocument();
    click("최신 초안 불러오기");
    expect(screen.getByLabelText("시음 메모")).toHaveValue("다른 탭");
  });
  it("오프라인 저장 후 취소하고 연결을 복구해도 지연 요청을 보내지 않는다", async () => {
    const view = pour();
    await bottleReady();
    enter("시음 메모", "연결 뒤 직접 저장");
    onlineManager.setOnline(false);
    click("기록 저장");
    expect(await screen.findByText(OFFLINE_MESSAGE)).toBeInTheDocument();
    click("취소");
    expect(view.qc.getMutationCache().getAll()).toHaveLength(0);
    view.unmount();
    await act(async () => onlineManager.setOnline(true));
    expect(api.createTasting).not.toHaveBeenCalled();
    pour();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("연결 뒤 직접 저장");
  });
  it("오프라인에서 저장을 눌렀다면 양만 고른 입력도 말한 대로 보관한다", async () => {
    const view = pour();
    await bottleReady();
    click(/^두 잔/);
    onlineManager.setOnline(false);
    click("기록 저장");
    expect(await screen.findByText(OFFLINE_MESSAGE)).toBeInTheDocument();
    click("취소");
    view.unmount();
    await act(async () => onlineManager.setOnline(true));
    pour();
    await bottleReady();
    expect(screen.getByLabelText("마신 양 (ml)")).toHaveValue(60);
  });
  it("같은 술의 병이 100개를 넘어도 지정한 병을 따로 읽어 그 병으로 저장한다", async () => {
    const first = Array.from({ length: 100 }, (_, i) => ({
      ...bottle,
      id: `id-${i}`,
      label_no: i + 1,
    }));
    const target = { ...bottle, id: "late", label_no: 101, remaining_ml: null };
    vi.mocked(api.listDrinkableBottles).mockImplementation(async (params) =>
      params?.bottle_id === "late" ? [target] : first,
    );
    pour("u1", { bottleId: "late" });
    expect(await screen.findByRole("option", { name: /#101 · 잔량 미기록/ })).toBeInTheDocument();
    await screen.findByRole("option", { name: /#100/ });
    expect(screen.getByLabelText("어느 병")).toHaveValue("late");
    click("기록 저장");
    await waitFor(() =>
      expect(api.createTasting).toHaveBeenCalledWith(
        expect.objectContaining({ bottle_id: "late", product_id: null }),
        expect.any(String),
      ),
    );
  });
  it("병 없이 연 술은 장소부터 묻고 병 없는 기록으로 저장한다", async () => {
    vi.spyOn(api, "listTastings").mockResolvedValue({
      items: [
        { ...tasting, place: "단골 바" },
        { ...tasting, id: "t0", place: "집" },
      ],
      next_cursor: null,
    });
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([]);
    pour("u1", { productId: "p1" });
    expect(await screen.findByText("표본")).toBeInTheDocument();
    expect(api.getProduct).toHaveBeenCalledWith("p1");
    expect(screen.queryByLabelText("어느 병")).toBeNull();
    click("단골 바");
    click("기록 저장");
    await waitFor(() =>
      expect(api.createTasting).toHaveBeenCalledWith(
        expect.objectContaining({ bottle_id: null, product_id: "p1", place: "단골 바" }),
        expect.any(String),
      ),
    );
    expect(vi.mocked(api.createTasting).mock.calls[0]?.[0]).not.toHaveProperty(
      "bottle_remaining_ml",
    );
  });
  it("메모 하나만 수정하면 충돌 기준 시각과 메모만 보내고 409 때 편집 내용을 보존한다", async () => {
    vi.spyOn(api, "updateTasting").mockRejectedValueOnce(
      new ApiError({
        status: 409,
        type: "https://sooljang.local/errors/stale-version",
        detail: "갱신 필요",
      }),
    );
    const close = vi.fn();
    show(<EditTastingModal tasting={tasting} onClose={close} />);
    enter("시음 메모", "변경");
    click("수정 저장");
    await screen.findByText(/다른 곳에서 이 시음이 변경/);
    expect(api.updateTasting).toHaveBeenCalledWith("t1", {
      note: "변경",
      if_unmodified_since: stamp,
    });
    expect(close).not.toHaveBeenCalled();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("변경");
    click("내 수정 취소하고 최신 목록 보기");
    expect(close).toHaveBeenCalledOnce();
  });
  it("예전 창에서 고치던 초안은 바꾼 칸만 그대로 보내고, 그때 없던 감각 점수는 건드리지 않는다", async () => {
    const scored = { ...tasting, sensory_profile: { finish: 2, body: 4 } } as TastingItem;
    // v2.0.3 의 칸 그대로. 태그는 쉼표로 이은 글이었고 감각 점수 칸은 없었다.
    const values = {
      tastedOn: "2026-12-01",
      pouredMl: "30",
      rating: 6,
      place: "",
      companions: "",
      nose: "",
      palate: "",
      finish: "",
      note: "기존",
      flavorTagsText: "과일",
    };
    const fields = { ...values, note: "고치던 말", flavorTagsText: "과일, #꿀" };
    localStorage.setItem(
      "sooljang.draft.entry.u1.edit-tasting.t1",
      JSON.stringify({
        revision: "r1",
        fields,
        pending: { key: "k1", fields },
        progress: { values, updatedAt: stamp },
        savedEarlier: false,
      }),
    );
    vi.spyOn(api, "updateTasting").mockResolvedValue(scored);
    show(<EditTastingModal tasting={scored} onClose={vi.fn()} />);
    expect(screen.getByLabelText("시음 메모")).toHaveValue("고치던 말");
    expect(screen.getByRole("button", { name: "#꿀" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("button", { name: /현재 입력으로 다시 수정/ })).toBeNull();
    click("이전 요청 다시 확인");
    await screen.findByText("시음 기록을 수정했습니다");
    expect(api.updateTasting).toHaveBeenCalledExactlyOnceWith("t1", {
      note: "고치던 말",
      flavor_tags: ["과일", "꿀"],
      if_unmodified_since: stamp,
    });
  });
  it("시음 사진 실패 시 시음은 정상 저장으로 마친다", async () => {
    vi.mocked(api.uploadAttachment).mockRejectedValueOnce(new Error("failed"));
    pour();
    await bottleReady();
    file();
    click("기록 저장");
    await screen.findByText(/시음은 저장되었으나/);
    expect(localStorage.length).toBe(0);
    expect(vi.mocked(api.uploadAttachment).mock.calls[0]?.[0].get("tasting_session_id")).toBe("t1");
  });
});

describe("매장 바코드 비교", () => {
  it("1000ml 판매가를 같은 규격과만 비교하고 기존 규격의 구매로 연결한다", async () => {
    const code = "5060568320014";
    const found = {
      ...product,
      vintage: 2019,
      age_years: "15.0",
      skus: [
        { id: "s1", volume_ml: 350 },
        { id: "s2", volume_ml: 1000, barcode: code },
      ],
      metrics: { avg_paid_price: "65000", in_stock_count: 2 },
      sku_summaries: [
        { sku_id: "s1", metrics: { avg_paid_price: "30000", in_stock_count: 1 } },
        { sku_id: "s2", metrics: { avg_paid_price: "100000", in_stock_count: 1 } },
      ],
    } as ProductItem;
    vi.mocked(api.getProduct).mockResolvedValue(found);
    const basis = {
      sample_count: 1,
      free_count: 1,
      missing_count: 2,
      min_date: null,
      min_vendor: null,
      recent_date: null,
      recent_vendor: null,
    };
    vi.mocked(api.purchaseBasis).mockResolvedValue([
      {
        ...basis,
        sku_id: "s1",
        volume_ml: 350,
        median_price: "30000",
        min_price: "30000",
        recent_price: "30000",
      },
      {
        ...basis,
        sku_id: "s2",
        volume_ml: 1000,
        median_price: "100000",
        min_price: "100000",
        recent_price: "100000",
      },
    ]);
    vi.spyOn(api, "lookupBarcode").mockResolvedValue({
      barcode: code,
      source: "local",
      local_match: { product_id: "p1", sku_id: "s2", volume_ml: 1000 },
    } as never);
    const register = vi.fn();
    const view = show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={register} />);
    enter("바코드 직접 입력", code);
    click("조회");
    await screen.findByLabelText("매장 판매가 (원)");
    enter("매장 판매가 (원)", "80000");
    expect(await screen.findByText(/같은 규격 중앙값보다 20% 저렴/)).toBeInTheDocument();
    expect(screen.getByText(/현재 1병 보유/)).toBeInTheDocument();
    enter("매장 판매가 (원)", "96000");
    expect(screen.getByText("4% 저렴")).toBeInTheDocument();
    enter("매장 판매가 (원)", "102000");
    expect(screen.getByText("중앙값 수준 (+2%)")).toBeInTheDocument();
    enter("매장 판매가 (원)", "111000");
    expect(screen.getByText("같은 규격 중앙값보다 11% 비쌈")).toBeInTheDocument();
    vi.spyOn(api, "aiLookupProduct").mockRejectedValue(new Error("failed"));
    click(/AI 시세·정보 조회/);
    await screen.findByText("AI 시세 조회에 실패했습니다");
    expect(api.aiLookupProduct).toHaveBeenCalledWith({
      query: "표본 15년 2019",
      volume_ml: 1000,
      use_web_search: true,
    });
    vi.spyOn(api, "createWishlist").mockResolvedValue({ id: "wish" } as never);
    click("위시 담기");
    await screen.findByText("위시리스트에 담았습니다");
    expect(api.createWishlist).toHaveBeenCalledWith(
      expect.objectContaining({ name: "표본", age_years: "15.0", vintage: 2019, volume_ml: 1000 }),
    );
    enter("매장 판매가 (원)", "80000");
    click(/바로 등록/);
    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({
        existingProductId: "p1",
        existingSkuId: "s2",
        volume_ml: 1000,
        unitPaidPrice: "80000",
      }),
    );
    view.unmount();
    show(<QuickIntakeDrawer open onOpenChange={vi.fn()} prefill={register.mock.calls[0]?.[0]} />);
    expect(screen.getByLabelText("규격 용량 (ml)")).toHaveValue(1000);
    click("술장에 등록");
    await waitFor(() =>
      expect(api.createPurchase).toHaveBeenCalledWith(
        expect.objectContaining({ sku_id: "s2", unit_paid_price: "80000" }),
        expect.any(String),
      ),
    );
    expect(api.createProduct).not.toHaveBeenCalled();
  });
  it("늦은 AI 응답과 새 입력을 섞지 않고 출처가 없으면 판단하지 않는다", async () => {
    vi.spyOn(api, "lookupBarcode").mockImplementation(
      async (code) =>
        ({ barcode: code, source: "not_found", barcode_type: "ean13", is_rcn: false }) as never,
    );
    const waiting = pending<ProductLookupResult>();
    vi.spyOn(api, "aiLookupProduct").mockReturnValueOnce(waiting.promise).mockResolvedValueOnce({
      provider: "openai",
      model: "mock",
      query: "다음",
      summary: "두 번째",
      price_evidence: "estimated",
      search_status: "disabled",
      market_price_min_krw: "90000",
      market_price_max_krw: "105000",
      used_web_search: false,
      sources: [],
    });
    show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={vi.fn()} />);
    enter("바코드 직접 입력", "0000000000000");
    click("조회");
    await screen.findByText("미등록 바코드");
    enter("매장 판매가 (원)", "80000");
    click(/AI 시세·정보 조회/);
    await waitFor(() => expect(api.aiLookupProduct).toHaveBeenCalled());
    enter("바코드 직접 입력", "1111111111111");
    expect(screen.queryByText("미등록 바코드")).toBeNull();
    click("조회");
    await screen.findByText("미등록 바코드");
    expect(screen.getByLabelText("매장 판매가 (원)")).toHaveValue(null);
    await act(async () => waiting.resolve({ summary: "첫 번째" } as ProductLookupResult));
    expect(screen.queryByText("첫 번째")).toBeNull();
    click(/AI 시세·정보 조회/);
    await screen.findByText("두 번째");
    enter("매장 판매가 (원)", "80000");
    expect(screen.getByText(/비교를 보류합니다/)).toBeInTheDocument();
    expect(screen.queryByText(/확인 가격 하단 미만/)).toBeNull();
    expect(screen.queryByText(/확인 가격 90,000원/)).toBeNull();
  });
  it("스캔 시작 도중 닫으면 뒤늦게 도착한 카메라 컨트롤러도 해제한다", async () => {
    const control = pending<scanner.ScannerController>();
    const stop = vi.fn();
    vi.spyOn(scanner, "startScanning").mockReturnValue(control.promise);
    const view = show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={vi.fn()} />);
    click(/카메라 스캔 시작/);
    view.unmount();
    await act(async () => control.resolve({ stop }));
    expect(stop).toHaveBeenCalledOnce();
  });
});

describe("매장 비교의 근거와 카메라 수명", () => {
  it("설정한 용량으로만 출처가 있는 가격을 비교하고 규격을 바꾸면 예전 판단을 지운다", async () => {
    vi.spyOn(api, "lookupBarcode").mockResolvedValue({
      barcode: "12345678",
      source: "external",
      external_suggestion: {
        name: "외부 표본",
        brand: "외부",
        quantity_text: "0.7L",
        source_url: "https://shop.example/label",
      },
    } as never);
    vi.spyOn(api, "aiLookupProduct").mockResolvedValue({
      query: "외부 표본",
      summary: "합성 설명",
      provider: "openai",
      model: "mock",
      used_web_search: true,
      volume_ml: 700,
      price_evidence: "matched",
      search_status: "ok",
      searched_at: stamp,
      market_price_min_krw: "75000",
      market_price_max_krw: "95000",
      sources: [
        {
          matched_price: true,
          url: "https://shop.example/price",
          title: "실제 판매 원문",
          domain: "shop.example",
        },
      ],
    });
    const register = vi.fn();
    show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={register} />);
    enter("바코드 직접 입력", "12345678");
    click("조회");
    await screen.findByText("외부 표본");
    expect(screen.getByRole("link", { name: "출처 확인" })).toHaveAttribute(
      "href",
      "https://shop.example/label",
    );
    enter("매장 판매가 (원)", "89000");
    await screen.findByText(/매장 규격을 입력한 뒤/);
    enter("매장 규격 (ml)", "700");
    click(/AI 시세·정보 조회/);
    await screen.findByText("확인 가격 범위 안");
    expect(api.aiLookupProduct).toHaveBeenCalledWith({
      query: "외부 표본",
      volume_ml: 700,
      use_web_search: true,
    });
    enter("매장 판매가 (원)", "98000");
    expect(screen.getByText("확인 가격 상단 초과")).toBeInTheDocument();
    enter("매장 판매가 (원)", "73000");
    expect(screen.getByText("확인 가격 하단 미만")).toBeInTheDocument();
    enter("매장 규격 (ml)", "750");
    expect(screen.queryByText("확인 가격 하단 미만")).toBeNull();
    expect(screen.queryByText("합성 설명")).toBeNull();
    click(/AI 시세·정보 조회/);
    await screen.findByText("가격 근거 미확인");
    expect(screen.queryByText("확인 가격 하단 미만")).toBeNull();
    click("바로 등록");
    expect(register).toHaveBeenCalledWith(
      expect.objectContaining({ name: "외부 표본", volume_ml: 750, unitPaidPrice: "73000" }),
    );
  });
  it("스캔 중지 뒤 이전 카메라가 보낸 번호를 무시하고 새 카메라도 감지 즉시 해제한다", async () => {
    const stop = vi.fn();
    const scannerMock = vi.spyOn(scanner, "startScanning").mockResolvedValue({ stop });
    vi.spyOn(api, "lookupBarcode").mockResolvedValue({
      barcode: "20999999",
      source: "not_found",
      is_rcn: true,
    } as never);
    const view = show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={vi.fn()} />);
    await act(async () => click(/카메라 스캔 시작/));
    click(/스캔 중지/);
    expect(stop).toHaveBeenCalledOnce();
    await act(async () => click(/카메라 스캔 시작/));
    await act(async () => {
      scannerMock.mock.calls[0]?.[1]("11111111");
      scannerMock.mock.calls[1]?.[1]("20999999");
      scannerMock.mock.calls[1]?.[1]("22222222");
    });
    await screen.findByText(/매장 내부용 코드/);
    expect(api.lookupBarcode).toHaveBeenCalledTimes(1);
    expect(api.lookupBarcode).toHaveBeenCalledWith("20999999");
    expect(screen.getByLabelText("바코드 직접 입력")).toHaveValue("20999999");
    await act(async () => click(/카메라 스캔 시작/));
    view.unmount();
    expect(stop).toHaveBeenCalledTimes(3);
  });
  it("카메라 접근이 거부되면 수동 입력을 제공하고 오류와 미등록을 구별한다", async () => {
    vi.spyOn(scanner, "startScanning").mockRejectedValue(new Error("no camera"));
    vi.spyOn(api, "lookupBarcode")
      .mockRejectedValueOnce(new ApiError({ status: 422, detail: "형식을 확인하세요" }))
      .mockRejectedValue(new Error("failed"));
    show(<StoreScanDrawer open onOpenChange={vi.fn()} onRegisterPrefill={vi.fn()} />);
    click(/카메라 스캔 시작/);
    await screen.findByText(/카메라를 시작할 수 없습니다/);
    click("조회");
    expect(api.lookupBarcode).not.toHaveBeenCalled();
    enter("바코드 직접 입력", "12345");
    click("조회");
    await screen.findByText("형식을 확인하세요");
    enter("바코드 직접 입력", "12345678");
    click("조회");
    await screen.findByText("바코드 조회에 실패했습니다");
    expect(screen.queryByText("미등록 바코드")).toBeNull();
  });
});

describe("초안 저장 상태 안내", () => {
  it("저장소 용량 부족 때에는 새로고침으로 복구할 수 없음을 명시한다", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    intake();
    enter("제품명 *", "저장소 부족");
    expect(
      await screen.findByText(/기기 저장 공간에 초안을 보관하지 못했습니다/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("제품명 *")).toHaveValue("저장소 부족");
  });
  it("다른 탭의 변경을 알리고 명시적으로 다시 불러온 후 초기화에 재확인을 받는다", async () => {
    intake();
    enter("제품명 *", "이 탭");
    const key = localStorage.key(0);
    if (!key) throw new Error("저장된 초안 없음");
    const current = JSON.parse(localStorage.getItem(key) ?? "{}");
    const newValue = JSON.stringify({
      ...current,
      revision: "external",
      fields: { ...current.fields, name: "다른 탭" },
    });
    localStorage.setItem(key, newValue);
    fireEvent(window, new StorageEvent("storage", { key: "other" }));
    expect(screen.queryByText("최신 초안 불러오기")).toBeNull();
    fireEvent(window, new StorageEvent("storage", { key, newValue }));
    await screen.findByText("최신 초안 불러오기");
    expect(screen.getByLabelText("제품명 *")).toHaveValue("이 탭");
    click("최신 초안 불러오기");
    expect(screen.getByLabelText("제품명 *")).toHaveValue("다른 탭");
    click("초안 초기화");
    click("계속 작성");
    expect(localStorage.getItem(key)).toBe(newValue);
    click("초안 초기화");
    click("초안 지우기");
    expect(localStorage.getItem(key)).toBeNull();
    expect(screen.getByLabelText("제품명 *")).toHaveValue("");
    expect(api.createProduct).not.toHaveBeenCalled();
  });
});

describe("등록하며 대표 이미지도 찾기", () => {
  const box = () => screen.getByRole("checkbox", { name: /대표 이미지도 찾기/ });

  beforeEach(() => {
    vi.spyOn(api, "findCover").mockResolvedValue({
      status: "applied",
      cover: null,
      candidates: [],
      judged_by: null,
      notice: null,
    });
  });

  it("처음에는 꺼져 있고, 켜면 새 술의 이미지를 찾으며 다음 등록에도 켜져 있다", async () => {
    const first = intake();
    expect(box()).not.toBeChecked();
    enter("제품명 *", "찾지 않는 술");
    click("술장에 등록");
    await screen.findByText("술장에 등록했습니다");
    expect(api.findCover).not.toHaveBeenCalled();
    first.unmount();

    const second = intake();
    fireEvent.click(box());
    enter("제품명 *", "찾는 술");
    click("술장에 등록");
    await waitFor(() => expect(api.findCover).toHaveBeenCalledExactlyOnceWith("p1"));
    second.unmount();
    intake();
    expect(box()).toBeChecked();
  });

  it("이미 있는 술에 구매만 더할 때는 묻지도 찾지도 않는다", async () => {
    localStorage.setItem("sooljang.intake.findCover", "on");
    const prefill = { name: "표본", existingProductId: "p1", existingSkuId: "s1" };
    show(<QuickIntakeDrawer open onOpenChange={vi.fn()} prefill={prefill} />);
    expect(screen.queryByRole("checkbox", { name: /대표 이미지도 찾기/ })).toBeNull();
    click("술장에 등록");
    await screen.findByText("술장에 등록했습니다");
    expect(api.findCover).not.toHaveBeenCalled();
  });

  it("사진 업로드를 복구한 뒤에도 켜 둔 대로 찾는다", async () => {
    localStorage.setItem("sooljang.intake.findCover", "on");
    vi.mocked(api.uploadAttachment).mockRejectedValueOnce(new Error("lost"));
    intake();
    enter("제품명 *", "사진이 늦은 술");
    file(0);
    click("술장에 등록");
    await screen.findByText(/라벨 사진 업로드에 실패했습니다/);
    expect(api.findCover).not.toHaveBeenCalled();
    click("라벨 사진만 다시 보내기");
    await waitFor(() => expect(api.findCover).toHaveBeenCalledExactlyOnceWith("p1"));
  });
});

describe("사진 업로드 복구", () => {
  it("제품·구매 생성 뒤 영수증만 실패하면 재조회와 명시적 재시도는 영수증만 처리한다", async () => {
    vi.mocked(api.uploadAttachment)
      .mockResolvedValueOnce({ id: "label1" } as never)
      .mockRejectedValueOnce(new Error("lost"))
      .mockRejectedValueOnce(new ApiError({ status: 422, detail: "파일을 확인하세요" }));
    vi.spyOn(api, "listAttachments").mockResolvedValue([]);
    const close = vi.fn();
    show(<QuickIntakeDrawer open onOpenChange={close} />);
    enter("제품명 *", "등록 표본");
    file(0);
    file(1);
    click("술장에 등록");
    await screen.findByText(/영수증 사진 업로드에 실패했습니다/);
    expect(close).not.toHaveBeenCalled();
    expect(screen.queryByText("라벨 사진만 다시 보내기")).toBeNull();
    expect(localStorage.length).toBe(0);
    click("저장된 영수증 사진 확인");
    await screen.findByText("저장된 사진이 없습니다.");
    expect(api.listAttachments).toHaveBeenCalledWith({ purchase_id: "pu1" });
    onlineManager.setOnline(false);
    click("영수증 사진만 다시 보내기");
    await screen.findByText(/이 창을 열어 두고/);
    await act(async () => onlineManager.setOnline(true));
    expect(api.uploadAttachment).toHaveBeenCalledTimes(2);
    click("영수증 사진만 다시 보내기");
    await screen.findByText(/파일을 확인하세요/);
    click("영수증 사진만 다시 보내기");
    await waitFor(() => expect(close).toHaveBeenCalledWith(false));
    expect(api.createProduct).toHaveBeenCalledTimes(1);
    expect(api.createPurchase).toHaveBeenCalledTimes(1);
    const calls = vi.mocked(api.uploadAttachment).mock.calls.map(([fd]) => fd);
    expect(calls.map((form) => form.get("kind"))).toEqual([
      "label",
      "receipt",
      "receipt",
      "receipt",
    ]);
    expect(calls[0]?.get("product_id")).toBe("p1");
    expect(calls[0]?.has("set_as_cover")).toBe(false);
    expect(calls[3]?.get("purchase_id")).toBe("pu1");
    expect(calls[3]?.get("file")).toBe(calls[1]?.get("file"));
  });
  it("저장된 시음 사진을 확인한 경우 재전송 없이 마치며 잔량을 다시 차감하지 않는다", async () => {
    vi.mocked(api.uploadAttachment).mockRejectedValueOnce(new Error("lost"));
    vi.spyOn(api, "listAttachments")
      .mockRejectedValueOnce(new Error("failed"))
      .mockResolvedValue([
        { id: "photo", kind: "tasting", tasting_session_id: "t1" },
        { id: "other", kind: "tasting", tasting_session_id: "t2" },
      ] as never);
    const close = vi.fn();
    pour("u1", { bottleId: "b1" }, close);
    await bottleReady();
    file();
    click("기록 저장");
    await screen.findByText(/시음은 저장되었으나/);
    click("저장된 시음 사진 확인");
    await screen.findByText("저장된 사진을 확인하지 못했습니다.");
    click("저장된 시음 사진 확인");
    await screen.findByAltText("저장된 시음 사진 1");
    expect(screen.getAllByRole("img")).toHaveLength(1);
    expect(api.listAttachments).toHaveBeenCalledWith({ tasting_session_id: "t1" });
    click("추가 전송 없이 마치기");
    expect(close).toHaveBeenCalledWith(false);
    expect(api.createTasting).toHaveBeenCalledTimes(1);
    expect(api.uploadAttachment).toHaveBeenCalledTimes(1);
  });
  it("사진 둘 다 실패했을 때 하나를 복구한 뒤 나머지 한 장만 보여준다", async () => {
    vi.mocked(api.uploadAttachment)
      .mockRejectedValueOnce(new Error("failed"))
      .mockRejectedValueOnce(new Error("failed"));
    const close = vi.fn();
    show(<QuickIntakeDrawer open onOpenChange={close} />);
    enter("제품명 *", "두 장");
    file(0);
    file(1);
    click("술장에 등록");
    await screen.findByText(/라벨 사진 업로드에 실패했습니다/);
    click("라벨 사진만 다시 보내기");
    await screen.findByText("라벨 사진을 등록했습니다");
    expect(screen.queryByText("라벨 사진만 다시 보내기")).toBeNull();
    expect(screen.getByText("영수증 사진만 다시 보내기")).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "닫기" }));
    expect(close).toHaveBeenCalledWith(false);
    expect(api.uploadAttachment).toHaveBeenCalledTimes(3);
  });
});
