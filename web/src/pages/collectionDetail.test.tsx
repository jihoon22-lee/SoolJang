import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  api,
  type BottleItem,
  type ProductItem,
  type ProductLookupResult,
  type PurchaseBasis,
  type PurchaseItem,
  type SimilarProductItem,
  type TastingItem,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { HistoryModal } from "@/components/drawers/HistoryModal";
import { ToastProvider } from "@/components/ui/Toast";
import { todayLocal } from "@/format";
import { ProductDetailPage } from "./ProductDetailPage";

const stamp = "2026-12-01T00:00:00Z";
const product = {
  id: "p1",
  name: "합성 표본",
  updated_at: stamp,
  skus: [{ id: "s1", updated_at: stamp, volume_ml: 700, barcode: "8801234567890" }],
  category_path: ["위스키"],
} as ProductItem;
const purchase = {
  id: "pu1",
  sku_id: "s1",
  quantity: 1,
  currency: "KRW",
  purchased_on: "2026-12-01",
  unit_paid_price: "0",
  volume_ml: 700,
  updated_at: stamp,
} as PurchaseItem;
const bottle = {
  id: "b1",
  label_no: 1,
  purchase_id: "pu1",
  sku_id: "s1",
  volume_ml: 700,
  status: "open",
  remaining_ml: 700,
  updated_at: stamp,
} as BottleItem;
const tasting = {
  id: "t1",
  bottle_id: "b1",
  product_id: "p1",
  product_name: "합성 표본",
  poured_ml: 30,
  rating: 6,
  tasted_on: "2026-12-01",
  note: "기존",
  flavor_tags: ["과일"],
  updated_at: stamp,
} as TastingItem;

