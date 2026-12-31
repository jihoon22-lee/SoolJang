import { QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  api,
  type BottleItem,
  type DrinkableBottleItem,
  type ProductItem,
  type TastingItem,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { spokenDate, todayLocal } from "@/format";
import { QuickTastingDrawer } from "./QuickTastingDrawer";
import type { TastingTarget } from "./tastingForm";

const stamp = "2026-12-01T00:00:00Z";
const whisky = {
  id: "p1",
  name: "표본 위스키",
  abv: "46.0",
  category_path: ["위스키", "싱글몰트"],
  metrics: { in_stock_count: 3, unopened_count: 2 },
} as unknown as ProductItem;
const beer = {
  id: "p2",
  name: "표본 맥주",
  abv: "5.0",
  category_path: ["맥주"],
  metrics: { in_stock_count: 4, unopened_count: 4 },
} as unknown as ProductItem;
const gone = {
  id: "p3",
  name: "표본 와인",
  abv: "13.0",
  category_path: ["와인"],
  metrics: { in_stock_count: 0, unopened_count: 0 },
} as unknown as ProductItem;
const PRODUCTS = [whisky, beer, gone];

function bottleOf(product: ProductItem, over: Partial<DrinkableBottleItem>) {
  return {
    id: "b1",
    purchase_id: "pu1",
    label_no: 1,
    product_id: product.id,
    product_name: product.name,
    category_path: product.category_path,
    abv: product.abv,
    status: "open",
    volume_ml: 700,
    remaining_ml: 450,
    updated_at: stamp,
    ...over,
  } as DrinkableBottleItem;
}
const opened = bottleOf(whisky, {});
const unknown = bottleOf(whisky, { id: "b2", label_no: 2, remaining_ml: null });
const sealed = [3, 4].map((n) =>
  bottleOf(whisky, { id: `b${n}`, label_no: n, status: "unopened", remaining_ml: null }),
);
const cans = [1, 2, 3, 4].map((n) =>
  bottleOf(beer, {
    id: `c${n}`,
    purchase_id: "pu2",
    label_no: n,
    status: "unopened",
    volume_ml: 500,
    remaining_ml: null,
  }),
);
const BOTTLES = [opened, unknown, ...sealed, ...cans];

function show(target: TastingTarget = {}, onClose = vi.fn()) {
  const qc = createQueryClient();
  qc.setQueryData(["auth", "me"], { id: "u1" });
  const view = render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ToastProvider>
          <QuickTastingDrawer open target={target} onOpenChange={onClose} />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, onClose };
}
function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}
async function pick(name: string | RegExp) {
  fireEvent.click(await screen.findByRole("button", { name }));
}
function enter(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}
function choose(files: File[]) {
  fireEvent.change(screen.getByLabelText("시음 사진"), { target: { files } });
}
function score(value: number) {
  const group = screen.getByRole("group", { name: "평점 (10점 만점)" });
  return within(group).getByRole("button", { name: String(value) });
}
const photo = (name: string) => new File([name], name, { type: "image/jpeg" });
const sent = (call = 0) => vi.mocked(api.createTasting).mock.calls[call]?.[0];

