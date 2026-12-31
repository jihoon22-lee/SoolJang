import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  api,
  type DrinkableBottleItem,
  type ProductItem,
  type TastingItem,
  type WishlistItem,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { CellarPage } from "./CellarPage";
import { HomePage } from "./HomePage";
import { TastingLogPage } from "./TastingLogPage";
import { WishlistSection } from "./WishlistSection";

const actions = {
  openQuickPour: vi.fn(),
  openQuickIntake: vi.fn(),
  openSommelier: vi.fn(),
  openBarcodeScan: vi.fn(),
};
const product = {
  id: "p1",
  name: "시험용 버번",
  category_path: ["위스키", "버번 위스키"],
  abv: "45.0",
  vintage: 2020,
  effective_rating: "8",
  cover_attachment_id: null,
  tags: [],
  metrics: { in_stock_count: 2, avg_paid_price: "90000", price_per_100ml: "12000" },
} as unknown as ProductItem;
const tasting = {
  id: "t1",
  product_id: "p1",
  product_name: "시험용 버번",
  category_path: ["위스키"],
  tasted_on: "2026-12-01",
  poured_ml: 30,
  rating: 8,
  place: "집",
  note: "바닐라가 길게 남는다",
  flavor_tags: ["바닐라"],
  bottle_id: "b1",
  updated_at: "2026-12-01T00:00:00Z",
} as unknown as TastingItem;
const bottle = {
  id: "b1",
  product_id: "p1",
  product_name: "시험용 버번",
  category_path: ["위스키"],
  volume_ml: 750,
  remaining_ml: 300,
  storage_location_name: "거실장",
  shelf_life_advice: { level: "drink_soon", label: "먼저 마시기" },
} as unknown as DrinkableBottleItem;
const wish = {
  id: "w1",
  name: "시험용 위시",
  vintage: 2018,
  abv: "46.0",
  volume_ml: 700,
  target_price: "100000",
  currency: "KRW",
  reference_urls: [],
} as unknown as WishlistItem;