function openPage(params = "") {
  const qc = createQueryClient();
  qc.setQueryData(["auth", "me"], { id: "u1" });
  qc.setDefaultOptions({ queries: { retry: false } });
  const onPourBottle = vi.fn();
  const onPourBarProduct = vi.fn();
  const view = render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[`/cellar/p1${params}`]}>
        <ToastProvider>
          <Routes>
            <Route
              path="/cellar/:productId"
              element={
                <ProductDetailPage
                  onPourBottle={onPourBottle}
                  onPourBarProduct={onPourBarProduct}
                />
              }
            />
          </Routes>
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, qc, onPourBottle, onPourBarProduct };
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function click(text: string) {
  fireEvent.click(screen.getByText(text));
}

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(api, "getProduct").mockResolvedValue(product);
  vi.spyOn(api, "listCategories").mockResolvedValue({
    items: [{ id: "cat", name: "와인", path: ["와인"] }],
    max_depth: 1,
    depth_limit: 8,
  } as never);
  vi.spyOn(api, "listVendors").mockResolvedValue([{ id: "v1", name: "구매처 A" }] as never);
  vi.spyOn(api, "listStorageLocations").mockResolvedValue([]);
  vi.spyOn(api, "listBottles").mockResolvedValue([bottle]);
  vi.spyOn(api, "listTastings").mockResolvedValue({ items: [tasting] });
  vi.spyOn(api, "similarProducts").mockResolvedValue([]);
  vi.spyOn(api, "purchaseBasis").mockResolvedValue([]);
  vi.spyOn(api, "listAttachments").mockResolvedValue([]);
  vi.spyOn(api, "productPhotos").mockResolvedValue({ cover: null, photos: [], total: 0 });
  vi.spyOn(api, "listPurchases").mockResolvedValue([purchase]);
  vi.spyOn(api, "getPurchase").mockResolvedValue(purchase);
  vi.spyOn(api, "updatePurchase").mockResolvedValue(purchase);
  vi.spyOn(api, "updateProduct").mockResolvedValue(product);
});
afterEach(() => {
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("제품 이력의 페이지 경계", () => {
  it("첫 100병을 넘기면 다음 병까지 열 수 있다", async () => {
    const rows = Array.from({ length: 101 }, (_, i) => ({
      ...bottle,
      id: `b${i}`,
      label_no: i + 1,
      status: "finished" as const,
    }));
    vi.mocked(api.listBottles).mockImplementation(async (p) =>
      rows.slice(Number(p?.offset), Number(p?.offset) + 100),
    );
    openPage();
    await screen.findByText("다 마신 병 100+병");
    click("병 더 보기");
    fireEvent.click(await screen.findByText("다 마신 병 101병"));
    expect(await screen.findByText(/#101 병/)).toBeInTheDocument();
    expect(api.listBottles).toHaveBeenLastCalledWith({ product_id: "p1", limit: 100, offset: 100 });
    expect(screen.queryByText("병 더 보기")).toBeNull();
  });
  it("아직 불러오지 않은 병이 있으면 접어 둔 안 딴 병이 더 있다고 적는다", async () => {
    vi.mocked(api.listBottles).mockImplementation(async (p) =>
      Array.from({ length: p?.offset ? 1 : 100 }, (_, i) => ({
        ...bottle,
        id: `b${Number(p?.offset) + i}`,
        label_no: Number(p?.offset) + i + 1,
        status: "unopened" as const,
      })),
    );
    openPage();
    await screen.findByText("안 딴 병 98+병 더 보기");
    click("병 더 보기");
    expect(await screen.findByText("안 딴 병 99병 더 보기")).toBeInTheDocument();
  });
  it("첫 100건 이후 구매도 다음 페이지에서 확인한다", async () => {
    const rows = Array.from({ length: 101 }, (_, i) => ({
      ...purchase,
      id: `pu${i}`,
      vendor_name: `구매처-${i + 1}`,
    }));
    vi.mocked(api.listPurchases).mockImplementation(async (p) =>
      rows.slice(Number(p?.offset), Number(p?.offset) + 100),
    );
    openPage("?tab=purchases");
    fireEvent.click(await screen.findByText("구매 더 보기"));
    expect(await screen.findByText(/구매처-101/)).toBeInTheDocument();
    expect(api.listPurchases).toHaveBeenLastCalledWith({
      product_id: "p1",
      limit: 100,
      offset: 100,
    });
  });
  it("시음 50건 이후의 페이지 커서를 소비한다", async () => {
    const rows = Array.from({ length: 51 }, (_, i) => ({
      ...tasting,
      id: `t${i}`,
      note: `메모-${i + 1}`,
    }));
    vi.mocked(api.listTastings).mockImplementation(async (p) =>
      p?.cursor === "c"
        ? { items: rows.slice(50), next_cursor: null }
        : { items: rows.slice(0, 50), next_cursor: "c" },
    );
    openPage("?tab=tastings");
    fireEvent.click(await screen.findByText("시음 더 보기"));
    expect(await screen.findByText("메모-51")).toBeInTheDocument();
    expect(api.listTastings).toHaveBeenLastCalledWith({ product_id: "p1", limit: 50, cursor: "c" });
  });
  it("병 목록 오류를 재고가 없다고 표시하지 않는다", async () => {
    vi.mocked(api.listBottles).mockRejectedValueOnce(new Error("failed"));
    openPage();
    expect(await screen.findByText("병 목록을 불러오지 못했습니다")).toBeInTheDocument();
    expect(screen.queryByText("등록된 병이 없습니다")).toBeNull();
    expect(screen.queryByText("지금 가진 병이 없습니다.")).toBeNull();
  });
  it("가격 차트는 날짜가 있는 같은 규격끼리만 비교하고 0원은 실제 0으로 표시한다", async () => {
    vi.mocked(api.listPurchases).mockResolvedValue([
      { ...purchase, id: "pu2", volume_ml: 350, sku_id: "s2", unit_paid_price: "32000" },
      { ...purchase, id: "pu3", unit_paid_price: "70000" },
      { ...purchase, id: "pu4", unit_paid_price: "60000", purchased_on: null },
      { ...purchase, id: "pu5", unit_paid_price: null },
      purchase,
    ]);
    openPage("?tab=purchases");
    const trend = await screen.findByText(/병당 실구매가 추이/);
    expect(trend).toHaveTextContent("700ml (2건)");
    expect(screen.getAllByText(/병당 실구매가 추이/)).toHaveLength(1);
    expect(trend.parentElement?.querySelector('[style="width: 0%;"]')).toBeTruthy();
  });
});

describe("잔량과 갱신 기준", () => {
  it("50% 적용 후 시음에 따른 재조회 값으로 바꾸며 값이 그대로면 다시 쓰지 않는다", async () => {
    let current = bottle;
    vi.mocked(api.listBottles).mockImplementation(async () => [current]);
    vi.spyOn(api, "setRemaining").mockImplementation(async (_id, body) => {
      current = { ...current, remaining_ml: body.remaining_ml, updated_at: "2026-12-02T00:00:00Z" };
      return current;
    });
    const { qc } = openPage();
    fireEvent.click(await screen.findByText("50%"));
    await screen.findByText("잔량을 저장했습니다");
    current = { ...current, remaining_ml: 320, updated_at: "2026-12-03T00:00:00Z" };
    await act(async () => {
      await qc.invalidateQueries({ queryKey: ["bottles"] });
    });
    await screen.findByText("320ml / 700ml");
    const slider = screen.getByLabelText("병 1 잔량 조절");
    expect(slider).toHaveValue("320");
    fireEvent.mouseUp(slider);
    fireEvent.blur(slider);
    expect(api.setRemaining).toHaveBeenCalledTimes(1);
    expect(api.setRemaining).toHaveBeenCalledWith(
      "b1",
      expect.objectContaining({ remaining_ml: 350, if_unmodified_since: stamp }),
    );
    fireEvent.change(slider, { target: { value: "317" } });
    fireEvent.keyUp(slider, { key: "ArrowLeft" });
    fireEvent.blur(slider);
    await waitFor(() => expect(api.setRemaining).toHaveBeenCalledTimes(2));
    expect(api.setRemaining).toHaveBeenLastCalledWith(
      "b1",
      expect.objectContaining({ remaining_ml: 317, if_unmodified_since: "2026-12-03T00:00:00Z" }),
    );
  });
  it("터치, 포인터, 마우스 이벤트가 겹쳐도 한 번만 보내고 충돌 시 최신 값으로 되돌린다", async () => {
    vi.spyOn(api, "setRemaining").mockRejectedValueOnce(
      new ApiError({ status: 409, detail: "잔량 충돌" }),
    );
    vi.mocked(api.listBottles)
      .mockResolvedValueOnce([bottle])
      .mockResolvedValue([{ ...bottle, remaining_ml: 520 }]);
    openPage();
    const slider = await screen.findByLabelText("병 1 잔량 조절");
    fireEvent.change(slider, { target: { value: "510" } });
    fireEvent.pointerUp(slider);
    fireEvent.touchEnd(slider);
    fireEvent.mouseUp(slider);
    await screen.findByText("잔량 충돌");
    await screen.findByText("520ml / 700ml");
    expect(api.setRemaining).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("병 1 잔량 조절")).toHaveValue("520");
  });
  it("미기록은 전량으로 보여주지 않고 취소나 오프라인 입력을 보내지 않는다", async () => {
    vi.spyOn(api, "setRemaining").mockResolvedValue(bottle);
    vi.mocked(api.listBottles).mockResolvedValue([{ ...bottle, remaining_ml: null }]);
    openPage();
    const slider = await screen.findByLabelText("병 1 잔량 조절");
    expect(slider).toHaveAttribute("aria-valuetext", "잔량 미기록");
    fireEvent.change(slider, { target: { value: "400" } });
    fireEvent.pointerCancel(slider);
    fireEvent.blur(slider);
    act(() => onlineManager.setOnline(false));
    click("25%");
    expect(await screen.findByText(/오프라인입니다/)).toBeInTheDocument();
    await act(async () => onlineManager.setOnline(true));
    expect(api.setRemaining).not.toHaveBeenCalled();
  });
});

describe("개봉일", () => {
  it("열린 병에만 칸이 있고, 저장하면 카드와 경과일이 함께 바뀐다", async () => {
    let first = bottle;
    const rest = (["unopened", "finished"] as const).map((status, i) => ({
      ...bottle,
      id: status,
      label_no: i + 2,
      status,
    }));
    vi.mocked(api.listBottles).mockImplementation(async () => [first, ...rest]);
    vi.spyOn(api, "setOpenedOn").mockImplementation(async (_id, { opened_on }) => {
      first = { ...bottle, opened_on, updated_at: "2026-12-03T00:00:00Z" };
      return first;
    });
    openPage();
    fireEvent.click(await screen.findByRole("button", { name: /개봉일 적기/ }));
    expect(screen.queryAllByRole("button", { name: /개봉일/ })).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("병 1 개봉일"), { target: { value: todayLocal() } });
    click("저장");
    expect(await screen.findByText("오늘 개봉")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "병 1 개봉일 고치기" })).toBeInTheDocument();
  });
});