beforeEach(() => {
  vi.spyOn(api, "listCategories").mockResolvedValue({
    items: [
      { id: "c-beer", name: "맥주", path: ["맥주"] },
      { id: "c-wine", name: "와인", path: ["와인"] },
    ] as never,
    max_depth: 1,
    depth_limit: 8,
  });
  vi.spyOn(api, "listDrinkableBottles").mockImplementation(async (params = {}) =>
    BOTTLES.filter(
      (b) =>
        (!params.bottle_id || b.id === params.bottle_id) &&
        (!params.product_id || b.product_id === params.product_id) &&
        (!params.status || b.status === params.status) &&
        (!params.q || b.product_name.includes(String(params.q))),
    ),
  );
  vi.spyOn(api, "listProducts").mockImplementation(async (params = {}) => ({
    items: PRODUCTS.filter((p) =>
      params.q ? p.name.includes(String(params.q)) : Boolean(p.metrics?.in_stock_count),
    ),
    next_cursor: null,
  }));
  vi.spyOn(api, "getProduct").mockImplementation(
    async (id) => PRODUCTS.find((p) => p.id === id) ?? ({ ...gone, id } as ProductItem),
  );
  vi.spyOn(api, "listTastings").mockResolvedValue({ items: [], next_cursor: null });
  vi.spyOn(api, "tastingTaxonomy").mockResolvedValue({
    flavors: {},
    tag_patterns: {},
    sensory_axes: [],
  });
  vi.spyOn(api, "createProduct").mockResolvedValue({ ...gone, id: "p-new" });
  vi.spyOn(api, "createTasting").mockResolvedValue({ id: "t1" } as TastingItem);
  vi.spyOn(api, "finishBottle").mockResolvedValue({ id: "b1", status: "finished" } as never);
  vi.spyOn(api, "uploadAttachment").mockResolvedValue({ id: "a1" } as never);
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("무엇을 마셨는지 고르기", () => {
  it("열린 병은 병마다, 안 딴 술은 한 줄로 보이고 없는 술은 찾을 때만 나온다", async () => {
    show();
    const open = await screen.findByRole("list", { name: "열린 병" });
    expect(within(open).getAllByRole("listitem")).toHaveLength(2);
    expect(within(open).getByText("450ml 남음")).toBeInTheDocument();
    expect(within(open).getByText("잔량 미기록")).toBeInTheDocument();
    const stock = screen.getByRole("list", { name: "안 딴 술" });
    expect(within(stock).getAllByRole("listitem")).toHaveLength(2);
    expect(within(stock).getByText(/안 딴 병 4/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "지금 없는 술" })).toBeNull();
    expect(screen.queryByRole("button", { name: "기록 저장" })).toBeNull();

    enter("술 찾기", "와인");
    const absent = await screen.findByRole("list", { name: "지금 없는 술" });
    expect(within(absent).getByText(/병 없이 기록/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("list", { name: "열린 병" })).toBeNull());
    fireEvent.keyDown(screen.getByLabelText("술 찾기"), { key: "Enter" });
    expect(api.createTasting).not.toHaveBeenCalled();
  });

  it("맥주를 고르면 한 병을 다 마신 것으로 시작해 저장 한 번에 병까지 비운다", async () => {
    const { onClose } = show();
    await pick(/^표본 맥주/);
    expect(await screen.findByText("오늘 따서 다 마신 병으로 옮깁니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("어느 병")).toHaveValue("c1");
    // 같은 날 산 같은 맥주 네 병은 고를 것이 없으므로 한 줄이다.
    expect(screen.getByRole("option", { name: /새 병 500ml · 4병/ })).toBeInTheDocument();
    fireEvent.click(score(7));
    click("기록 저장");
    expect(
      await screen.findByText("시음 기록을 저장하고 다 마신 병으로 옮겼습니다"),
    ).toBeInTheDocument();
    expect(sent()).toMatchObject({
      bottle_id: "c1",
      product_id: null,
      poured_ml: 500,
      bottle_remaining_ml: 0,
      rating: 7,
      tasted_on: todayLocal(),
    });
    expect(onClose).toHaveBeenCalledWith(false);
  });

  it("술을 바꾸면 양은 새 술에 맞추고 이미 쓴 메모와 평점은 남긴다", async () => {
    show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    click(/^두 잔/);
    expect(screen.getByText("병에 390ml 남습니다.")).toBeInTheDocument();
    fireEvent.click(score(8));
    enter("시음 메모", "적어 둔 말");
    click("바꾸기");
    expect(screen.queryByLabelText("시음 메모")).toBeNull();
    await pick(/^표본 맥주/);
    expect(await screen.findByText("오늘 따서 다 마신 병으로 옮깁니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("적어 둔 말");
    expect(score(8)).toHaveAttribute("aria-pressed", "true");
  });

  it("안 딴 병을 찾는 동안 다른 술을 고르면 늦게 온 답이 그 술을 바꾸지 않는다", async () => {
    const answer = Promise.withResolvers<DrinkableBottleItem[]>();
    const list = vi.mocked(api.listDrinkableBottles).getMockImplementation();
    vi.mocked(api.listDrinkableBottles).mockImplementation(async (params) =>
      params?.product_id === "p2" ? answer.promise : (list?.(params) ?? []),
    );
    show();
    await pick(/^표본 맥주/);
    await pick(/^표본 위스키450ml/);
    await screen.findByText("병에 420ml 남습니다.");
    await act(async () => answer.resolve(cans));
    expect(screen.getByLabelText("어느 병")).toHaveValue("b1");
    expect(screen.getByText("병에 420ml 남습니다.")).toBeInTheDocument();
  });

  it("고른 병을 병 없이로 바꾸면 장소를 묻고 제품만 적는다", async () => {
    show({ bottleId: "b1" });
    const select = await screen.findByLabelText("어느 병");
    await screen.findByRole("option", { name: /새 병 700ml · 2병/ });
    fireEvent.change(select, { target: { value: "" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "장소" }), {
      target: { value: "동네 바" },
    });
    expect(screen.queryByText(/남습니다/)).toBeNull();
    click("기록 저장");
    await waitFor(() => expect(api.createTasting).toHaveBeenCalled());
    expect(sent()).toMatchObject({ bottle_id: null, product_id: "p1", place: "동네 바" });
  });

  it("술과 병을 읽지 못하면 다시 시도할 수 있고 그 전에는 저장하지 않는다", async () => {
    vi.mocked(api.getProduct).mockRejectedValueOnce(new ApiError({ status: 422 }));
    show({ productId: "p3" });
    await screen.findByText(/술 정보를 불러오지 못했습니다/);
    click("기록 저장");
    expect(await screen.findByText("술 정보를 불러온 뒤 저장할 수 있습니다")).toBeInTheDocument();
    click("다시 시도");
    expect(await screen.findByText("표본 와인")).toBeInTheDocument();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ product_id: "p3" }));
  });

  it("병이 그사이 사라졌으면 병 없이 적지 않고 다시 고르게 한다", async () => {
    vi.spyOn(api, "getBottle").mockResolvedValue({ id: "b9", status: "gifted" } as BottleItem);
    show({ bottleId: "b9", productId: "p1" });
    expect(await screen.findByText(/고른 병은 이제 시음을 적을 수 없습니다/)).toBeInTheDocument();
    click("기록 저장");
    expect(await screen.findByText("마신 병을 다시 골라 주세요")).toBeInTheDocument();
    expect(api.createTasting).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("어느 병"), { target: { value: "b1" } });
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ bottle_id: "b1" }));
  });
});

