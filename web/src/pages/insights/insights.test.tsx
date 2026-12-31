import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  api,
  type PeriodInsights,
  type Schemas,
  type Story,
  type StoryPick,
  type TimeSeriesPoint,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { InsightsWishPage } from "../InsightsWishPage";

function drink(id: string, rating: string | null = "9.0"): StoryPick["drink"] {
  return { id, name: `표본 ${id}`, path: ["양주", "위스키"], cover_id: null, rating };
}
function pick(id: string, over: Partial<StoryPick> = {}): StoryPick {
  return { drink: drink(id), reason: `${id}의 까닭`, bottle_id: null, ...over };
}
function picks(count: number, total = count, first = 1): Schemas["StoryPicksOut"] {
  return { total, items: Array.from({ length: count }, (_, i) => pick(`p${first + i}`)) };
}
function type(name: string, over: Partial<Schemas["StoryTypeOut"]> = {}) {
  return {
    name,
    path: ["양주", name],
    category_id: "c1",
    count: 5,
    mean: "9.0",
    scores: [0, 0, 0, 0, 0, 0, 0, 0, 2, 1, 2],
    stance: "high",
    words: [],
    favorites: [drink("t1", "10.0")],
    ...over,
  } satisfies Schemas["StoryTypeOut"];
}

const NOTHING: Story = {
  rated_count: 0,
  liked_count: 0,
  mean: null,
  taste: [],
  types: [],
  words: [],
  prices: [],
  compared_count: 0,
  worth: picks(0),
  unworth: picks(0),
  rebuy: picks(0),
  same_money: [],
  now: [],
  spending: [],
  spending_note: null,
};
const QUIET: PeriodInsights = {
  date_from: null,
  date_to: null,
  purchases_count: 0,
  bottles_bought: 0,
  spend_total: "0",
  unpriced_purchases_count: 0,
  tastings_count: 0,
  poured_ml_total: 0,
  avg_tasting_rating: null,
  rated_tastings_count: 0,
  monthly_series: [],
  unrated_in_stock_count: 0,
  missing_price_purchases_count: 0,
  undated_purchases_count: 0,
};
const month = (key: string, over: Partial<TimeSeriesPoint> = {}): TimeSeriesPoint => ({
  month: key,
  bottle_count: 0,
  paid_total: null,
  tasting_count: 0,
  poured_ml: 0,
  ...over,
});
const cell = (name: string, value: string | null, bottles = 2) => ({
  row_key: name,
  row_label: name,
  column_key: null,
  column_label: "",
  value,
  bottle_count: bottles,
});

function tell(story: Partial<Story>) {
  vi.mocked(api.statsStory).mockResolvedValue({ ...NOTHING, rated_count: 1, ...story });
}
let qc: QueryClient;
function show() {
  qc = createQueryClient();
  qc.setDefaultOptions({ queries: { retry: false } });
  const onPour = vi.fn();
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/insights"]}>
        <ToastProvider>
          <InsightsWishPage onPourBottle={onPour} />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return onPour;
}
const part = (name: string) => screen.findByRole("region", { name });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
/** 접힌 줄을 편다. jsdom은 눌러도 toggle을 알리지 않아 브라우저가 하는 일을 대신한다. */
function unfold(text: string | RegExp, within_: HTMLElement = document.body) {
  const details = within(within_).getByText(text).closest("details");
  if (!details) throw new Error(`접힌 줄이 없습니다: ${text}`);
  details.open = true;
  fireEvent(details, new Event("toggle"));
  return details;
}