describe("병 목록의 순서", () => {
  const many = [
    { ...bottle, id: "f1", label_no: 9, status: "finished", finished_on: "2025-11-10" },
    { ...bottle, id: "g1", label_no: 8, status: "gifted", finished_on: null },
    ...[7, 6, 5, 4].map((n) => ({ ...bottle, id: `u${n}`, label_no: n, status: "unopened" })),
    { ...bottle, opened_on: todayLocal() },
  ] as BottleItem[];
  const numbers = () => screen.getAllByText(/^#\d+ 병/).map((el) => el.textContent?.split(" ")[0]);

  it("열린 병을 먼저, 안 딴 병은 둘만 보이고 다 마셨거나 보낸 병은 접어 둔다", async () => {
    vi.mocked(api.listBottles).mockResolvedValue(many);
    openPage();
    await screen.findByText("오늘 개봉");
    expect(numbers()).toEqual(["#1", "#7", "#6"]);
    click("안 딴 병 2병 더 보기");
    expect(numbers()).toEqual(["#1", "#7", "#6", "#5", "#4"]);
    click("접기");
    expect(numbers()).toEqual(["#1", "#7", "#6"]);
    click("다 마셨거나 보낸 병 2병");
    expect(await screen.findByText("2025년 11월 10일 소진")).toBeInTheDocument();
    expect(screen.getByText("증여", { selector: "p" })).toBeInTheDocument();
    // 마신 날을 아는 병에만 그날의 시음을 남길 수 있다.
    expect(screen.getAllByText("시음 남기기")).toHaveLength(1);
    expect(screen.getAllByText("개봉으로 되돌리기")).toHaveLength(2);
  });
  it("모두 다 마셨으면 가진 병이 없다고 적고, 골라 온 병은 다 마셨어도 접지 않는다", async () => {
    vi.mocked(api.listBottles).mockResolvedValue([many[0] as BottleItem]);
    const view = openPage();
    await screen.findByText("지금 가진 병이 없습니다.");
    expect(screen.getByText("다 마신 병 1병")).toBeInTheDocument();
    expect(screen.queryByText(/#9 병/)).toBeNull();
    view.unmount();
    openPage("?bottle_id=f1");
    await screen.findByText("품질 점검에서 선택한 병");
    expect(numbers()).toEqual(["#9"]);
    expect(screen.queryByText(/^다 마신 병/)).toBeNull();
    expect(document.getElementById("selected-bottle")).toHaveFocus();
  });
  it("보관 위치는 등록한 곳이 있을 때 가진 병에서만 고른다", async () => {
    vi.mocked(api.listBottles).mockResolvedValue(many);
    const view = openPage();
    await screen.findByText("오늘 개봉");
    expect(screen.queryByText("보관 위치")).toBeNull();
    view.unmount();
    vi.mocked(api.listStorageLocations).mockResolvedValue([
      { id: "loc1", name: "거실장" },
    ] as never);
    openPage();
    expect(await screen.findByLabelText("병 1 보관 위치")).toBeInTheDocument();
    click("다 마셨거나 보낸 병 2병");
    await screen.findByText(/#9 병/);
    expect(screen.queryByLabelText("병 9 보관 위치")).toBeNull();
  });
  it("다 마신 병을 되돌릴 때 조회한 시각을 함께 보내고, 그사이 바뀌었으면 알린다", async () => {
    vi.mocked(api.listBottles).mockResolvedValue(many);
    vi.spyOn(api, "reopenBottle")
      .mockRejectedValueOnce(new ApiError({ status: 409, detail: "병 상태 충돌" }))
      .mockResolvedValue(bottle);
    openPage();
    fireEvent.click(await screen.findByText("다 마셨거나 보낸 병 2병"));
    const reopen = async () =>
      fireEvent.click((await screen.findAllByText("개봉으로 되돌리기"))[0] as HTMLElement);
    await reopen();
    await screen.findByText("병 상태 충돌");
    expect(api.reopenBottle).toHaveBeenCalledWith("f1", stamp);
    await reopen();
    await screen.findByText("병 상태를 업데이트했습니다");
  });
});

describe("품질 작업과 이력 정정", () => {
  it("다음 페이지의 병도 직접 조회해 해당 잔량 조절기로 이동한다", async () => {
    vi.spyOn(api, "getBottle").mockResolvedValue({ ...bottle, id: "link", label_no: 101 });
    const first = openPage("?tab=bottles&bottle_id=link");
    expect(await screen.findByText("품질 점검에서 선택한 병")).toBeInTheDocument();
    expect(screen.getByLabelText("병 101 잔량 조절")).toHaveFocus();
    expect(api.getBottle).toHaveBeenCalledWith("link");
    first.unmount();
    vi.mocked(api.getBottle).mockResolvedValue({
      ...bottle,
      id: "foreign",
      sku_id: "other-sku",
      label_no: 102,
    });
    openPage("?tab=bottles&bottle_id=foreign");
    expect(await screen.findByText("이 제품에서 해당 병을 찾지 못했습니다.")).toBeInTheDocument();
    expect(screen.queryByLabelText("병 102 잔량 조절")).toBeNull();
  });
  it("삭제 확인 뒤 구매가 변경됐으면 처음 확인한 시각으로 충돌을 확인하고 화면을 갱신한다", async () => {
    vi.spyOn(api, "deletePurchase").mockRejectedValue(
      new ApiError({ status: 409, detail: "구매 수정 충돌" }),
    );
    const { qc } = openPage("?tab=purchases");
    fireEvent.click(await screen.findByLabelText("구매 삭제"));
    await screen.findByText("이 구매 기록을 삭제할까요?");
    await act(async () => {
      qc.setQueryData(["purchases", "product-pages", "p1"], {
        pages: [[{ ...purchase, updated_at: "2026-12-02T08:00:00Z" }]],
        pageParams: [0],
      });
    });
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));
    await screen.findByText("구매 수정 충돌");
    expect(api.deletePurchase).toHaveBeenCalledWith("pu1", stamp);
    expect(screen.queryByText("이 구매 기록을 삭제할까요?")).toBeNull();
    await waitFor(() => expect(api.listPurchases).toHaveBeenCalledTimes(2));
  });
  it("주종 누락 바로가기는 주종과 기준 시각만 수정한다", async () => {
    openPage("?edit=category");
    await screen.findByText("와인");
    enter("주종", "cat");
    click("저장");
    await waitFor(() =>
      expect(api.updateProduct).toHaveBeenCalledWith("p1", {
        category_id: "cat",
        if_unmodified_since: stamp,
      }),
    );
  });
  it("제품 편집 중 최신 정보가 도착해도 폼을 덮어쓰지 않는다", async () => {
    const { qc } = openPage("?edit=category");
    await screen.findByText("제품 정보 편집");
    enter("제품명", "변경한 표본");
    await act(async () => {
      qc.setQueryData(["products", "p1"], {
        ...product,
        name: "새 이름",
        updated_at: "2026-12-02T00:00:00Z",
      });
    });
    await screen.findByText(/다른 곳에서 이 제품을 변경/);
    expect(screen.getByLabelText("제품명")).toHaveValue("변경한 표본");
    expect(screen.getByText("저장")).toBeDisabled();
    click("내 수정 취소하고 최신 제품 보기");
    expect(api.updateProduct).not.toHaveBeenCalled();
  });
  it("규격 없는 제품은 새 규격을 생성하고 기존 ID가 지정되면 그 규격만 수정한다", async () => {
    vi.spyOn(api, "addSku").mockResolvedValue({ id: "s2", volume_ml: 750 } as never);
    vi.spyOn(api, "updateSku").mockResolvedValue({ id: "s1", volume_ml: 500 } as never);
    const view = openPage("?edit=sku");
    await screen.findByText("규격 저장");
    enter("규격 용량 (ml)", "750");
    click("규격 저장");
    await waitFor(() =>
      expect(api.addSku).toHaveBeenCalledWith("p1", { volume_ml: 750, barcode: null }),
    );
    view.unmount();
    openPage("?edit=sku&sku_id=s1");
    await screen.findByText("규격 저장");
    enter("규격 용량 (ml)", "500");
    click("규격 저장");
    await waitFor(() =>
      expect(api.updateSku).toHaveBeenCalledWith("s1", {
        volume_ml: 500,
        if_unmodified_since: stamp,
      }),
    );
  });
  it("페이지 밖 구매를 직접 조회하고 누락된 구매처와 가격만 수정한다", async () => {
    vi.mocked(api.listPurchases).mockResolvedValue([]);
    vi.mocked(api.getPurchase).mockResolvedValue({ ...purchase, unit_paid_price: null });
    openPage("?tab=purchases&purchase_id=pu1");
    await screen.findByText("구매 기록 수정");
    expect(api.getPurchase).toHaveBeenCalledWith("pu1");
    await screen.findByText("구매처 A");
    enter("구매처", "v1");
    enter("병당 실구매가 (원)", "0");
    click("구매 저장");
    await waitFor(() =>
      expect(api.updatePurchase).toHaveBeenCalledWith("pu1", {
        vendor_id: "v1",
        unit_paid_price: "0",
        if_unmodified_since: stamp,
      }),
    );
  });
  it("상세 화면과 다른 제품에 속하는 구매를 수정하지 않는다", async () => {
    vi.mocked(api.getPurchase).mockResolvedValue({ ...purchase, id: "pu2", sku_id: "other" });
    openPage("?tab=purchases&purchase_id=pu2");
    await screen.findByText(/해당 구매 기록을 찾지 못했습니다/);
    expect(screen.queryByText("구매 기록 수정")).toBeNull();
    expect(api.updatePurchase).not.toHaveBeenCalled();
  });
  it("구매 수정에서 외화를 원화로 되돌릴 때 환율과 외화 단가를 함께 지운다", async () => {
    vi.mocked(api.listPurchases).mockResolvedValue([
      {
        ...purchase,
        currency: "JPY",
        fx_rate: "9.2",
        foreign_unit_price: "10000",
        unit_paid_price: "92000",
      },
    ]);
    openPage("?tab=purchases");
    fireEvent.click(await screen.findByText("구매 수정"));
    fireEvent.click(screen.getByText(/원화\(KRW\)로 입력하기/));
    enter("할인 메모", "직원 할인");
    click("구매 저장");
    await waitFor(() =>
      expect(api.updatePurchase).toHaveBeenCalledWith("pu1", {
        currency: "KRW",
        fx_rate: null,
        foreign_unit_price: null,
        discount_note: "직원 할인",
        if_unmodified_since: stamp,
      }),
    );
  });
  it("구매 수정 충돌 시 원본 입력을 유지하고 새 구매를 만들지 않는다", async () => {
    vi.mocked(api.updatePurchase).mockRejectedValueOnce(
      new ApiError({
        status: 409,
        type: "https://sooljang.local/errors/stale-version",
        detail: "다른 화면에서 수정",
      }),
    );
    openPage("?tab=purchases&purchase_id=pu1");
    await screen.findByText("구매 기록 수정");
    enter("병수", "2");
    click("구매 저장");
    await screen.findByText(/다른 곳에서 이 구매 기록을 변경/);
    expect(screen.getByLabelText("병수")).toHaveValue(2);
    expect(screen.getByText("구매 저장")).toBeDisabled();
    click("내 수정 취소하고 최신 목록 보기");
    expect(screen.queryByText("구매 기록 수정")).toBeNull();
  });
  it("구매 영수증은 요청한 구매만 지연 조회하고 같은 대상에 올리고 삭제한다", async () => {
    vi.mocked(api.listAttachments).mockResolvedValue([
      { id: "receipt", purchase_id: "pu1", kind: "receipt" },
      { id: "other", purchase_id: "pu2", kind: "receipt" },
    ] as never);
    vi.spyOn(api, "uploadAttachment").mockResolvedValue({ id: "new" } as never);
    vi.spyOn(api, "deleteAttachment").mockResolvedValue(undefined);
    openPage("?tab=purchases");
    const receipts = await screen.findByText("영수증");
    expect(api.listAttachments).not.toHaveBeenCalled();
    fireEvent.click(receipts);
    await screen.findByText("원본 보기");
    expect(api.listAttachments).toHaveBeenCalledWith({ purchase_id: "pu1" });
    expect(screen.getByRole("link", { name: /원본 보기/ })).toHaveAttribute(
      "href",
      "/api/v1/attachments/receipt/content?size=original",
    );
    fireEvent.change(screen.getByLabelText("영수증 추가"), {
      target: { files: [new File(["mock"], "receipt.jpg", { type: "image/jpeg" })] },
    });
    await screen.findByText("영수증을 등록했습니다");
    expect(vi.mocked(api.uploadAttachment).mock.calls[0]?.[0].get("purchase_id")).toBe("pu1");
    click("영수증 삭제");
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));
    await waitFor(() => expect(api.deleteAttachment).toHaveBeenCalledWith("receipt"));
  });
});