function mount(path = "/cellar") {
  const onPourBottle = vi.fn();
  const view = render(
    <QueryClientProvider client={createQueryClient()}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route
              path="/"
              element={<HomePage quickActions={actions} onPourBottle={onPourBottle} />}
            />
            <Route path="/cellar" element={<CellarPage quickActions={actions} />} />
            <Route path="/cellar/:productId" element={<Link to="/cellar">셀러로</Link>} />
            <Route path="/tastings" element={<TastingLogPage onOpenQuickPour={vi.fn()} />} />
            <Route path="/wish" element={<WishlistSection />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { ...view, onPourBottle };
}
const showList = () => fireEvent.click(screen.getByRole("button", { name: "목록으로 보기" }));
const listPressed = () =>
  screen.getByRole("button", { name: "목록으로 보기" }).getAttribute("aria-pressed");

describe("카드와 목록 전환", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, "listProducts").mockResolvedValue({ items: [product], next_cursor: null });
    vi.spyOn(api, "listCategories").mockResolvedValue({ items: [], total: 0 } as never);
    vi.spyOn(api, "listStorageLocations").mockResolvedValue([]);
    vi.spyOn(api, "listTags").mockResolvedValue([]);
    vi.spyOn(api, "statsSummary").mockResolvedValue({ opened_count: 1 } as never);
    vi.spyOn(api, "listDrinkSoonBottles").mockResolvedValue([] as never);
    vi.spyOn(api, "listDrinkableBottles").mockResolvedValue([bottle]);
    vi.spyOn(api, "listTastings").mockResolvedValue({
      items: [tasting],
      next_cursor: null,
    } as never);
    vi.spyOn(api, "tastingCalendar").mockResolvedValue([]);
    vi.spyOn(api, "listWishlist").mockResolvedValue([wish]);
  });
  afterEach(() => {
    cleanup();
    onlineManager.setOnline(true);
    vi.restoreAllMocks();
  });

  it("셀러는 상세를 다녀오거나 다시 열어도 고른 목록으로 보인다", async () => {
    const { unmount } = mount();
    await screen.findByText("시험용 버번");
    expect(screen.queryByRole("table")).toBeNull();
    showList();
    const row = within(screen.getByRole("table")).getByRole("link", { name: "시험용 버번" });
    fireEvent.click(row);
    fireEvent.click(await screen.findByText("셀러로"));
    await screen.findByRole("table");
    expect(listPressed()).toBe("true");
    unmount();
    mount();
    await screen.findByRole("table");
  });

  it("셀러 목록은 사진과 함께 보유·가격·평점을 한 줄에 보여주고 선택할 수 있다", async () => {
    localStorage.setItem("sooljang.view.cellar", "list");
    mount();
    const table = await screen.findByRole("table");
    expect(within(table).getByRole("columnheader", { name: "사진" })).toBeInTheDocument();
    // 좁은 화면은 보유 칸을 접고 평점 아래에 병 수를 적는다.
    expect(within(table).getByRole("cell", { name: /^8 \/ 10\s*보유\s*2병$/ })).toBeInTheDocument();
    fireEvent.click(within(table).getByLabelText("시험용 버번 선택"));
    expect(screen.getByText("1개 선택됨")).toBeInTheDocument();
  });

  it("목록을 고른 셀러는 불러오는 동안에도 목록 모양으로 기다린다", () => {
    localStorage.setItem("sooljang.view.cellar", "list");
    vi.spyOn(api, "listProducts").mockReturnValue(new Promise(() => {}));
    mount();
    expect(screen.getByTestId("row-skeleton")).toBeInTheDocument();
  });

  it("오프라인 셀러도 같은 보기 방식을 따르고 선택 칸은 보이지 않는다", async () => {
    localStorage.setItem("sooljang.view.cellar", "list");
    const qc = createQueryClient();
    qc.setQueryData(["products", "infinite", {}], { pages: [{ items: [product] }] });
    onlineManager.setOnline(false);
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <MemoryRouter>
            <CellarPage quickActions={actions} />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>,
    );
    expect(within(screen.getByRole("table")).getByText("시험용 버번")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "카드로 보기" }));
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("시음 노트 목록은 한 줄로 줄이되 수정과 삭제를 남긴다", async () => {
    mount("/tastings");
    await screen.findByText("시험용 버번");
    showList();
    const list = screen.getByRole("list", { name: "시음 기록 목록" });
    expect(within(list).getByText(/2026-12-01/)).toBeInTheDocument();
    expect(within(list).getByText("바닐라가 길게 남는다")).toBeInTheDocument();
    expect(within(list).queryByText("#바닐라")).toBeNull();
    expect(within(list).getByLabelText("시음 수정")).toBeInTheDocument();
    fireEvent.click(within(list).getByLabelText("시음 삭제"));
    expect(await screen.findByText("이 시음 기록을 삭제할까요?")).toBeInTheDocument();
  });

  it("홈은 열린 병과 최근 시음을 함께 목록으로 바꾸고 한 잔 기록을 바로 연다", async () => {
    const { onPourBottle } = mount("/");
    await screen.findByText("최근 시음 기록");
    await waitFor(() => expect(screen.getAllByText("시험용 버번").length).toBeGreaterThan(1));
    showList();
    const open = screen.getByRole("list", { name: "열려 있는 병 목록" });
    expect(within(open).getByText(/300ml/)).toBeInTheDocument();
    expect(within(open).getByText("먼저 마시기")).toBeInTheDocument();
    fireEvent.click(within(open).getByRole("button", { name: /한 잔/ }));
    expect(onPourBottle).toHaveBeenCalledWith("b1", { productId: "p1" });
    const recent = screen.getByRole("list", { name: "최근 시음 목록" });
    expect(within(recent).getByText("8 / 10")).toBeInTheDocument();
  });

  it("홈의 먼저 마실 병은 세 병부터 모두 펼쳐 볼 수 있고, 잔량을 모르면 모른다고 적는다", async () => {
    vi.mocked(api.listDrinkSoonBottles).mockResolvedValue(
      [1, 2, 3, 4, 5, 6, 7, 8].map((n) => ({
        ...bottle,
        id: `soon${n}`,
        product_name: `먼저 ${n}`,
        remaining_ml: n === 1 ? null : 300,
      })),
    );
    const { onPourBottle } = mount("/");
    const soon = within(await screen.findByRole("list", { name: "지금 먼저 마시면 좋은 병" }));
    expect(soon.getAllByRole("listitem")).toHaveLength(3);
    expect(soon.getAllByText(/^잔량/).map((el) => el.textContent)).toEqual([
      "잔량 미기록",
      "잔량 300ml / 750ml",
      "잔량 300ml / 750ml",
    ]);
    // 받아 온 만큼만 더 보인다고 적으므로 서버가 한 번에 주는 최대치로 묻는다.
    expect(api.listDrinkSoonBottles).toHaveBeenCalledWith(50);
    fireEvent.click(screen.getByRole("button", { name: "5병 더 보기" }));
    expect(soon.getAllByRole("listitem")).toHaveLength(8);
    fireEvent.click(soon.getAllByRole("button", { name: "한 잔" }).at(-1) as HTMLElement);
    expect(onPourBottle).toHaveBeenCalledWith("soon8", { productId: "p1" });
  });

  it("홈의 큰 수는 천 단위로 끊어 적는다", async () => {
    vi.mocked(api.statsSummary).mockResolvedValue({
      in_stock_count: 1730,
      unopened_count: 1715,
      opened_count: 15,
      consumed_count: 2450,
      purchased_count: 4200,
      vendor_count: 7,
      inventory_value_at_cost: "61234500",
    } as never);
    mount("/");
    expect(await screen.findByText("1,730")).toBeInTheDocument();
    expect(screen.getByText("미개봉 1,715 · 개봉 15")).toBeInTheDocument();
    expect(screen.getByText("61,234,500원")).toBeInTheDocument();
    expect(screen.getByText("총 구매 4,200병 · 거래처 7곳")).toBeInTheDocument();
  });

  it("시음 노트 카드는 평점과 병 없이 마신 기록을 이름 아래 한 줄에 적는다", async () => {
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [
        { ...tasting, companions: "가족" },
        { ...tasting, id: "t2", rating: null, bottle_id: null, place: null },
      ],
      next_cursor: null,
    });
    mount("/tastings");
    await screen.findAllByText("시험용 버번");
    const lines = screen.getAllByText("2026-12-01").map((date) => date.parentElement?.textContent);
    expect(lines).toEqual([
      "8 / 10 · 2026-12-01 · 30ml · 집 · 가족",
      "2026-12-01 · 30ml · 병 없이",
    ]);
  });

  it("위시리스트 목록에서도 시세 조회와 구매 전환을 할 수 있다", async () => {
    mount("/wish");
    await screen.findByText("시험용 위시");
    showList();
    const list = screen.getByRole("list", { name: "위시리스트 목록" });
    expect(within(list).getByText(/목표가/)).toBeInTheDocument();
    expect(within(list).getByRole("button", { name: "AI 시세 조회" })).toBeInTheDocument();
    fireEvent.click(within(list).getByRole("button", { name: "구매 전환" }));
    expect(await screen.findByText("구매 전환: 시험용 위시")).toBeInTheDocument();
  });
});
