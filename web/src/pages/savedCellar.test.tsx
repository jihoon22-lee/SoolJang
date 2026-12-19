import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { api, type ProductItem } from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { CommandPalette } from "@/components/CommandPalette";
import { BottleVisual } from "@/components/ui/primitives";
import { ToastProvider } from "@/components/ui/Toast";
import { cachedProducts, searchSaved } from "@/lib/savedCellar";
import { CellarPage } from "./CellarPage";
import { ProductDetailPage } from "./ProductDetailPage";

const whisky = {
  id: "p1",
  name: "제품 번호 1",
  name_en: "Orchard Juice",
  search_aliases: ["과일 위스키 12"],
  cover_attachment_id: "a1",
  note: "내 보관 메모",
  metrics: { in_stock_count: 2 },
} as ProductItem;
const actions = {
  openQuickPour: vi.fn(),
  openQuickIntake: vi.fn(),
  openSommelier: vi.fn(),
  openBarcodeScan: vi.fn(),
};
function saved() {
  const qc = createQueryClient();
  const key = ["products", "infinite"];
  qc.setQueryData(
    [...key, { q: "과거" }],
    { pages: [{ items: [{ ...whisky, name: "지난 이름" }] }] },
    { updatedAt: 10 },
  );
  qc.setQueryData(
    [...key, { sort: "updated_at", order: "desc", limit: 60 }],
    {
      pages: [
        {
          items: [
            whisky,
            { ...whisky, id: "p2", name: "사과주", search_aliases: [], name_en: null },
          ],
        },
      ],
      pageParams: [null],
    },
    { updatedAt: 20 },
  );
  return qc;
}
afterEach(() => {
  cleanup();
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
it("저장된 셀러의 이름·별칭·초성을 검색하고 미저장 상세 이력은 안내한다", async () => {
  onlineManager.setOnline(false);
  const get = vi.spyOn(api, "listProducts");
  const detail = vi.spyOn(api, "getProduct");
  const qc = saved();
  render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={["/cellar"]}>
          <Routes>
            <Route path="/cellar" element={<CellarPage quickActions={actions} />} />
            <Route
              path="/cellar/:productId"
              element={<ProductDetailPage onPourBottle={vi.fn()} onPourBarProduct={vi.fn()} />}
            />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
  expect(screen.getByText(/저장된 2종 중 2종/)).toBeInTheDocument();
  expect(screen.queryByText("지난 이름")).toBeNull();
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.queryByText("전체 CSV")).toBeNull();
  const input = screen.getByLabelText("저장한 제품 검색");
  for (const value of ["orchard", "과일 위스키", "ㄱㅇ 12"]) {
    fireEvent.change(input, { target: { value } });
    expect(screen.getByText(/2종 중 1종/)).toBeInTheDocument();
  }
  fireEvent.change(input, { target: { value: "품절" } });
  expect(screen.getByText(/저장한 목록에서 일치하는 제품이 없습니다/)).toBeInTheDocument();
  fireEvent.change(input, { target: { value: "제품" } });
  fireEvent.click(screen.getByText(whisky.name));
  await screen.findByText("내 보관 메모");
  expect(screen.getByText(/상세 이력이 이 기기에 저장되지 않았습니다/)).toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
  expect(detail).not.toHaveBeenCalled();
});
it("명령 팔레트도 오프라인에서는 저장된 제품의 정확한 이름을 먼저 제시한다", async () => {
  onlineManager.setOnline(false);
  const qc = saved();
  const exact = { ...whisky, id: "exact", name: "제품" };
  const rows = cachedProducts(qc);
  expect(
    searchSaved([...rows, exact, { ...whisky, name: "다른 제품" }], "제품").map((r) => r.name),
  ).toEqual(["제품", "제품 번호 1", "다른 제품"]);
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <CommandPalette open onOpenChange={vi.fn()} onQuickAction={vi.fn()} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByText("이 기기에 저장된 제품")).toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Juice" } });
  await screen.findByText("제품 번호 1");
  expect(screen.queryByText("사과주")).toBeNull();
  await qc.invalidateQueries({ queryKey: ["products", "infinite"] });
  expect(cachedProducts(qc)).toHaveLength(0);
});
it("사진을 읽지 못하면 기본 병 그림을 표시하고 다른 사진은 다시 로드한다", () => {
  const view = render(<BottleVisual attachmentId="photo-a" alt="위스키" />);
  fireEvent.error(screen.getByAltText("위스키"));
  expect(screen.queryByRole("img")).toBeNull();
  expect(view.container.querySelector("svg")).not.toBeNull();
  view.rerender(<BottleVisual attachmentId="photo-b" alt="와인" />);
  expect(screen.getByAltText("와인")).toHaveAttribute(
    "src",
    "/api/v1/attachments/photo-b/content?size=thumb",
  );
});