describe("기록별 변경 이력과 정정", () => {
  const event = {
    id: "event-1",
    at: stamp,
    action: "update",
    labels: {},
    record_updated_at: stamp,
    detail: {
      note: ["수정 전", "수정 후"],
      poured_ml: [30, 45],
      rating: [6, 7],
      flavor_tags: [[], ["레몬", "사과"]],
      sensory_profile: [null, { body: 4 }],
    },
    can_restore: false,
    can_revert: true,
  };
  it("시음 변경 전후를 확인하고 최신 수정만 버전을 붙여 되돌린다", async () => {
    vi.spyOn(api, "recordHistory").mockResolvedValue([
      event,
      {
        ...event,
        id: "event-2",
        action: "create",
        can_revert: false,
        detail: { source: "manual" },
      },
    ]);
    vi.spyOn(api, "revertTasting").mockResolvedValue(tasting);
    openPage("?tab=tastings");
    fireEvent.click(await screen.findByText("시음 이력"));
    await screen.findByText("수정 전");
    expect(screen.getByText("수정 후")).toBeInTheDocument();
    expect(screen.getByText("레몬, 사과")).toBeInTheDocument();
    expect(screen.getByText("body 4")).toBeInTheDocument();
    expect(screen.getByText("직접 입력")).toBeInTheDocument();
    expect(api.recordHistory).toHaveBeenCalledWith("tastings", "t1");
    click("마지막 수정 되돌리기");
    expect(api.revertTasting).not.toHaveBeenCalled();
    expect(await screen.findByText(/현재 병의 잔량과 상태는 유지/)).toBeInTheDocument();
    click("되돌리기");
    await waitFor(() =>
      expect(api.revertTasting).toHaveBeenCalledWith("t1", "event-1", {
        if_unmodified_since: stamp,
      }),
    );
    expect(await screen.findByText("마지막 시음 수정을 되돌렸습니다")).toBeInTheDocument();
    expect(screen.queryByText("시음 변경 이력")).toBeNull();
  });
  it("되돌릴 수 없다는 응답이 오면 자동 재전송 없이 최신 이력을 확인한다", async () => {
    vi.spyOn(api, "recordHistory")
      .mockResolvedValueOnce([event])
      .mockResolvedValue([{ ...event, id: "event-2", action: "revert", can_revert: false }]);
    vi.spyOn(api, "revertTasting").mockRejectedValue(
      new ApiError({ status: 409, detail: "이미 변경됐습니다" }),
    );
    openPage("?tab=tastings");
    fireEvent.click(await screen.findByText("시음 이력"));
    fireEvent.click(await screen.findByText("마지막 수정 되돌리기"));
    click("되돌리기");
    await screen.findByText("최신 이력 확인");
    expect(screen.getByText("마지막 수정 되돌리기")).toBeDisabled();
    click("최신 이력 확인");
    expect(await screen.findByText("수정 되돌리기")).toBeInTheDocument();
    expect(screen.queryByText("마지막 수정 되돌리기")).toBeNull();
    expect(api.revertTasting).toHaveBeenCalledTimes(1);
    click("시음 수정하기");
    const editor = await screen.findByRole("dialog", { name: "시음 수정" });
    expect(within(editor).getByText("합성 표본")).toBeInTheDocument();
  });
  it("삭제된 시음은 같은 버전으로만 명시적으로 복구한다", async () => {
    vi.spyOn(api, "recordHistory").mockResolvedValue([
      { ...event, action: "delete", can_revert: false, can_restore: true },
    ]);
    vi.spyOn(api, "restoreTasting").mockResolvedValue(tasting);
    const close = vi.fn();
    render(
      <QueryClientProvider client={createQueryClient()}>
        <ToastProvider>
          <HistoryModal kind="tastings" id="t1" onClose={close} />
        </ToastProvider>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByText("삭제한 시음 복구"));
    click("취소");
    expect(api.restoreTasting).not.toHaveBeenCalled();
    click("삭제한 시음 복구");
    click("복구");
    await waitFor(() => expect(api.restoreTasting).toHaveBeenCalledWith("t1", stamp));
    expect(close).toHaveBeenCalledTimes(1);
  });
  it("구매처 이름과 가격 미기록·무료를 구분하고 그 구매만 편집한다", async () => {
    vi.spyOn(api, "recordHistory").mockResolvedValue([
      {
        ...event,
        can_revert: false,
        detail: { vendor_id: ["v1", "v2"], unit_paid_price: [null, "0"] },
        labels: { v1: "이전 거래처", v2: "다음 거래처" },
      },
    ]);
    openPage("?tab=purchases");
    fireEvent.click(await screen.findByText("변경 이력"));
    await screen.findByText("이전 거래처");
    expect(screen.getByText("다음 거래처")).toBeInTheDocument();
    expect(screen.getByText("미기록")).toBeInTheDocument();
    expect(screen.getByText("0원")).toBeInTheDocument();
    expect(api.recordHistory).toHaveBeenCalledWith("purchases", "pu1");
    click("구매 수정하기");
    expect(await screen.findByText("구매 기록 수정")).toBeInTheDocument();
  });
  it("병 이력에서 개봉과 잔량 변화를 보고 현재 잔량 조절로 이동한다", async () => {
    vi.spyOn(api, "recordHistory").mockResolvedValue([
      {
        ...event,
        action: "open",
        can_revert: false,
        detail: { status: ["unopened", "open"], remaining_ml: [null, 650] },
      },
    ]);
    openPage();
    fireEvent.click(await screen.findByText("병 이력"));
    await screen.findByText("650ml");
    expect(api.recordHistory).toHaveBeenCalledWith("bottles", "b1");
    click("잔량 정정");
    await waitFor(() => expect(screen.getByLabelText("병 1 잔량 조절")).toHaveFocus());
  });
  it("이력 오류와 빈 이력을 구별한다", async () => {
    vi.spyOn(api, "recordHistory").mockRejectedValueOnce(new Error("fail")).mockResolvedValue([]);
    openPage();
    fireEvent.click(await screen.findByText("병 이력"));
    await screen.findByText("이력을 불러오지 못했습니다");
    fireEvent.click(screen.getByRole("button", { name: /다시/ }));
    expect(await screen.findByText("기록된 변경 이력이 없습니다.")).toBeInTheDocument();
  });
  it("시음을 삭제할 때 확인창을 연 시점의 버전이 충돌하면 목록을 갱신한다", async () => {
    vi.spyOn(api, "deleteTasting").mockRejectedValue(
      new ApiError({ status: 409, detail: "시음 변경 감지" }),
    );
    openPage("?tab=tastings");
    fireEvent.click(await screen.findByLabelText("시음 삭제"));
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));
    await screen.findByText("시음 변경 감지");
    expect(api.deleteTasting).toHaveBeenCalledWith("t1", stamp);
    expect(api.listTastings).toHaveBeenCalledTimes(2);
  });
  it("이력 조회·되돌리기·복구는 규정된 URL과 버전으로 요청한다", async () => {
    const fetchFn = vi.fn().mockImplementation(async () => Response.json({}));
    vi.stubGlobal("fetch", fetchFn);
    await api.recordHistory("tastings", "t1");
    await api.revertTasting("t1", "ev2", { if_unmodified_since: stamp });
    await api.restoreTasting("t1", stamp);
    await api.deleteTasting("t1", stamp);
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/api/v1/tastings/t1/history?detailed=true");
    expect(fetchFn.mock.calls[1]?.[0]).toBe("/api/v1/tastings/t1/history/ev2/revert");
    expect(JSON.parse(fetchFn.mock.calls[1]?.[1].body)).toEqual({ if_unmodified_since: stamp });
    expect(fetchFn.mock.calls[2]?.[0]).toBe(
      `/api/v1/tastings/t1/restore?if_unmodified_since=${encodeURIComponent(stamp)}`,
    );
    expect(fetchFn.mock.calls[3]?.[0]).toBe(
      `/api/v1/tastings/t1?if_unmodified_since=${encodeURIComponent(stamp)}`,
    );
  });
});

