import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type ImportAnalysis, type QualityReport } from "@/api/client";
import { ToastProvider } from "@/components/ui/Toast";
import { SettingsPage } from "./SettingsPage";

const quality: QualityReport = {
  inspected_files: false,
  missing_category: [],
  missing_price: [],
  missing_volume: [],
  missing_vendor: [],
  duplicate_vendors: [],
};

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/settings?tab=maintenance"]}>
        <ToastProvider>
          <SettingsPage />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function preview(digit: string): ImportAnalysis {
  return {
    block: { record_count: 2, excluded_line_count: 1, skipped_blank_lines: [4] },
    totals: {
      products: 1,
      source_rows: 2,
      skus: 1,
      purchases: 1,
      bottles: 2,
      vendors: 1,
      categories: 1,
      varieties: 0,
      list_amount: "0",
      paid_amount: "0",
      volume_ml: 1400,
    },
    review: { merge_group_count: 0, failing_rows: [3], failures: [[3, "용량 확인"]] },
    file_sha256: digit.repeat(64),
  };
}

beforeEach(() => {
  vi.spyOn(api, "qualityReport").mockResolvedValue(quality);
  vi.spyOn(api, "listDeletedTastings").mockResolvedValue([]);
  vi.spyOn(api, "backupStatus").mockResolvedValue({ status: "unknown", report: null });
});
afterEach(() => {
  vi.restoreAllMocks();
});

it("먼저 선택한 동명 파일의 늦은 분석 결과를 무시하고 현재 파일의 부분 실패를 표시한다", async () => {
  const previous = new File(["old"], "import.csv");
  const current = new File(["new"], "import.csv");
  let resolvePrevious!: (data: ImportAnalysis) => void;
  const delayed = new Promise<ImportAnalysis>((resolve) => {
    resolvePrevious = resolve;
  });
  vi.spyOn(api, "analyzeLegacyCsv")
    .mockReturnValueOnce(delayed)
    .mockResolvedValueOnce(preview("b"));
  vi.spyOn(api, "commitLegacyCsv").mockResolvedValue({
    products_created: 1,
    products_reused: 0,
    skus_created: 1,
    purchases_created: 1,
    purchases_skipped: 0,
    bottles_created: 2,
    vendors_created: 1,
    varieties_created: 0,
    categories_created: 1,
    failed_rows: [[3, "용량을 수정하세요"]],
  });
  mount();
  const input = screen.getByLabelText(/CSV 파일 선택/);
  const analyze = screen.getByRole("button", { name: "미리보기 분석" });
  const confirm = screen.getByRole("button", { name: "가져오기 실행" });
  fireEvent.change(input, { target: { files: [previous] } });
  fireEvent.click(analyze);
  await waitFor(() => expect(api.analyzeLegacyCsv).toHaveBeenCalledWith(previous));
  fireEvent.change(input, { target: { files: [current] } });
  expect(confirm).toBeDisabled();
  fireEvent.click(analyze);
  await screen.findByText("3행 · 용량 확인");
  await act(async () => {
    resolvePrevious(preview("a"));
    await delayed;
  });
  fireEvent.click(confirm);
  await screen.findByText("3행 · 용량을 수정하세요");
  expect(api.commitLegacyCsv).toHaveBeenCalledExactlyOnceWith(current, "b".repeat(64));
  expect(confirm).toBeDisabled();
  expect(screen.queryByText("사전 분석 결과")).toBeNull();
});