beforeEach(() => {
  vi.spyOn(api, "statsStory").mockResolvedValue(NOTHING);
  vi.spyOn(api, "statsInsights").mockResolvedValue(QUIET);
  vi.spyOn(api, "statsPivot").mockResolvedValue([]);
  vi.spyOn(api, "statsRankings").mockResolvedValue({
    by_bottle_price: [],
    by_total_spend: [],
    by_price_per_100ml: [],
    by_personal_rating: [],
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("내 취향", () => {
  it("문장을 먼저 읽고, 종류를 누르면 점수와 술을 근거로 본다", async () => {
    tell({
      rated_count: 12,
      liked_count: 3,
      mean: "6.3",
      taste: ["가 위스키에 점수를 후하게 줬습니다.", "더 준 맛은 피트·훈연입니다."],
      types: [
        type("가 위스키", { words: ["꿀", "바닐라·카라멜"] }),
        type("나 위스키", { stance: "even", count: 6, mean: "6.0" }),
      ],
    });
    show();
    const taste = await part("내 취향");
    // 가운뎃점 앞뒤에는 줄을 나누지 않게 하는 보이지 않는 글자가 있다.
    expect(taste.textContent?.replaceAll("\u2060", "")).toContain(
      "가 위스키에 점수를 후하게 줬습니다. 더 준 맛은 피트·훈연입니다.",
    );
    expect(taste).toHaveTextContent(
      "점수를 남긴 술 12종 · 술마다 준 점수의 평균 6.3점 · 8점 이상 3종",
    );
    // 점수가 갈리지 않은 종류는 눌러야 나온다.
    expect(within(taste).queryByText("나 위스키")).toBeNull();
    press("1종류 더 보기");
    expect(within(taste).getByText("나 위스키")).toBeInTheDocument();
    press("접기");
    expect(within(taste).queryByText("나 위스키")).toBeNull();

    expect(within(taste).queryByRole("link", { name: "표본 t1" })).toBeNull();
    const row = unfold("가 위스키", taste);
    expect(row).toHaveTextContent("10점 2종 · 9점 1종 · 8점 2종");
    expect(row).toHaveTextContent("다른 종류보다 자주 적은 맛은 꿀, 바닐라·카라멜입니다.");
    expect(within(row).getByRole("link", { name: "표본 t1" })).toHaveAttribute(
      "href",
      "/cellar/t1",
    );
    expect(within(row).getByRole("link", { name: "가 위스키 모두 보기" })).toHaveAttribute(
      "href",
      "/cellar?category_id=c1&sort=personal_rating&order=desc",
    );
  });

  it("뚜렷하게 갈린 종류가 없으면 종류를 여섯까지 보인다", async () => {
    tell({
      types: Array.from({ length: 8 }, (_, i) =>
        type(`종류 ${i + 1}`, { stance: "even", category_id: null }),
      ),
    });
    show();
    const taste = await part("내 취향");
    expect(within(taste).getByText("종류 6")).toBeInTheDocument();
    expect(within(taste).queryByText("종류 7")).toBeNull();
    press("2종류 더 보기");
    expect(within(taste).queryByRole("link", { name: /모두 보기/ })).toBeNull();
    expect(within(unfold("종류 8", taste)).queryByRole("link", { name: /모두 보기/ })).toBeNull();
  });

  it("맛마다 점수 차이를 부호와 함께 적고, 누르면 적어 둔 말을 보인다", async () => {
    tell({
      words: [
        { word: "베리", count: 7, gap: "1.3", picks: [pick("w1", { reason: "산딸기 잼" })] },
        { word: "쓴맛", count: 6, gap: "-0.8", picks: [pick("w2", { reason: "" })] },
      ],
    });
    show();
    const taste = await part("내 취향");
    expect(within(taste).getByText("+1.3점")).toBeInTheDocument();
    expect(within(taste).getByText("−0.8점")).toBeInTheDocument();
    unfold("베리", taste);
    const berries = within(taste).getByRole("list", { name: "적은 맛이 베리인 술" });
    expect(within(berries).getByText("산딸기 잼").tagName).toBe("Q");
    unfold("쓴맛", taste);
    const bitter = within(taste).getByRole("list", { name: "적은 맛이 쓴맛인 술" });
    expect(bitter.querySelector("q")).toBeNull();
  });

  it("맛 막대는 0점을 사이에 두고 차이만큼 양쪽으로 뻗는다", async () => {
    const word = (name: string, gap: string) => ({
      word: name,
      count: 5,
      gap,
      picks: [pick(name)],
    });
    tell({ words: [word("꿀", "3.0"), word("알코올 느낌", "-1.0")] });
    show();
    const taste = await part("내 취향");
    const bar = (name: string) => {
      const [zero, gap] =
        within(taste)
          .getByText(name)
          .closest("summary")
          ?.querySelectorAll<HTMLElement>("[aria-hidden] > span") ?? [];
      return [zero?.style.left, gap?.style.left, gap?.style.width];
    };
    expect(bar("꿀")).toEqual(["25%", "25%", "75%"]);
    expect(bar("알코올 느낌")).toEqual(["25%", "0%", "25%"]);
  });

  it("값의 구간마다 평균 점수와 술의 수를 표로 보인다", async () => {
    tell({
      prices: [
        {
          name: "위스키",
          path: ["양주", "위스키"],
          category_id: "c1",
          verdict: "rises",
          sentence: "위스키에서는 비쌀수록 점수가 높았습니다.",
          steps: [
            { low: null, high: "10000", count: 7, mean: "5.0" },
            { low: "10000", high: "30000", count: 8, mean: "6.5" },
            { low: "30000", high: null, count: 9, mean: "8.0" },
          ],
        },
      ],
    });
    show();
    const table = await screen.findByRole("table", {
      name: "위스키에서는 비쌀수록 점수가 높았습니다.",
    });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((row) => row.textContent)).toEqual([
      "10,000원까지5점7종",
      "30,000원까지6.5점8종",
      "30,000원 넘게8점9종",
    ]);
  });
});

describe("돈값을 한 술과 다음에 살 술", () => {
  it("고른 까닭을 붙여 넷까지 보이고 나머지는 눌러서 편다", async () => {
    tell({
      compared_count: 40,
      worth: picks(30, 35),
      unworth: picks(1, 1, 41),
      rebuy: picks(2, 2, 51),
      same_money: ["한 병 3만~6만 원이면 가 와인 평균이 7점으로 높았습니다."],
    });
    show();
    const worth = await part("돈값을 한 술");
    expect(worth).toHaveTextContent("견줄 수 있었던 40종 가운데 35종");
    const list = within(worth).getByRole("list", { name: "돈값을 한 술" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(4);
    expect(within(list).getByText("p1의 까닭")).toBeInTheDocument();
    press("26종 더 보기");
    expect(within(list).getAllByRole("listitem")).toHaveLength(30);
    expect(worth).toHaveTextContent("모두 35종이며 앞의 30종을 보여 줍니다.");

    expect(within(worth).queryByText("표본 p41")).toBeNull();
    unfold("값에 못 미친 술 1종", worth);
    expect(within(worth).getByText("표본 p41")).toBeInTheDocument();

    const next = await part("다음에 살 술");
    expect(within(next).getByText("표본 p52")).toBeInTheDocument();
    expect(next).toHaveTextContent("한 병 3만~6만 원이면 가 와인 평균이 7점으로 높았습니다.");
  });

  it("견줄 술은 있는데 높은 술이 없으면 기록이 모자라다고 하지 않는다", async () => {
    tell({ compared_count: 9 });
    show();
    expect(await part("돈값을 한 술")).toHaveTextContent(
      "값이 비슷한 술보다 점수가 뚜렷하게 높은 술은 아직 없습니다.",
    );
  });
});

describe("지금 마시면 좋은 술", () => {
  it("까닭마다 묶어 셋까지 보이고 그 자리에서 그 병을 기록한다", async () => {
    tell({
      now: [
        {
          key: "open",
          title: "열어 둔 좋아하는 술",
          note: null,
          picks: {
            total: 4,
            items: [
              pick("a", { bottle_id: "b1" }),
              pick("b", { bottle_id: "b2", drink: drink("b", null) }),
              pick("c"),
              pick("d"),
            ],
          },
        },
        {
          key: "beer",
          title: "많이 남은 맥주",
          note: "안 딴 맥주는 모두 12병입니다.",
          picks: picks(1),
        },
      ],
    });
    const onPour = show();
    const now = await part("지금 마시면 좋은 술");
    expect(now).toHaveTextContent("안 딴 맥주는 모두 12병입니다.");
    const opened = within(now).getByRole("list", { name: "열어 둔 좋아하는 술" });
    expect(within(opened).getAllByRole("listitem")).toHaveLength(3);
    expect(within(opened).getAllByText("9점")).toHaveLength(2);
    // 어느 병인지 모르는 줄에는 기록 단추를 두지 않는다.
    const pours = within(opened).getAllByRole("button", { name: "한 잔" });
    expect(pours).toHaveLength(2);
    fireEvent.click(pours[1] as HTMLElement);
    expect(onPour).toHaveBeenCalledWith("b2", { productId: "b" });
  });
});

describe("쓴 돈과 남은 술", () => {
  it("주종마다 쓴 돈과 남은 몫을 적고, 묶은 기타에는 바로 가기를 두지 않는다", async () => {
    const row = { path: ["맥주"], category_id: "c9", paid: "1000000" };
    tell({
      spending: [
        { ...row, name: "맥주", left: "250000", left_share: "0.25" },
        { ...row, name: "와인", path: ["와인"], left: "1000000", left_share: "1" },
        { name: "기타", path: [], category_id: null, paid: "5000", left: "0", left_share: "0" },
      ],
      spending_note: "값을 적은 술만 셉니다.",
    });
    show();
    const spending = await part("쓴 돈과 남은 술");
    expect(spending).toHaveTextContent("값을 적은 술만 셉니다.");
    expect(spending).toHaveTextContent("1,000,000원 가운데 250,000원 남음 (25%)");
    expect(within(spending).getByRole("link", { name: "맥주" })).toHaveAttribute(
      "href",
      "/cellar?category_id=c9&in_stock=true",
    );
    expect(within(spending).getByText("기타").closest("a")).toBeNull();
    // 막대의 길이는 쓴 돈, 그 안의 칠은 남은 몫이다.
    const bars = within(spending)
      .getAllByRole("listitem")
      .map((item) => item.querySelector<HTMLElement>("[aria-hidden]"));
    expect(bars.map((bar) => bar?.style.width)).toEqual(["100%", "100%", "0.5%"]);
    expect(
      bars.map((bar) =>
        [...(bar?.children ?? [])].map((part) => (part as HTMLElement).style.flexGrow),
      ),
    ).toEqual([["0.25", "0.75"], ["1"], ["1"]]);
  });

  it("이름이 기타인 주종과 묶은 기타를 다른 줄로 보인다", async () => {
    const complain = vi.spyOn(console, "error").mockImplementation(() => {});
    const row = { name: "기타", paid: "9000", left: "0", left_share: "0" };
    tell({
      spending: [
        { ...row, path: ["기타"], category_id: "c7" },
        { ...row, path: [], category_id: null },
      ],
    });
    show();
    const spending = await part("쓴 돈과 남은 술");
    expect(within(spending).getAllByRole("listitem")).toHaveLength(2);
    expect(complain).not.toHaveBeenCalled();
  });
});

describe("기록이 적을 때", () => {
  it("아무 기록이 없으면 빈 단락을 늘어놓지 않고 시작할 곳을 알린다", async () => {
    show();
    expect(await screen.findByText("아직 들려줄 이야기가 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "내 셀러로 가기" })).toHaveAttribute("href", "/cellar");
    expect(screen.queryByRole("region", { name: "돈값을 한 술" })).toBeNull();
    const period = await part("기간별 기록");
    await waitFor(() => expect(period).toHaveTextContent("산 날이나 마신 날을 적으면"));
    // 산 적이 없는 것과 0원은 다르다.
    expect(within(period).queryByText("0원")).toBeNull();
    expect(screen.queryByText(/산 날을 적지 않은 구매/)).toBeNull();
    unfold("순위");
    expect(await screen.findByText(/순위를 보여 줍니다/)).toBeInTheDocument();
  });

  it("근거가 모자란 단락은 무엇을 남기면 채워지는지 적는다", async () => {
    tell({ rated_count: 2, liked_count: 1, mean: "7.0" });
    show();
    for (const [name, hint] of [
      ["내 취향", "같은 종류의 술 다섯 가지에 점수를 남기면"],
      ["돈값을 한 술", "산 값을 적은 술에 점수를 남기면"],
      ["다음에 살 술", "8점 이상을 주고 다 마신 술이 생기면"],
      ["지금 마시면 좋은 술", "지금 권할 병이 없습니다"],
      ["쓴 돈과 남은 술", "산 값을 적으면"],
    ] as const)
      expect(await part(name)).toHaveTextContent(hint);
  });

  it("이미 남긴 점수를 또 남기라고 하지 않고, 견줄 종류가 없다고 적는다", async () => {
    tell({ rated_count: 5, types: [type("사케")] });
    show();
    const taste = await part("내 취향");
    expect(taste).toHaveTextContent("아직 견줄 다른 종류가 없습니다.");
    expect(taste).not.toHaveTextContent("같은 종류의 술 다섯 가지에 점수를 남기면");
  });

  it("새로 읽지 못하면 앞서 본 내용을 남기고 옛 내용임을 알린다", async () => {
    tell({ taste: ["사케에 점수를 후하게 줬습니다."] });
    show();
    await screen.findByText("사케에 점수를 후하게 줬습니다.");
    vi.mocked(api.statsStory).mockRejectedValueOnce(new Error("서버가 응답하지 않습니다"));
    await act(() => qc.invalidateQueries({ queryKey: ["stats", "story"] }));
    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent(
      "취향과 술 이야기를 새로 불러오지 못해 앞서 본 내용을 보여 줍니다",
    );
    expect(notice).toHaveTextContent("서버가 응답하지 않습니다");
    expect(screen.getByText("사케에 점수를 후하게 줬습니다.")).toBeInTheDocument();
    tell({ taste: ["맥주에는 점수를 박하게 줬습니다."] });
    press("다시 시도");
    expect(await screen.findByText("맥주에는 점수를 박하게 줬습니다.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("불러오지 못한 단락만 까닭을 밝히고 다시 불러온다", async () => {
    vi.mocked(api.statsStory).mockRejectedValueOnce(new Error("story"));
    vi.mocked(api.statsInsights).mockRejectedValueOnce(new Error("insights"));
    vi.mocked(api.statsPivot).mockRejectedValueOnce(new Error("pivot"));
    vi.mocked(api.statsRankings).mockRejectedValueOnce(new Error("rankings"));
    show();
    await screen.findByText("취향과 술 이야기를 불러오지 못했습니다");
    await screen.findByText("기간별 기록을 불러오지 못했습니다");
    unfold("직접 나눠 보기");
    unfold("순위");
    await screen.findByText("나눠 본 결과를 불러오지 못했습니다");
    await screen.findByText("순위를 불러오지 못했습니다");
    for (const retry of screen.getAllByRole("button", { name: "다시 시도" }))
      fireEvent.click(retry);
    expect(await screen.findByText("아직 들려줄 이야기가 없습니다")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/불러오지 못했습니다/)).toBeNull());
    expect(api.statsPivot).toHaveBeenCalledTimes(2);
  });
});

describe("기간별 기록", () => {
  it("연말을 넘는 6개월과 올해를 기간별 기록과 나눠 보기에 함께 적용한다", async () => {
    vi.setSystemTime(new Date(2026, 0, 31, 14, 0, 0));
    show();
    const period = await part("기간별 기록");
    expect(api.statsInsights).toHaveBeenCalledWith(undefined);
    // 펼치기 전에는 나눠 보기도 순위도 부르지 않는다.
    expect(api.statsPivot).not.toHaveBeenCalled();
    expect(api.statsRankings).not.toHaveBeenCalled();
    unfold("직접 나눠 보기");
    await waitFor(() =>
      expect(api.statsPivot).toHaveBeenCalledWith(
        expect.objectContaining({ purchased_on_min: null, purchased_on_max: null }),
      ),
    );
    for (const [label, from, spoken] of [
      ["최근 6개월", "2025-08-01", "2025년 8월 1일"],
      ["올해", "2026-01-01", "1월 1일"],
    ] as const) {
      press(label);
      await waitFor(() =>
        expect(api.statsInsights).toHaveBeenLastCalledWith({
          date_from: from,
          date_to: "2026-01-31",
        }),
      );
      expect(api.statsPivot).toHaveBeenLastCalledWith(
        expect.objectContaining({ purchased_on_min: from, purchased_on_max: "2026-01-31" }),
      );
      expect(period).toHaveTextContent(`${spoken}부터 산 날과 마신 날 기준`);
    }
    press("전체 기간");
    expect(screen.getByRole("button", { name: "전체 기간" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    // 기간은 이 단락에만 걸린다.
    expect(api.statsStory).toHaveBeenCalledTimes(1);
  });

  it("올해의 첫날에도 시작한 날을 날짜로 적는다", async () => {
    vi.setSystemTime(new Date(2027, 0, 1, 9, 0, 0));
    show();
    const period = await part("기간별 기록");
    press("올해");
    expect(period).toHaveTextContent("1월 1일부터 산 날과 마신 날 기준");
    expect(period).not.toHaveTextContent("오늘부터");
  });

  it("평균과 그래프가 몇 건을 근거로 했고 무엇을 뺐는지 적는다", async () => {
    vi.mocked(api.statsInsights).mockResolvedValue({
      ...QUIET,
      purchases_count: 5,
      bottles_bought: 7,
      spend_total: "240000",
      tastings_count: 4,
      poured_ml_total: 120,
      avg_tasting_rating: "7.5",
      rated_tastings_count: 2,
      undated_purchases_count: 3,
      missing_price_purchases_count: 9,
      unpriced_purchases_count: 1,
      monthly_series: [
        month("2025-12", { bottle_count: 2, paid_total: "240000" }),
        month("2026-01"),
        month("2026-02", { bottle_count: 1, tasting_count: 4, poured_ml: 120 }),
        month("2026-03", { bottle_count: 1, paid_total: "0" }),
      ],
    });
    show();
    const period = await part("기간별 기록");
    await within(period).findByText("7.5점");
    expect(period).toHaveTextContent("점수를 적은 시음 2회");
    expect(period).toHaveTextContent("가장 많은 때는 2025년 12월, 240,000원입니다.");
    expect(period).toHaveTextContent("가장 많은 때는 2026년 2월, 4회입니다.");
    expect(period).toHaveTextContent("산 날을 적지 않은 구매 3건은 그래프에 없습니다.");
    expect(period).toHaveTextContent("값을 적지 않은 구매 1건은 쓴 돈에 없습니다.");
    expect(within(period).getByRole("link", { name: "어느 구매인지 보기" })).toHaveAttribute(
      "href",
      "/settings?tab=maintenance",
    );
    // 표에서도 값을 안 적은 구매와 0원을 가르고, 기록이 없는 달은 뺀다.
    const table = within(unfold("그래프의 숫자 보기", period)).getByRole("table");
    expect(
      within(table)
        .getAllByRole("row")
        .slice(1)
        .map((row) => row.textContent),
    ).toEqual([
      "2025년 12월240,000원2병0회0ml",
      "2026년 2월가격 미기록1병4회120ml",
      "2026년 3월0원1병0회0ml",
    ]);
  });

  it("한쪽 기록만 있으면 다른 그래프는 빈 축 대신 기록이 없다고 적는다", async () => {
    vi.mocked(api.statsInsights).mockResolvedValue({
      ...QUIET,
      tastings_count: 1,
      monthly_series: [month("2026-02", { tasting_count: 1 })],
    });
    show();
    const period = await part("기간별 기록");
    expect(await within(period).findByText("산 날을 적은 구매가 없습니다.")).toBeInTheDocument();
    expect(period).toHaveTextContent("가장 많은 때는 2026년 2월, 1회입니다.");
  });

  it("두 해가 넘는 기록은 달 대신 해로 묶는다", async () => {
    const months = Array.from({ length: 25 }, (_, i) =>
      month(`${2024 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`, {
        bottle_count: 1,
        paid_total: i === 24 ? null : "1000",
      }),
    );
    vi.mocked(api.statsInsights).mockResolvedValue({
      ...QUIET,
      purchases_count: 25,
      monthly_series: months,
    });
    show();
    const period = await part("기간별 기록");
    expect(
      await within(period).findByText("가장 많은 때는 2024년, 12,000원입니다."),
    ).toBeInTheDocument();
    const table = within(unfold("그래프의 숫자 보기", period)).getByRole("table");
    expect(within(table).getByRole("row", { name: /^2026년 가격 미기록/ })).toBeInTheDocument();
  });

  it("나눠 보기는 마지막 줄까지 보이고 고른 셈에 맞는 단위를 쓴다", async () => {
    vi.mocked(api.statsPivot).mockResolvedValue([
      ...Array.from({ length: 11 }, (_, i) => cell(`매장 ${i + 1}`, "8")),
      cell("값 없는 매장", null),
    ]);
    show();
    await part("기간별 기록");
    unfold("직접 나눠 보기");
    const table = await screen.findByRole("table");
    expect(within(table).getByText("매장 11")).toBeInTheDocument();
    const metric = screen.getByLabelText("피벗 지표");
    fireEvent.change(metric, { target: { value: "avg_rating" } });
    await waitFor(() =>
      expect(within(screen.getByRole("table")).getAllByText("8 / 10")).toHaveLength(11),
    );
    expect(within(screen.getByRole("table")).getByText("—")).toBeInTheDocument();
    fireEvent.change(metric, { target: { value: "bottle_count" } });
    await waitFor(() =>
      expect(within(screen.getByRole("table")).getAllByText("8병")).toHaveLength(11),
    );
    fireEvent.change(screen.getByLabelText("피벗 분류 기준"), { target: { value: "vendor" } });
    await waitFor(() =>
      expect(api.statsPivot).toHaveBeenLastCalledWith(
        expect.objectContaining({ row_dimension: "vendor", metric: "bottle_count" }),
      ),
    );
  });

  it("나눠 본 결과는 큰 것부터, 빈티지 연대는 차례대로 늘어놓는다", async () => {
    vi.mocked(api.statsPivot).mockResolvedValue([
      cell("가", "900"),
      cell("나", null),
      cell("다", "0"),
      cell("라", "1200"),
    ]);
    show();
    await part("기간별 기록");
    unfold("직접 나눠 보기");
    const names = async () => {
      const rows = within(await screen.findByRole("table")).getAllByRole("rowheader");
      return rows.map((row) => row.textContent);
    };
    expect(await names()).toEqual(["라", "가", "다", "나"]);
    fireEvent.change(screen.getByLabelText("피벗 분류 기준"), {
      target: { value: "vintage_decade" },
    });
    await waitFor(async () => expect(await names()).toEqual(["가", "나", "다", "라"]));
  });

  it("고른 기간에 기록이 없으면 날짜를 적으라는 대신 이 기간에 없다고 알린다", async () => {
    vi.mocked(api.statsInsights).mockResolvedValue({ ...QUIET, undated_purchases_count: 3 });
    show();
    const period = await part("기간별 기록");
    unfold("직접 나눠 보기");
    expect(await screen.findByText("구매 기록이 없습니다.")).toBeInTheDocument();
    expect(period).toHaveTextContent("산 날을 적지 않은 구매 3건은 그래프에 없습니다.");
    press("올해");
    expect(await screen.findByText("이 기간에 산 날을 적은 구매가 없습니다.")).toBeInTheDocument();
    expect(period).toHaveTextContent("이 기간에 산 날이나 마신 날을 적은 기록이 없습니다.");
    expect(period).toHaveTextContent("산 날을 적지 않은 구매 3건은 어느 기간에도 넣지 않았습니다.");
  });

  it.each([
    [{ paid_total: null }, "산 날과 값을 함께 적은 구매가 없습니다."],
    [{ paid_total: "0" }, "산 날을 적은 구매는 모두 0원입니다."],
  ])("산 날은 적었는데 그릴 값이 없으면 그 까닭을 적는다 (%o)", async (paid, reason) => {
    vi.mocked(api.statsInsights).mockResolvedValue({
      ...QUIET,
      purchases_count: 1,
      monthly_series: [month("2026-01", { bottle_count: 1, ...paid }), month("2026-02")],
    });
    show();
    const period = await part("기간별 기록");
    expect(await within(period).findByText(reason)).toBeInTheDocument();
    expect(within(period).getByText("시음 기록이 없습니다.")).toBeInTheDocument();
  });

  it("위시리스트를 보고 와도 고른 기간을 그대로 둔다", async () => {
    vi.spyOn(api, "listWishlist").mockResolvedValue([]);
    show();
    await part("기간별 기록");
    press("올해");
    const tab = (name: string) => fireEvent.mouseDown(screen.getByRole("tab", { name }));
    tab("위시리스트");
    await waitFor(() => expect(screen.queryByRole("region", { name: "기간별 기록" })).toBeNull());
    tab("인사이트 · 취향");
    await part("기간별 기록");
    expect(screen.getByRole("button", { name: "올해" })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("순위", () => {
  const entry = (id: string, value: string) => ({
    product_id: id,
    product_name: `표본 ${id}`,
    value,
    category_path: [],
  });

  it("점수가 같은 술은 함께 묶고 이름은 열두 개까지만 늘어놓는다", async () => {
    vi.mocked(api.statsRankings).mockResolvedValue({
      by_personal_rating: [
        entry("x1", "10.0"),
        entry("x2", "10.0"),
        ...Array.from({ length: 14 }, (_, i) => entry(`y${i + 1}`, "9.0")),
      ],
      by_bottle_price: Array.from({ length: 7 }, (_, i) => entry(`z${i + 1}`, "50000")),
      by_price_per_100ml: [entry("z1", "7142.9")],
      by_total_spend: [],
    } as never);
    show();
    await part("기간별 기록");
    unfold("순위");
    const card = (await screen.findByText("점수가 가장 높은 술")).parentElement as HTMLElement;
    const [tens, nines] = within(card).getAllByRole("list");
    expect(card).toHaveTextContent("10점 2종");
    expect(card).toHaveTextContent("9점 14종");
    expect(within(tens as HTMLElement).getAllByRole("listitem")).toHaveLength(2);
    expect(within(nines as HTMLElement).queryByText("표본 y13")).toBeNull();
    expect(within(nines as HTMLElement).getByRole("link", { name: "외 2종" })).toHaveAttribute(
      "href",
      "/cellar?sort=personal_rating&order=desc",
    );
    const prices = screen.getByText("한 병 실구매가").parentElement as HTMLElement;
    expect(within(prices).getAllByRole("listitem")).toHaveLength(5);
    expect(screen.getByText("7,143원")).toBeInTheDocument();
  });

  it("점수만 있거나 값만 있으면 없는 순위는 빈 채로 두지 않는다", async () => {
    vi.mocked(api.statsRankings).mockResolvedValue({
      by_personal_rating: [],
      by_bottle_price: [entry("z1", "50000")],
      by_price_per_100ml: [],
      by_total_spend: [],
    } as never);
    show();
    await part("기간별 기록");
    unfold("순위");
    expect(await screen.findByText("한 병 실구매가")).toBeInTheDocument();
    expect(screen.queryByText("점수가 가장 높은 술")).toBeNull();
    expect(screen.queryByText("100ml당 실구매가")).toBeNull();
  });
});