describe("제품 상세의 시음 대상", () => {
  it("첫 페이지가 모두 소진 병이면 실재고를 따로 조회하여 페이지 밖 병을 선택한다", async () => {
    vi.mocked(api.listBottles)
      .mockResolvedValueOnce(
        Array.from({ length: 100 }, (_, i) => ({
          ...bottle,
          id: `f${i}`,
          label_no: i + 1,
          status: "finished" as const,
        })),
      )
      .mockResolvedValue([{ ...bottle, id: "outside" }]);
    const { onPourBottle, onPourBarProduct } = openPage();
    await screen.findByText("병 더 보기");
    click("한 잔 기록");
    await waitFor(() => expect(onPourBottle).toHaveBeenCalledWith("outside", { productId: "p1" }));
    expect(api.listBottles).toHaveBeenCalledWith({ product_id: "p1", in_stock: true, limit: 1 });
    expect(onPourBarProduct).not.toHaveBeenCalled();
  });
  it("첫 시음도 개봉 병을 우선 선택하고 병이 없을 때만 외부 시음으로 연다", async () => {
    vi.mocked(api.listTastings).mockResolvedValue({ items: [] });
    vi.mocked(api.listBottles)
      .mockResolvedValueOnce([{ ...bottle, id: "new", status: "unopened" }, bottle])
      .mockResolvedValue([]);
    const view = openPage("?tab=tastings");
    await screen.findByText("첫 시음 기록하기");
    click("첫 시음 기록하기");
    expect(view.onPourBottle).toHaveBeenCalledWith("b1", { productId: "p1" });
    view.unmount();
    const { onPourBarProduct } = openPage();
    await screen.findByText("등록된 병이 없습니다");
    click("한 잔 기록");
    expect(onPourBarProduct).toHaveBeenCalledWith("p1");
    expect(api.listBottles).toHaveBeenCalledTimes(2);
  });
  it("재고 확인이 실패한 경우 외부 시음으로 바꾸지 않는다", async () => {
    vi.mocked(api.listBottles).mockRejectedValue(new Error("failed"));
    const { onPourBarProduct } = openPage();
    await screen.findByText("병 목록을 불러오지 못했습니다");
    click("한 잔 기록");
    await screen.findByText("시음 가능한 병을 확인하지 못했습니다.");
    expect(onPourBarProduct).not.toHaveBeenCalled();
  });
});