describe("술장에 없는 술", () => {
  async function newDrink() {
    enter("술 찾기", "밖에서 만난 술");
    await pick("‘밖에서 만난 술’ 새 술로 적기");
  }

  it("이름과 주종만으로 적고, 시음 저장이 끊겨도 제품을 두 번 만들지 않는다", async () => {
    vi.mocked(api.createTasting).mockRejectedValueOnce(new Error("timeout"));
    show();
    await screen.findByRole("list", { name: "열린 병" });
    await newDrink();
    await screen.findByRole("option", { name: "맥주" });
    enter("주종", "c-beer");
    expect(screen.getByLabelText("마신 양 (ml)")).toHaveValue(250);
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    click("이전 요청 다시 확인");
    await screen.findByText("시음 기록을 저장했습니다");
    expect(api.createProduct).toHaveBeenCalledExactlyOnceWith(
      { name: "밖에서 만난 술", category_id: "c-beer" },
      expect.stringMatching(/-product$/),
    );
    const [one, two] = vi.mocked(api.createTasting).mock.calls;
    expect(one).toEqual(two);
    expect(one?.[0]).toMatchObject({ product_id: "p-new", bottle_id: null, poured_ml: 250 });
  });

  it("제품 저장이 끊기면 같은 요청으로 다시 확인한다", async () => {
    vi.mocked(api.createProduct).mockRejectedValueOnce(new Error("timeout"));
    show();
    await screen.findByRole("list", { name: "열린 병" });
    await newDrink();
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    expect(api.createTasting).not.toHaveBeenCalled();
    click("이전 요청 다시 확인");
    await screen.findByText("시음 기록을 저장했습니다");
    const [one, two] = vi.mocked(api.createProduct).mock.calls;
    expect(one).toEqual(two);
  });

  it("이미 있는 술이면 목록에서 고르라고 말하고 적던 내용은 남긴다", async () => {
    vi.mocked(api.createProduct).mockRejectedValueOnce(
      new ApiError({ status: 409, detail: "같은 이름·빈티지·도수의 제품이 이미 있습니다" }),
    );
    show();
    await screen.findByRole("list", { name: "열린 병" });
    await newDrink();
    enter("시음 메모", "맛있었다");
    click("기록 저장");
    expect(await screen.findByText(/이미 술장에 있는 술입니다/)).toBeInTheDocument();
    expect(screen.queryByText(/이전 요청의 저장 결과/)).toBeNull();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("맛있었다");
  });

  it("검색한 이름과 똑같은 술이 있으면 새로 적으라고 권하지 않는다", async () => {
    show();
    enter("술 찾기", "표본 와인");
    await screen.findByRole("list", { name: "지금 없는 술" });
    expect(screen.queryByRole("button", { name: /새 술로 적기/ })).toBeNull();
  });

  it("초성만 적었거나 글자를 아직 다 적지 않았으면 그대로 새 술로 만들지 않는다", async () => {
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([]);
    vi.mocked(api.listProducts).mockResolvedValue({ items: [], next_cursor: null });
    show();
    for (const unfinished of ["ㄱㄹㄷ", "글ㄹ"]) {
      enter("술 찾기", unfinished);
      await waitFor(() =>
        expect(api.listProducts).toHaveBeenLastCalledWith(
          expect.objectContaining({ q: unfinished }),
        ),
      );
      await screen.findByText(/찾는 술이 없습니다/);
      expect(screen.queryByRole("button", { name: /새 술로 적기/ })).toBeNull();
    }
    enter("술 찾기", "글렌");
    expect(await screen.findByRole("button", { name: "‘글렌’ 새 술로 적기" })).toBeInTheDocument();
    expect(screen.queryByText(/찾는 술이 없습니다/)).toBeNull();
  });
});

