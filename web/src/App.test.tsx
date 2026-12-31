import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import {
  ApiError,
  api,
  type DrinkableBottleItem,
  type ProductPage,
  type Story,
} from "@/api/client";
import { AppShell } from "@/components/AppShell";
import { AuthGate } from "@/components/AuthGate";
import { CommandPalette } from "@/components/CommandPalette";
import { ToastProvider } from "@/components/ui/Toast";
import { setPendingUpdate } from "@/lib/swUpdate";
import { ThemeProvider } from "@/lib/theme";

vi.mock("@/api/client", async (orig) => {
  const actual = await orig<typeof import("@/api/client")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      setupStatus: vi.fn(),
      me: vi.fn(),
      setup: vi.fn(),
      login: vi.fn(),
      logout: vi.fn(),
      listProducts: vi.fn(),
      listCategories: vi.fn(),
      listVendors: vi.fn(),
      tastingTaxonomy: vi.fn(),
      statsSummary: vi.fn(),
      listDrinkableBottles: vi.fn(),
      listTastings: vi.fn(),
    },
  };
});

const USER = {
  id: "u1",
  email: "owner@test.com",
  display_name: "술장주인",
  role: "owner" as const,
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

describe("AuthGate, AppShell, CommandPalette & App", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    act(() => setPendingUpdate(null));
  });

  it("keeps a service worker update received before authentication until the user accepts", async () => {
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: false });
    vi.mocked(api.me).mockResolvedValueOnce(USER);
    const update = vi.fn().mockResolvedValue(undefined);
    setPendingUpdate(update);
    wrap(
      <AuthGate>
        <AppShell
          quickActions={{
            openQuickPour: vi.fn(),
            openQuickIntake: vi.fn(),
            openSommelier: vi.fn(),
            openBarcodeScan: vi.fn(),
          }}
        />
      </AuthGate>,
    );
    const button = await screen.findByRole("button", { name: "지금 새로고침" });
    expect(update).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(update).toHaveBeenCalledExactlyOnceWith(true);
  });

  it("completes initial setup flow when needs_setup is true", async () => {
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: true });
    vi.mocked(api.me).mockRejectedValue(new ApiError({ status: 401 }));
    vi.mocked(api.setup).mockResolvedValue({
      user: USER,
      csrf_token: "tok",
      expires_at: "2026-12-31T00:00:00Z",
    });

    wrap(
      <AuthGate>
        <div>앱 내부 화면</div>
      </AuthGate>,
    );

    expect(await screen.findByText("최초 관리자 계정을 설정합니다")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("표시 이름"), { target: { value: "술장주인" } });
    fireEvent.change(screen.getByLabelText("이메일"), { target: { value: "owner@test.com" } });
    fireEvent.change(screen.getByLabelText("비밀번호"), { target: { value: "securepass123" } });
    fireEvent.click(screen.getByRole("button", { name: "술장 시작하기" }));

    expect(await screen.findByText("앱 내부 화면")).toBeInTheDocument();
  });

  it("completes login flow and renders AppShell + Quick-Log Hub + offline banner", async () => {
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: false });
    vi.mocked(api.me).mockRejectedValueOnce(new ApiError({ status: 401 }));
    vi.mocked(api.login).mockResolvedValue({
      user: USER,
      csrf_token: "tok",
      expires_at: "2026-12-31T00:00:00Z",
    });

    const quick = {
      openQuickPour: vi.fn(),
      openQuickIntake: vi.fn(),
      openSommelier: vi.fn(),
      openBarcodeScan: vi.fn(),
    };

    wrap(
      <AuthGate>
        <AppShell quickActions={quick}>
          <div>홈 본문</div>
        </AppShell>
      </AuthGate>,
    );

    expect(await screen.findByText("내 주류 컬렉션에 로그인하세요")).toBeInTheDocument();
    vi.mocked(api.login).mockRejectedValueOnce(
      new ApiError({ status: 401, detail: "비밀번호 불일치" }),
    );
    fireEvent.change(screen.getByLabelText("이메일"), { target: { value: "owner@test.com" } });
    fireEvent.change(screen.getByLabelText("비밀번호"), { target: { value: "wrongpass123" } });
    fireEvent.click(screen.getByRole("button", { name: "로그인" }));
    expect(await screen.findByText("비밀번호 불일치")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("비밀번호"), { target: { value: "securepass123" } });
    fireEvent.click(screen.getByRole("button", { name: "로그인" }));

    expect(await screen.findByText("홈 본문")).toBeInTheDocument();

    const hubBtns = screen.getAllByRole("button", { name: /빠른 기록/ });
    if (hubBtns[0]) fireEvent.click(hubBtns[0]);
    expect(await screen.findByText("무엇을 기록할까요?")).toBeInTheDocument();
    fireEvent.click(screen.getByText("한 잔 기록"));
    expect(quick.openQuickPour).toHaveBeenCalledTimes(1);

    // Exercise remaining 3 Quick-Log Hub branches
    if (hubBtns[0]) fireEvent.click(hubBtns[0]);
    fireEvent.click(await screen.findByText("산 술 등록"));
    expect(quick.openQuickIntake).toHaveBeenCalledTimes(1);

    if (hubBtns[0]) fireEvent.click(hubBtns[0]);
    fireEvent.click(await screen.findByText("매장 바코드 스캔"));
    expect(quick.openBarcodeScan).toHaveBeenCalledTimes(1);

    if (hubBtns[0]) fireEvent.click(hubBtns[0]);
    fireEvent.click(await screen.findByText("AI 소믈리에"));
    expect(quick.openSommelier).toHaveBeenCalledTimes(1);

    fireEvent(window, new Event("offline"));
    expect(await screen.findByText(/오프라인 읽기 모드입니다/)).toBeInTheDocument();
    fireEvent(window, new Event("online"));
    await waitFor(() => expect(screen.queryByText(/오프라인 읽기 모드입니다/)).toBeNull());

    // PWA update available banner
    const applyUpdate = vi.fn().mockResolvedValue(undefined);
    act(() => setPendingUpdate(applyUpdate));
    expect(await screen.findByText(/새 버전이 준비되었습니다/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "지금 새로고침" }));
    expect(applyUpdate).toHaveBeenCalledWith(true);

    // Keyboard shortcut Cmd+K + theme cycle + logout
    vi.mocked(api.listProducts).mockResolvedValue({ items: [], next_cursor: null });
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    expect(await screen.findByPlaceholderText(/초성/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("닫기"));
    fireEvent.click(screen.getByLabelText("라이트 테마로 전환"));
    vi.mocked(api.logout).mockResolvedValue(undefined);
    fireEvent.click(screen.getByRole("button", { name: /로그아웃/ }));
    await waitFor(() => expect(api.logout).toHaveBeenCalledTimes(1));
  });

  it("opens CommandPalette and searches products", async () => {
    vi.mocked(api.listProducts).mockResolvedValue({
      items: [
        {
          id: "p1",
          name: "글렌알라키 15년",
          name_en: "GlenAllachie 15",
          category_path: ["위스키", "싱글몰트"],
          effective_rating: "9",
          metrics: { in_stock_count: 1 },
        },
      ],
      total: 1,
      next_cursor: null,
    } as unknown as ProductPage);

    const onOpenChange = vi.fn();
    const onQuickAction = vi.fn();
    wrap(<CommandPalette open onOpenChange={onOpenChange} onQuickAction={onQuickAction} />);

    // 단축키로 연 뒤 바로 적을 수 있어야 한다.
    expect(screen.getByPlaceholderText(/초성/)).toHaveFocus();
    expect(await screen.findByText("글렌알라키 15년")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText(/초성/), { target: { value: "글렌" } });
    fireEvent.keyDown(screen.getByPlaceholderText(/초성/), { key: "Enter" });
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(await screen.findByText("글렌알라키 15년")).toBeInTheDocument();
    fireEvent.keyDown(screen.getByPlaceholderText(/초성/), { key: "Enter", isComposing: true });
    expect(onOpenChange).not.toHaveBeenCalled();

    fireEvent.keyDown(screen.getByPlaceholderText(/초성/), { key: "ArrowDown" });
    fireEvent.keyDown(screen.getByPlaceholderText(/초성/), { key: "ArrowUp" });
    fireEvent.keyDown(screen.getByPlaceholderText(/초성/), { key: "Enter" });
    expect(onOpenChange).toHaveBeenCalledWith(false);
    fireEvent.click(screen.getByText("한 잔 기록"));
    expect(onQuickAction).toHaveBeenCalledWith("pour");
    fireEvent.click(screen.getByText("산 술 등록 / AI OCR"));
    expect(onQuickAction).toHaveBeenCalledWith("intake");
    fireEvent.click(screen.getByText("오늘 뭐 마실까? (AI)"));
    expect(onQuickAction).toHaveBeenCalledWith("sommelier");
    fireEvent.click(screen.getByText("매장 바코드 스캔"));
    expect(onQuickAction).toHaveBeenCalledWith("scan");
    fireEvent.click(screen.getByText("글렌알라키 15년"));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("빠른 검색은 적기 시작하면 결과만 남겨 휴대폰 자판에 가리지 않게 한다", async () => {
    vi.mocked(api.listProducts).mockResolvedValue({
      items: ["2019", "2021"].map((vintage) => ({
        id: vintage,
        name: "같은 이름",
        vintage: Number(vintage),
        category_path: ["와인", "레드와인"],
        metrics: { in_stock_count: 1 },
      })),
      next_cursor: null,
    } as unknown as ProductPage);
    wrap(<CommandPalette open onOpenChange={vi.fn()} onQuickAction={vi.fn()} />);
    const input = screen.getByPlaceholderText(/초성/);
    expect(screen.getByText("빠른 실행")).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "같은" } });
    expect(screen.queryByText("빠른 실행")).toBeNull();
    expect(screen.queryByRole("button", { name: "설정" })).toBeNull();
    // 이름이 같은 술은 빈티지로 가린다.
    expect(await screen.findByText("레드와인 · 2019 · 보유 1병")).toBeInTheDocument();
    expect(screen.getByText("레드와인 · 2021 · 보유 1병")).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "" } });
    expect(screen.getByText("빠른 실행")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "설정" })).toBeInTheDocument();
  });

  it("mounts root App routes and opens drawers via Quick-Log Hub", async () => {
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: false });
    vi.mocked(api.me).mockResolvedValue(USER);
    vi.mocked(api.statsSummary).mockResolvedValue({
      total_products: 0,
      purchased_bottles: 0,
      in_stock_bottles: 0,
      opened_bottles: 0,
      consumed_bottles: 0,
      total_paid_amount: "0",
      total_list_amount: "0",
      inventory_value_paid: "0",
      tasting_sessions: 0,
    } as never);
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([]);
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.listProducts).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.listCategories).mockResolvedValue({ items: [], max_depth: 0, depth_limit: 4 });
    vi.mocked(api.listVendors).mockResolvedValue([]);
    vi.mocked(api.tastingTaxonomy).mockResolvedValue({
      flavors: {},
      tag_patterns: {},
      sensory_axes: [],
    });

    wrap(<App />, ["/"]);
    expect(await screen.findByText("오늘 어떤 한 잔으로 시작할까요?")).toBeInTheDocument();

    // Trigger quick actions from HomePage hero
    fireEvent.click(screen.getByRole("button", { name: /AI 소믈리에/ }));
    expect(await screen.findByText("오늘 뭐 마실까? AI 소믈리에")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("닫기"));

    fireEvent.click(screen.getByRole("button", { name: /산 술 등록/ }));
    expect(await screen.findByText("산 술 등록 · AI 원샷 OCR")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("닫기"));

    fireEvent.click(screen.getByRole("button", { name: /한 잔 기록/ }));
    expect(await screen.findByRole("dialog", { name: "한 잔 기록" })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("닫기"));

    fireEvent.click(screen.getByRole("button", { name: /매장 스캔/ }));
    expect(await screen.findByText("매장 바코드 스캔 · 빠른 비교")).toBeInTheDocument();
  });

  it("records a glass from the insights page and reads the story again", async () => {
    vi.mocked(api.setupStatus).mockResolvedValue({ needs_setup: false });
    vi.mocked(api.me).mockResolvedValue(USER);
    vi.mocked(api.listTastings).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.listProducts).mockResolvedValue({ items: [], next_cursor: null });
    vi.mocked(api.listCategories).mockResolvedValue({ items: [], max_depth: 0, depth_limit: 4 });
    vi.mocked(api.tastingTaxonomy).mockResolvedValue({
      flavors: {},
      tag_patterns: {},
      sensory_axes: [],
    });
    const bottle = {
      id: "b1",
      purchase_id: "pu1",
      label_no: 1,
      product_id: "p1",
      product_name: "표본 위스키",
      category_path: ["위스키"],
      abv: "46.0",
      status: "open",
      volume_ml: 700,
      remaining_ml: 450,
      updated_at: "2026-12-01T00:00:00Z",
    } as DrinkableBottleItem;
    vi.mocked(api.listDrinkableBottles).mockResolvedValue([bottle]);
    const none = { total: 0, items: [] };
    const drink = {
      id: "p1",
      name: "표본 위스키",
      path: ["위스키"],
      cover_id: null,
      rating: "9.0",
    };
    const quiet: Story = {
      rated_count: 1,
      liked_count: 1,
      mean: "9.0",
      taste: [],
      types: [],
      words: [],
      prices: [],
      compared_count: 0,
      worth: none,
      unworth: none,
      rebuy: none,
      same_money: [],
      now: [],
      spending: [],
      spending_note: null,
    };
    const picks = { total: 1, items: [{ drink, reason: "개봉 200일", bottle_id: "b1" }] };
    const read = vi
      .spyOn(api, "statsStory")
      .mockResolvedValueOnce({
        ...quiet,
        now: [{ key: "open", title: "열어 둔", note: null, picks }],
      })
      .mockResolvedValue(quiet);
    vi.spyOn(api, "statsInsights").mockRejectedValue(new Error("이 테스트와 상관없음"));
    const save = vi.spyOn(api, "createTasting").mockResolvedValue({ id: "t1" } as never);

    wrap(<App />, ["/insights"]);
    fireEvent.click(await screen.findByRole("button", { name: "한 잔" }));
    const dialog = await screen.findByRole("dialog", { name: "한 잔 기록" });
    await within(dialog).findByText(/표본 위스키/);
    fireEvent.click(within(dialog).getByRole("button", { name: "기록 저장" }));
    expect(await screen.findByText(/지금 권할 병이 없습니다/)).toBeInTheDocument();
    expect(save.mock.calls[0]?.[0]).toMatchObject({ bottle_id: "b1" });
    expect(read).toHaveBeenCalledTimes(2);
  });
});