it("가격 미기록 61건의 세 페이지와 정밀 점검에서 각 원본으로 바로 이동할 수 있다", async () => {
  const rows = Array.from({ length: 61 }, (_, id) => ({
    id: `purchase-${id}`,
    product_id: `product-${id}`,
    purchase_id: `purchase-${id}`,
    reason: "missing_price",
    label: `가격 누락 ${id}`,
  }));
  vi.mocked(api.qualityReport).mockImplementation(async (options) => {
    const offset = Number(options?.offset);
    return {
      ...quality,
      inspected_files: Boolean(options?.deep),
      missing_price: rows.slice(offset, offset + Number(options?.limit)),
      totals: { missing_price: rows.length },
      missing_attachments: [
        {
          id: "a1",
          product_id: "p1",
          purchase_id: "pu1",
          label: "영수증 누락",
          reason: "attachment",
        },
      ],
      invalid_remaining: [{ id: "b1", product_id: "p1", label: "재고 확인", reason: "remaining" }],
    };
  });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: /가격 미기록/ }));
  const links: string[] = [];
  for (const offset of [0, 30, 60]) {
    await screen.findByText(`가격 누락 ${offset}`);
    for (const link of screen.getAllByRole("link", { name: /상세 수정/ })) {
      links.push(link.getAttribute("href") ?? "");
    }
    const next = screen.getByRole("button", { name: "다음" });
    if (offset === 60) expect(next).toBeDisabled();
    else fireEvent.click(next);
  }
  expect(links).toEqual(
    rows.map((r) => `/cellar/${r.product_id}?tab=purchases&purchase_id=${r.id}`),
  );
  fireEvent.click(screen.getByRole("button", { name: "이전" }));
  await screen.findByText("가격 누락 30");
  expect(screen.queryByRole("button", { name: /첨부 파일 이상/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "파일·중복 정밀 점검" }));
  fireEvent.click(await screen.findByRole("button", { name: /첨부 파일 이상/ }));
  expect(api.qualityReport).toHaveBeenLastCalledWith({ offset: 0, limit: 30, deep: true });
  expect(screen.getByRole("link", { name: /상세 수정/ })).toHaveAttribute(
    "href",
    "/cellar/p1?tab=purchases&purchase_id=pu1",
  );
  fireEvent.click(screen.getByRole("button", { name: /잔량 모순/ }));
  expect(screen.getByRole("link", { name: /상세 수정/ })).toHaveAttribute(
    "href",
    "/cellar/p1?tab=bottles&bottle_id=b1",
  );
});

it("백업이 늦거나 복원 시험에 실패한 뒤 상태 조회까지 끊기면 정상으로 표시하지 않는다", async () => {
  const at = "2026-12-01T03:00:00Z";
  const report = { attempted_at: at, completed_at: at, verified_at: at, restored_at: at };
  vi.mocked(api.backupStatus)
    .mockResolvedValueOnce({ status: "stale", report: { ...report, result: "success" } })
    .mockResolvedValueOnce({ status: "failed", report: { ...report, result: "verification" } })
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ status: "ok", report: { ...report, result: "success" } });
  mount();
  await screen.findByText("25시간 이상 지연");
  const refresh = screen.getByRole("button", { name: "상태 새로고침" });
  fireEvent.click(refresh);
  await screen.findByText("최근 실행 실패");
  expect(screen.getByText(/복원 검증에 실패했습니다/)).toBeInTheDocument();
  fireEvent.click(refresh);
  await screen.findByText(/서버의 백업 상태를 확인할 수 없습니다/);
  expect(screen.queryByText("복원 검증 완료")).toBeNull();
  fireEvent.click(refresh);
  await screen.findByText("복원 검증 완료");
  expect(document.querySelectorAll("time")).toHaveLength(4);
});

it("대표 이미지가 없는 술을 모아 보이고 그 술로 바로 간다", async () => {
  vi.mocked(api.qualityReport).mockResolvedValue({
    ...quality,
    missing_cover: [{ id: "p7", product_id: "p7", reason: "cover", label: "그림뿐인 술" }],
    totals: { missing_cover: 1 },
  });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: /대표 이미지 없음\s*1건/ }));
  expect(screen.getByText("그림뿐인 술")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /정리|열기|수정|보기/ })).toHaveAttribute(
    "href",
    "/cellar/p7",
  );
});