describe("마신 양과 병 상태", () => {
  it("잔량을 모르던 병은 지금 남은 양을 눌러 다음부터 계산되게 한다", async () => {
    show({ bottleId: "b2" });
    await screen.findByText(/잔량을 적은 적 없는 병입니다/);
    click("절반");
    expect(screen.getByText("병에 350ml 남은 것으로 적습니다.")).toBeInTheDocument();
    click("기록 저장");
    await waitFor(() =>
      expect(sent()).toMatchObject({ bottle_id: "b2", poured_ml: 30, bottle_remaining_ml: 350 }),
    );
  });

  it("남은 것보다 많이 적으면 보내지 않고, 비웠다고 하면 저장한다", async () => {
    show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    enter("마신 양 (ml)", "500");
    expect(screen.getByRole("alert")).toHaveTextContent("남은 450ml보다 많습니다");
    click("기록 저장");
    expect(api.createTasting).not.toHaveBeenCalled();
    click("병을 비웠음");
    expect(screen.getByText("다 마신 병으로 옮깁니다.")).toBeInTheDocument();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ poured_ml: 500, bottle_remaining_ml: 0 }));
  });

  it("다 마심으로 열면 남은 것을 다 마신 것으로 두고 평점을 받는다", async () => {
    show({ bottleId: "b1", productId: "p1", finishing: true });
    expect(await screen.findByText("다 마신 병 기록")).toBeInTheDocument();
    await screen.findByText("다 마신 병으로 옮깁니다.");
    expect(screen.getByLabelText("마신 양 (ml)")).toHaveValue(450);
    fireEvent.click(score(6));
    click("기록 저장");
    await screen.findByText("시음 기록을 저장하고 다 마신 병으로 옮겼습니다");
    expect(sent()).toMatchObject({ poured_ml: 450, bottle_remaining_ml: 0, rating: 6 });
    expect(api.finishBottle).not.toHaveBeenCalled();
  });

  it("기록 없이 비움만 표시하면 읽은 때의 병 상태를 함께 보내고 시음은 만들지 않는다", async () => {
    const { onClose } = show({ bottleId: "b1", productId: "p1", finishing: true });
    await screen.findByText("다 마신 병으로 옮깁니다.");
    vi.mocked(api.finishBottle).mockRejectedValueOnce(
      new ApiError({ status: 409, detail: "다른 곳에서 이 병이 바뀌었습니다" }),
    );
    click("기록 없이 비움만 표시");
    expect(await screen.findByText("다른 곳에서 이 병이 바뀌었습니다")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "기록 없이 비움만 표시" })).toBeEnabled(),
    );
    click("기록 없이 비움만 표시");
    await screen.findByText("다 마신 병으로 옮겼습니다");
    expect(api.finishBottle).toHaveBeenLastCalledWith("b1", {
      finished_on: todayLocal(),
      if_unmodified_since: stamp,
    });
    expect(onClose).toHaveBeenCalledWith(false);
    expect(api.createTasting).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
  });

  it("다 마심 창에서 병이나 술을 바꿔도 다 마신 것으로 적는다", async () => {
    show({ bottleId: "b1", productId: "p1", finishing: true });
    await screen.findByRole("option", { name: /새 병 700ml/ });
    fireEvent.change(screen.getByLabelText("어느 병"), { target: { value: "b3" } });
    expect(await screen.findByText("오늘 따서 다 마신 병으로 옮깁니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("마신 양 (ml)")).toHaveValue(700);
    click("바꾸기");
    await pick(/^표본 위스키450ml/);
    expect(await screen.findByText("다 마신 병으로 옮깁니다.")).toBeInTheDocument();
    // 병 없이 적으면 비울 병이 없다.
    fireEvent.change(screen.getByLabelText("어느 병"), { target: { value: "" } });
    expect(screen.queryByRole("button", { name: "기록 없이 비움만 표시" })).toBeNull();
    expect(screen.getByRole("button", { name: "취소" })).toBeInTheDocument();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ bottle_id: null, product_id: "p1" }));
    expect(sent()).not.toHaveProperty("bottle_remaining_ml");
  });

  it("평점이나 메모를 적은 뒤 비움만 표시하면 지워도 되는지 먼저 묻는다", async () => {
    show({ bottleId: "b1", productId: "p1", finishing: true });
    await screen.findByText("다 마신 병으로 옮깁니다.");
    enter("시음 메모", "마지막 잔");
    click("기록 없이 비움만 표시");
    expect(await screen.findByText("적은 내용은 저장하지 않을까요?")).toBeInTheDocument();
    expect(api.finishBottle).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "취소" }));
    await waitFor(() => expect(screen.getByLabelText("시음 메모")).toHaveValue("마지막 잔"));
    click("기록 없이 비움만 표시");
    await pick("저장하지 않고 비우기");
    await screen.findByText("다 마신 병으로 옮겼습니다");
    expect(api.finishBottle).toHaveBeenCalledTimes(1);
    expect(api.createTasting).not.toHaveBeenCalled();
  });

  it("이미 다 마신 병에는 마신 날 그대로 시음만 더한다", async () => {
    vi.spyOn(api, "getBottle").mockResolvedValue({
      id: "b8",
      purchase_id: "pu1",
      label_no: 8,
      status: "finished",
      volume_ml: 700,
      remaining_ml: 0,
      updated_at: stamp,
    } as BottleItem);
    show({ bottleId: "b8", productId: "p1", tastedOn: "2025-03-04" });
    expect(await screen.findByRole("option", { name: "다 마신 병 #8" })).toBeInTheDocument();
    expect(screen.getByText("이미 다 마신 병이라 잔량은 바뀌지 않습니다.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `날짜 ${spokenDate("2025-03-04")}` })).toBeVisible();
    expect(screen.queryByRole("button", { name: "병을 비웠음" })).toBeNull();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ bottle_id: "b8", tasted_on: "2025-03-04" }));
    expect(sent()).not.toHaveProperty("bottle_remaining_ml");
  });
});