describe("같은 규격의 가격 비교", () => {
  const basis: PurchaseBasis = {
    sku_id: "s1",
    volume_ml: 700,
    sample_count: 3,
    free_count: 2,
    missing_count: 1,
    median_price: "82000",
    min_price: "72000",
    min_date: null,
    min_vendor: "구매처 B",
    recent_price: "91000",
    recent_date: "2026-12-10",
    recent_vendor: "구매처 A",
  };
  const lookup: ProductLookupResult = {
    query: "합성 표본 12년 2019",
    volume_ml: 700,
    summary: "이전 규격 조회",
    provider: "openai",
    model: "mock",
    used_web_search: true,
    price_evidence: "matched",
    searched_at: stamp,
    search_status: "ok",
    market_price_min_krw: "71000",
    market_price_max_krw: "83000",
    sources: [
      {
        url: "https://shop.example/one",
        title: "가격 원문",
        domain: "shop.example",
        matched_price: true,
      },
    ],
  };
  it("최근 유료 구매와 최저가·중앙값·무료·미기록 건수를 구분하고 규격을 변경하면 이전 시세를 내린다", async () => {
    vi.mocked(api.getProduct).mockResolvedValue({
      ...product,
      age_years: "12.00",
      vintage: 2019,
      skus: [...(product.skus ?? []), { id: "s2", volume_ml: 350 } as never],
    });
    vi.mocked(api.purchaseBasis).mockResolvedValue([
      basis,
      {
        ...basis,
        sku_id: "s2",
        volume_ml: 350,
        sample_count: 0,
        median_price: null,
        min_price: null,
        recent_price: null,
        recent_date: null,
      },
    ]);
    vi.spyOn(api, "aiLookupProduct").mockResolvedValue(lookup);
    openPage();
    const card = await screen.findByLabelText("내 구매가 비교 기준");
    expect(card).toHaveTextContent("700ml 실구매가 · 유료 3건");
    expect(card).toHaveTextContent("무료 2건과 가격 미기록 1건 제외");
    expect(card).toHaveTextContent("중앙값 82,000원");
    expect(card).toHaveTextContent("2026-12-10 · 구매처 A");
    expect(card).toHaveTextContent("날짜 미기록 · 구매처 B");
    expect(card).toHaveTextContent("72,000원");
    expect(card).toHaveTextContent("91,000원");
    click("AI 시세·정보");
    await screen.findByText("이전 규격 조회");
    expect(api.aiLookupProduct).toHaveBeenCalledWith({
      query: "합성 표본 12년 2019",
      volume_ml: 700,
      use_web_search: true,
    });
    expect(screen.getByText(/700ml 확인 가격/)).toBeInTheDocument();
    enter("비교 규격", "s2");
    expect(await screen.findByText("비교할 유료 구매가 없습니다.")).toBeInTheDocument();
    expect(screen.queryByText("이전 규격 조회")).toBeNull();
    expect(screen.queryByText("82,000원")).toBeNull();
    click("AI 시세·정보");
    await screen.findByText("가격 근거 미확인");
    expect(api.aiLookupProduct).toHaveBeenLastCalledWith(
      expect.objectContaining({ volume_ml: 350 }),
    );
    expect(screen.queryByText(/700ml 확인 가격/)).toBeNull();
  });
  it("무응답과 이력 없음은 구분하고 날짜가 전부 비었을 때 최근가를 추정하지 않는다", async () => {
    vi.mocked(api.purchaseBasis)
      .mockRejectedValueOnce(new Error("failed"))
      .mockResolvedValue([
        { ...basis, recent_date: null, recent_vendor: null, recent_price: null, min_vendor: null },
      ]);
    openPage();
    await screen.findByText("구매가 비교 기준을 불러오지 못했습니다");
    expect(screen.queryByText("이 규격의 구매 이력이 없습니다.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /다시/ }));
    await screen.findByText("구매일이 확인된 거래 없음");
    expect(screen.getByText("날짜 미기록 · 구매처 미지정")).toBeInTheDocument();
    expect(screen.getByText("72,000원")).toBeInTheDocument();
  });
  it("제품명이 정정되면 같은 규격이라도 이전 판본을 조회한 결과를 내린다", async () => {
    vi.spyOn(api, "aiLookupProduct").mockResolvedValue({ ...lookup, tasting_notes: "합성 시음" });
    const { qc } = openPage();
    await screen.findByText("AI 시세·정보");
    click("AI 시세·정보");
    await screen.findByText("테이스팅 합성 시음");
    await act(async () => {
      qc.setQueryData(["products", "p1"], { ...product, name: "수정된 판본" });
    });
    await screen.findByText("수정된 판본");
    expect(screen.queryByText("이전 규격 조회")).toBeNull();
  });
});

describe("추천 이유와 피드백", () => {
  const similar: SimilarProductItem = {
    product_id: "p2",
    product_name: "추천 표본 A",
    score: 0.831,
    shared_flavors: ["바닐라", "꿀"],
    axis_differences: { body: 1.25, acidity: -0.5, finish: 0 },
    rating_count: 3,
    feedback: null,
    in_stock_count: 2,
    effective_rating: "8.5",
  };
  it("공통 향미·차이의 방향·평점 표본을 표시하고 해당 후보의 평가만 변경하거나 철회한다", async () => {
    vi.mocked(api.similarProducts).mockResolvedValue([
      similar,
      { ...similar, product_id: "p3", product_name: "추천 표본 B", score: 0.4, rating_count: 0 },
    ]);
    vi.spyOn(api, "rateRecommendation").mockImplementation(async (_id, _candidate, feedback) => ({
      feedback,
      helpful: feedback === "helpful" ? 1 : 0,
      irrelevant: feedback === "irrelevant" ? 1 : 0,
    }));
    const { qc } = openPage();
    await screen.findByText("추천 표본 A");
    expect(screen.getByText("유사도 83%")).toBeInTheDocument();
    const row = within(screen.getByText("추천 표본 A").closest("li") as HTMLElement);
    expect(row.getByText("공통 향미 · 바닐라 · 꿀")).toBeInTheDocument();
    expect(row.getByText("바디감 +1.25")).toBeInTheDocument();
    expect(row.getByText("산미 -0.5")).toBeInTheDocument();
    expect(row.getByText("여운 길이 0")).toBeInTheDocument();
    // 평점을 매긴 시음이 없는 술에 0건이라고 적지 않는다.
    expect(screen.getAllByText(/시음 평점/).map((el) => el.textContent)).toEqual(["시음 평점 3건"]);
    const [first, second] = screen.getAllByRole("button", { name: "도움돼요" });
    if (!first || !second) throw new Error("추천 버튼 누락");
    fireEvent.click(first);
    await waitFor(() => expect(first).toHaveAttribute("aria-pressed", "true"));
    expect(second).toHaveAttribute("aria-pressed", "false");
    const reject = screen.getAllByRole("button", { name: "안 맞아요" })[0];
    if (!reject) throw new Error("추천 버튼 누락");
    fireEvent.click(reject);
    await waitFor(() => expect(reject).toHaveAttribute("aria-pressed", "true"));
    expect(first).toHaveAttribute("aria-pressed", "false");
    click("평가 취소");
    await screen.findByText("추천 평가를 취소했습니다");
    expect(screen.queryByText("평가 취소")).toBeNull();
    expect(vi.mocked(api.rateRecommendation).mock.calls).toEqual([
      ["p1", "p2", "helpful"],
      ["p1", "p2", "irrelevant"],
      ["p1", "p2", null],
    ]);
    expect(
      qc.getQueryData<SimilarProductItem[]>(["products", "p1", "similar"])?.[0]?.feedback,
    ).toBeNull();
  });
  it("향·맛을 견준 술만 유사하다고 하고, 하나도 없으면 같은 종류의 술이라고만 적는다", async () => {
    const plain: SimilarProductItem = {
      product_id: "p3",
      product_name: "같은 종류 표본",
      category_path: ["위스키", "버번 위스키"],
      score: 0.1,
      rating_count: 0,
      in_stock_count: 1,
      effective_rating: "7",
    };
    vi.mocked(api.similarProducts).mockResolvedValue([plain]);
    const view = openPage();
    const only = within(await screen.findByRole("list", { name: "같은 종류의 다른 술" }));
    expect(only.getByText("버번 위스키")).toBeInTheDocument();
    expect(only.getByText("7 / 10")).toBeInTheDocument();
    expect(screen.queryByText("유사한 취향의 술")).toBeNull();
    expect(screen.queryByText(/유사도/)).toBeNull();
    expect(screen.queryByRole("button", { name: "도움돼요" })).toBeNull();
    view.unmount();
    // 견주지 못한 술이라도 전에 남긴 평가는 거둘 수 있게 둔다.
    vi.mocked(api.similarProducts).mockResolvedValue([{ ...plain, feedback: "irrelevant" }]);
    const rated = openPage();
    expect(await screen.findByText("평가 취소")).toBeInTheDocument();
    rated.unmount();
    vi.mocked(api.similarProducts).mockResolvedValue([similar, plain]);
    openPage();
    const mixed = within(await screen.findByRole("list", { name: "유사한 취향의 술" }));
    expect(mixed.getByText("추천 표본 A")).toBeInTheDocument();
    expect(mixed.getAllByText(/^유사도/)).toHaveLength(1);
    expect(screen.queryByText("같은 종류 표본")).toBeNull();
  });
  it("평가 거절·오프라인이면 기존 평가가 유지되고 연결 뒤 자동 저장되지 않는다", async () => {
    vi.mocked(api.similarProducts).mockResolvedValue([{ ...similar, feedback: "helpful" }]);
    vi.spyOn(api, "rateRecommendation").mockRejectedValue(
      new ApiError({ status: 404, detail: "대상을 찾을 수 없습니다" }),
    );
    openPage();
    await screen.findByText("평가 취소");
    click("평가 취소");
    await screen.findByText("대상을 찾을 수 없습니다");
    expect(screen.getByText("도움돼요")).toHaveAttribute("aria-pressed", "true");
    act(() => onlineManager.setOnline(false));
    click("안 맞아요");
    await screen.findByText("온라인일 때 추천을 평가할 수 있습니다.");
    await act(async () => onlineManager.setOnline(true));
    expect(api.rateRecommendation).toHaveBeenCalledTimes(1);
  });
});

describe("상세 화면의 실패 복구와 오입력 방지", () => {
  it("제품 변경이 없으면 전송하지 않고 중복 경고는 버전 충돌과 구분해 수정한다", async () => {
    vi.mocked(api.updateProduct).mockRejectedValueOnce(
      new ApiError({ status: 409, detail: "이미 등록한 제품입니다." }),
    );
    openPage("?edit=category");
    await screen.findByText("제품 정보 편집");
    click("저장");
    await screen.findByText("바뀐 내용이 없습니다.");
    expect(api.updateProduct).not.toHaveBeenCalled();
    enter("제품명", "겹친 이름");
    act(() => onlineManager.setOnline(false));
    click("저장");
    await screen.findByText(/오프라인입니다/);
    await act(async () => onlineManager.setOnline(true));
    expect(api.updateProduct).not.toHaveBeenCalled();
    click("저장");
    await screen.findByText("이미 등록한 제품입니다.");
    expect(screen.getByText("저장")).toBeEnabled();
    enter("제품명", "다른 판본");
    click("저장");
    await screen.findByText("제품 정보를 수정했습니다");
    expect(api.updateProduct).toHaveBeenLastCalledWith("p1", {
      name: "다른 판본",
      if_unmodified_since: stamp,
    });
  });
  it("규격 편집 중 갱신이 도착하면 새 값을 오래된 값으로 덮지 않는다", async () => {
    vi.spyOn(api, "updateSku").mockResolvedValue({ id: "s1" } as never);
    const { qc } = openPage("?edit=sku&sku_id=s1");
    await screen.findByText("규격 저장");
    click("규격 저장");
    await screen.findByText("바뀐 내용이 없습니다.");
    enter("규격 용량 (ml)", "500");
    await act(async () => {
      qc.setQueryData(["products", "p1"], {
        ...product,
        skus: [{ id: "s1", volume_ml: 350, barcode: "8801234567890" }],
      });
    });
    await screen.findByText(/다른 곳에서 이 규격을 변경/);
    expect(screen.getByText("규격 저장")).toBeDisabled();
    expect(screen.getByLabelText("규격 용량 (ml)")).toHaveValue(500);
    expect(api.updateSku).not.toHaveBeenCalled();
  });
  it("삭제된 규격 바로가기는 새 규격을 만들지 않으며 중복 규격은 다시 입력할 수 있다", async () => {
    const view = openPage("?edit=sku&sku_id=gone");
    await screen.findByText("이 제품에 해당 규격이 없습니다.");
    expect(screen.queryByText("규격 저장")).toBeNull();
    view.unmount();
    vi.spyOn(api, "addSku")
      .mockRejectedValueOnce(new ApiError({ status: 409, detail: "중복된 규격" }))
      .mockResolvedValue({ id: "s2" } as never);
    openPage("?edit=sku");
    await screen.findByText("규격 저장");
    enter("규격 용량 (ml)", "700");
    act(() => onlineManager.setOnline(false));
    click("규격 저장");
    await screen.findByText(/오프라인입니다/);
    await act(async () => onlineManager.setOnline(true));
    expect(api.addSku).not.toHaveBeenCalled();
    click("규격 저장");
    await screen.findByText("중복된 규격");
    enter("규격 용량 (ml)", "350");
    click("규격 저장");
    await screen.findByText("규격을 저장했습니다");
    expect(api.addSku).toHaveBeenLastCalledWith("p1", { volume_ml: 350, barcode: null });
  });
  it("영수증 조회 실패와 빈 상태를 구분하고 등록 실패 때 다음 사진을 올릴 수 있다", async () => {
    vi.mocked(api.listPurchases).mockResolvedValue([
      { ...purchase, vendor_name: "시내점", purchased_on: null },
    ]);
    vi.mocked(api.listAttachments).mockRejectedValueOnce(new Error("failed")).mockResolvedValue([]);
    vi.spyOn(api, "uploadAttachment")
      .mockRejectedValueOnce(new ApiError({ status: 413, detail: "사진이 너무 큽니다." }))
      .mockResolvedValue({ id: "receipt" } as never);
    openPage("?tab=purchases");
    fireEvent.click(await screen.findByText("영수증"));
    await screen.findByText("영수증을 불러오지 못했습니다");
    expect(screen.getByText(/날짜 미기록 · 시내점/)).toBeInTheDocument();
    expect(screen.queryByText(/등록된 영수증이 없습니다/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /다시/ }));
    await screen.findByText("등록된 영수증이 없습니다.");
    const upload = screen.getByLabelText("영수증 추가");
    fireEvent.change(upload, { target: { files: [] } });
    expect(api.uploadAttachment).not.toHaveBeenCalled();
    fireEvent.change(upload, { target: { files: [new File(["large"], "large.jpg")] } });
    await screen.findByText("사진이 너무 큽니다.");
    fireEvent.change(upload, { target: { files: [new File(["small"], "small.jpg")] } });
    await screen.findByText("영수증을 등록했습니다");
    expect(vi.mocked(api.uploadAttachment).mock.calls[1]?.[0].get("purchase_id")).toBe("pu1");
  });
  it("영수증 삭제를 취소하거나 오류가 나면 기존 링크를 유지한다", async () => {
    vi.mocked(api.listAttachments).mockResolvedValue([
      { id: "photo", kind: "receipt", purchase_id: "pu1" },
    ] as never);
    vi.spyOn(api, "deleteAttachment").mockRejectedValue(new Error("failed"));
    openPage("?tab=purchases");
    fireEvent.click(await screen.findByText("영수증"));
    fireEvent.click(await screen.findByText("영수증 삭제"));
    click("취소");
    expect(api.deleteAttachment).not.toHaveBeenCalled();
    click("영수증 삭제");
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));
    await screen.findByText("영수증 삭제에 실패했습니다");
    click("취소");
    expect(screen.getByText("원본 보기")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByText("구매 영수증")).toBeNull());
  });
  it("조회 실패와 잘못된 구매 링크를 구별하고 재조회한 구매를 연다", async () => {
    vi.mocked(api.listPurchases).mockResolvedValue([]);
    vi.mocked(api.getPurchase)
      .mockRejectedValueOnce(new Error("failed"))
      .mockResolvedValue(purchase);
    openPage("?tab=purchases&purchase_id=pu1");
    await screen.findByText("선택한 구매를 불러오지 못했습니다");
    expect(screen.queryByText(/해당 구매 기록을 찾지 못했습니다/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /다시/ }));
    await screen.findByText("구매 기록 수정");
    click("구매 저장");
    await screen.findByText("바뀐 내용이 없습니다.");
    expect(api.updatePurchase).not.toHaveBeenCalled();
  });
  it("사진과 추천 조회 오류를 숨기지 않으며 평점이 없는 기록을 평균 분모로 표시하지 않는다", async () => {
    vi.mocked(api.productPhotos).mockRejectedValue(new Error("failed"));
    vi.mocked(api.similarProducts).mockRejectedValue(new Error("failed"));
    vi.mocked(api.getProduct).mockResolvedValue({
      ...product,
      tasting_count: 7,
      personal_rating: null,
      avg_tasting_rating: "8",
      effective_rating: "8",
    });
    openPage();
    await screen.findByText("사진을 불러오지 못했습니다");
    await screen.findByText("유사한 취향의 술을 불러오지 못했습니다");
    expect(screen.getByText("시음 평점 평균")).toBeInTheDocument();
    expect(screen.queryByText("시음 7회 평균")).toBeNull();
  });
  it("시음 조회 오류를 첫 시음으로 처리하지 않으며 재조회한 향·맛·여운을 구분한다", async () => {
    vi.mocked(api.listTastings)
      .mockRejectedValueOnce(new Error("failed"))
      .mockResolvedValue({
        items: [{ ...tasting, nose: "상큼", palate: "견과", finish: "가벼움" }],
      });
    openPage("?tab=tastings");
    await screen.findByText("시음 기록을 불러오지 못했습니다");
    expect(screen.queryByText("첫 시음 기록하기")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /다시/ }));
    await screen.findByText("향: 상큼 · 맛: 견과 · 여운: 가벼움");
  });
});