describe("곁들여 남기는 것", () => {
  it("날짜·장소·사람은 누른 칸만 펴고, 최근에 적은 값을 눌러 채운다", async () => {
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [
        { id: "t1", tasted_on: "2025-03-04", place: "집", companions: "친구" },
        { id: "t2", tasted_on: "2025-03-03", place: "집", companions: null },
        { id: "t3", tasted_on: "2025-03-02", place: "단골 바", companions: null },
      ] as TastingItem[],
      next_cursor: null,
    });
    show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    expect(screen.queryByLabelText("시음 날짜")).toBeNull();
    click("날짜 오늘");
    click("어제");
    expect(screen.getByRole("button", { name: "날짜 어제" })).toBeInTheDocument();
    click("장소");
    expect(screen.queryByLabelText("시음 날짜")).toBeNull();
    await pick("단골 바");
    expect(screen.getByRole("button", { name: "장소 단골 바" })).toBeInTheDocument();
    click("누구와");
    await pick("친구");
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ place: "단골 바", companions: "친구" }));
    expect(sent()?.tasted_on).not.toBe(todayLocal());
  });

  it("지난 시음을 평점 곁에 보이고, 시음이 없으면 내 총평을 보인다", async () => {
    vi.mocked(api.listTastings).mockResolvedValue({
      items: [{ id: "t1", tasted_on: "2025-03-04", rating: 8, note: "꿀 향" }] as TastingItem[],
      next_cursor: null,
    });
    const first = show({ bottleId: "b1", productId: "p1" });
    expect(
      await screen.findByText("지난 기록 · 2025년 3월 4일 · 8 / 10 · 꿀 향"),
    ).toBeInTheDocument();
    first.unmount();
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.getProduct).mockResolvedValue({
      ...whisky,
      personal_rating: 7,
      note: "총평 메모",
    });
    show({ bottleId: "b1", productId: "p1" });
    expect(await screen.findByText("내 총평 · 7 / 10 · 총평 메모")).toBeInTheDocument();
  });

  it("메모에 적은 말에 맞는 태그를 보여 주기만 하고, 누른 것만 붙여 저장한다", async () => {
    const tags = ["바닐라", "꿀", "피트"];
    vi.mocked(api.tastingTaxonomy).mockResolvedValue({
      flavors: { whisky: tags, beer: ["홉"] },
      tag_patterns: Object.fromEntries([...tags, "홉"].map((tag) => [tag, `(?:(?!))|(${tag})`])),
      sensory_axes: [],
    });
    show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    expect(api.tastingTaxonomy).not.toHaveBeenCalled();
    enter("시음 메모", "꿀 뒤에 바닐라. 홉은 아니다");
    const found = await screen.findByRole("group", { name: "메모에 맞는 태그" });
    const chips = within(found).getAllByRole("button");
    expect(chips.map((chip) => chip.textContent)).toEqual(["#꿀", "#바닐라"]);
    for (const chip of chips) expect(chip).toHaveAttribute("aria-pressed", "false");

    for (const chip of chips) fireEvent.click(chip);
    fireEvent.click(within(found).getByRole("button", { name: "#꿀" }));
    expect(screen.getByRole("button", { name: /^향·맛·여운 자세히1개 적음/ })).toBeInTheDocument();
    // 말을 지워도 이미 붙인 태그는 남는다.
    enter("시음 메모", "좋았다");
    expect(screen.queryByRole("group", { name: "메모에 맞는 태그" })).toBeNull();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ note: "좋았다", flavor_tags: ["바닐라"] }));
  });

  it("맛을 고를 목록을 읽지 못해도 메모는 그대로 저장한다", async () => {
    vi.mocked(api.tastingTaxonomy).mockRejectedValue(new ApiError({ status: 422 }));
    show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    enter("시음 메모", "꿀 향");
    await waitFor(() => expect(api.tastingTaxonomy).toHaveBeenCalled());
    expect(screen.queryByRole("group", { name: "메모에 맞는 태그" })).toBeNull();
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ note: "꿀 향", flavor_tags: [] }));
  });

  it("사진을 여러 장 붙이고, 실패한 장만 하나씩 다시 보낸다", async () => {
    vi.mocked(api.uploadAttachment)
      .mockResolvedValueOnce({ id: "a1" } as never)
      .mockRejectedValueOnce(new Error("lost"))
      .mockRejectedValueOnce(new Error("lost"));
    const { onClose } = show({ bottleId: "b1" });
    await screen.findByText("병에 420ml 남습니다.");
    choose([photo("1.jpg"), photo("2.jpg")]);
    choose([photo("3.jpg"), photo("4.jpg")]);
    expect(screen.getByText("사진 4장")).toBeInTheDocument();
    click("4.jpg 빼기");
    expect(
      within(screen.getByRole("list", { name: "붙일 사진" })).getAllByRole("img"),
    ).toHaveLength(3);
    click("기록 저장");
    expect(await screen.findAllByText(/시음은 저장되었으나/)).toHaveLength(2);
    const names = () =>
      vi.mocked(api.uploadAttachment).mock.calls.map(([form]) => (form.get("file") as File).name);
    expect(names()).toEqual(["1.jpg", "2.jpg", "3.jpg"]);
    const [second] = screen.getAllByRole("button", { name: "시음 사진만 다시 보내기" });
    if (second) fireEvent.click(second);
    await waitFor(() =>
      expect(screen.getAllByRole("button", { name: "시음 사진만 다시 보내기" })).toHaveLength(1),
    );
    click("시음 사진만 다시 보내기");
    await waitFor(() => expect(onClose).toHaveBeenCalledWith(false));
    expect(names()).toEqual(["1.jpg", "2.jpg", "3.jpg", "2.jpg", "3.jpg"]);
    expect(api.createTasting).toHaveBeenCalledTimes(1);
  });
});

describe("답을 받지 못한 저장", () => {
  it("병이 그사이 비었어도 저장 버튼은 보냈던 내용을 그대로 다시 보낸다", async () => {
    vi.mocked(api.createTasting).mockRejectedValueOnce(new Error("timeout"));
    const first = show({ bottleId: "c1", productId: "p2" });
    await screen.findByText("오늘 따서 다 마신 병으로 옮깁니다.");
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    first.unmount();
    // 첫 요청은 저장됐다. 다시 열면 병은 이미 다 마신 상태다.
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([]);
    vi.spyOn(api, "getBottle").mockResolvedValue({
      ...cans[0],
      status: "finished",
      remaining_ml: 0,
    } as unknown as BottleItem);
    show({ bottleId: "c1", productId: "p2" });
    await screen.findByText("이미 다 마신 병이라 잔량은 바뀌지 않습니다.");
    click("기록 저장");
    await screen.findByText("시음 기록을 저장했습니다");
    const [one, two] = vi.mocked(api.createTasting).mock.calls;
    expect(one?.[0]).toMatchObject({ poured_ml: 500, bottle_remaining_ml: 0 });
    expect(two).toEqual(one);
    expect(localStorage.length).toBe(0);
  });

  it("남은 양이 이미 줄어 모자라 보여도 막지 않고 다시 확인한다", async () => {
    vi.mocked(api.createTasting).mockRejectedValueOnce(new Error("timeout"));
    const first = show({ bottleId: "b1", productId: "p1" });
    await screen.findByText("병에 420ml 남습니다.");
    enter("마신 양 (ml)", "300");
    click("기록 저장");
    await screen.findByText(/이전 요청의 저장 결과/);
    first.unmount();
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([{ ...opened, remaining_ml: 150 }]);
    show({ bottleId: "b1", productId: "p1" });
    await screen.findByRole("option", { name: /150ml 남음/ });
    click("기록 저장");
    await screen.findByText("시음 기록을 저장했습니다");
    const [one, two] = vi.mocked(api.createTasting).mock.calls;
    expect(two).toEqual(one);
  });

  it("저장하는 동안 창을 닫아도 올리지 못한 사진을 알린다", async () => {
    const saved = Promise.withResolvers<TastingItem>();
    vi.mocked(api.createTasting).mockReturnValueOnce(saved.promise);
    vi.mocked(api.uploadAttachment).mockRejectedValueOnce(new Error("lost"));
    const qc = createQueryClient();
    qc.setQueryData(["auth", "me"], { id: "u1" });
    const page = (open: boolean) => (
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <ToastProvider>
            <QuickTastingDrawer open={open} target={{ bottleId: "b1" }} onOpenChange={vi.fn()} />
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );
    const view = render(page(true));
    await screen.findByText("병에 420ml 남습니다.");
    choose([photo("1.jpg")]);
    click("기록 저장");
    await waitFor(() => expect(api.createTasting).toHaveBeenCalled());
    view.rerender(page(false));
    await act(async () => saved.resolve({ id: "t1" } as TastingItem));
    expect(await screen.findByText(/사진 1장은 올리지 못했습니다/)).toBeInTheDocument();
  });
});

describe("예전 창이 남긴 초안", () => {
  const KEY = "sooljang.draft.entry.u1.tasting.bottle.b1";
  // v2.0.3 의 칸 그대로. 새 칸이 없다.
  const old = {
    mode: "bottle",
    bottleId: "b1",
    productId: "",
    tastedOn: "2026-12-20",
    pouredMl: "30",
    rating: 8,
    place: " 집 ",
    companions: "",
    nose: "꿀",
    palate: "",
    finish: "",
    note: "기존",
    flavorTags: ["꿀"],
    sensory: { finish: 2, body: 4 },
  };
  function keep(pending: object | null, fields: object = old) {
    localStorage.setItem(
      KEY,
      JSON.stringify({ revision: "r1", fields, pending, progress: {}, savedEarlier: false }),
    );
  }

  it("확인하지 못한 요청을 같은 키와 같은 내용으로 다시 확인한다", async () => {
    keep({ key: "old-key", fields: old });
    show({ bottleId: "b1" });
    expect(screen.queryByRole("button", { name: "현재 입력을 새 기록으로 준비" })).toBeNull();
    click("이전 요청 다시 확인");
    await screen.findByText("시음 기록을 저장했습니다");
    expect(api.createTasting).toHaveBeenCalledExactlyOnceWith(
      {
        bottle_id: "b1",
        product_id: null,
        tasted_on: "2026-12-20",
        poured_ml: 30,
        rating: 8,
        place: "집",
        companions: null,
        nose: "꿀",
        palate: null,
        finish: null,
        note: "기존",
        flavor_tags: ["꿀"],
        sensory_profile: { body: 4, finish: 2 },
      },
      "old-key",
    );
    expect(localStorage.length).toBe(0);
  });

  it("쓰던 내용을 그대로 이어서 저장한다", async () => {
    keep(null);
    show({ bottleId: "b1" });
    expect(screen.getByText(/작성하던 초안을 불러왔습니다/)).toBeInTheDocument();
    expect(screen.getByLabelText("시음 메모")).toHaveValue("기존");
    expect(screen.getByLabelText("향")).toHaveValue("꿀");
    await screen.findByText("병에 420ml 남습니다.");
    click("기록 저장");
    await waitFor(() => expect(sent()).toMatchObject({ note: "기존", poured_ml: 30, rating: 8 }));
  });
});
