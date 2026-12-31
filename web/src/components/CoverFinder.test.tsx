import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  api,
  type CoverCandidate,
  type CoverSearch,
  type ProductGalleryData,
  type ProductItem,
} from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { ProductGallery } from "./ProductGallery";

const COVER = {
  id: "cover",
  kind: "cover",
  caption: null,
  created_at: "2026-12-31T00:00:00Z",
  source: {
    image_url: "https://img.example.org/bottle.png",
    page_url: "https://shop.example.org/item/1",
    match: "exact",
    fetched_at: "2026-12-31T00:00:00Z",
  },
};

function candidate(name: string, extra: Partial<CoverCandidate> = {}): CoverCandidate {
  return {
    image_url: `https://img.example.org/${name}.png`,
    page_url: `https://www.${name}.example.org/item`,
    title: `${name} 700ml`,
    original_sha256: name.repeat(64).slice(0, 64),
    width: 600,
    height: 1200,
    hint: "same",
    label_year: null,
    preview: "data:image/webp;base64,AAAA",
    ...extra,
  };
}

function result(extra: Partial<CoverSearch>): CoverSearch {
  return {
    status: "choose",
    cover: null,
    candidates: [],
    judged_by: "합성 AI",
    notice: null,
    ...extra,
  };
}

function pending<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((ok, fail) => {
    resolve = ok;
    reject = fail;
  });
  return { promise, resolve, reject };
}

function hasCover(cover: object | null) {
  vi.mocked(api.productPhotos).mockResolvedValue({
    cover,
    photos: [],
    total: 0,
  } as unknown as ProductGalleryData);
}

function open(qc: QueryClient = createQueryClient(), id = "p1") {
  const product = { id, name: "합성 표본", category_path: ["위스키"] } as ProductItem;
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ToastProvider>
          <ProductGallery product={product} />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const find = async () =>
  fireEvent.click(await screen.findByRole("button", { name: "대표 이미지 찾기" }));

beforeEach(() => {
  vi.spyOn(api, "productPhotos");
  vi.spyOn(api, "findCover");
  vi.spyOn(api, "chooseCover").mockResolvedValue(COVER as never);
  hasCover(null);
});
afterEach(() => vi.restoreAllMocks());

describe("대표 이미지 찾기", () => {
  it("무엇을 보내는지 알리고, 찾는 동안 진행을 보이고, 들어간 이미지를 바로 보여 준다", async () => {
    const answer = pending<CoverSearch>();
    vi.mocked(api.findCover).mockReturnValue(answer.promise);
    open();
    await find();
    expect(await screen.findByText(/비교하고 있습니다/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "대표 이미지 찾기" })).toBeNull();
    hasCover(COVER);
    await act(async () => answer.resolve(result({ status: "applied" })));
    await screen.findByText("대표 이미지를 넣었습니다");
    await screen.findByRole("button", { name: "대표 이미지 크게 보기" });
    expect(screen.queryByRole("dialog")).toBeNull();
    // 대표가 있으면 찾기 단추는 크게 보기 안에만 있다.
    expect(screen.queryByText(/Exa와 설정한 AI로 보내/)).toBeNull();
    expect(api.findCover).toHaveBeenCalledExactlyOnceWith("p1");
  });

  it("확실하지 않으면 근거와 함께 후보를 보이고, 누른 이미지를 대표로 쓴다", async () => {
    vi.mocked(api.findCover).mockResolvedValue(
      result({
        notice: "검색 하나가 응답하지 않아 결과가 적을 수 있습니다.",
        candidates: [
          candidate("a", { label_year: 2015 }),
          candidate("b", { hint: "unsure", page_url: "javascript:alert(1)" }),
          candidate("c", { hint: "other" }),
        ],
      }),
    );
    open();
    expect(await screen.findByText(/이름·주종·빈티지를 Exa와 설정한 AI로 보내/)).toBeVisible();
    await find();
    const picker = within(await screen.findByRole("dialog", { name: "대표 이미지 고르기" }));
    expect(picker.getByText(/검색 하나가 응답하지 않아/)).toBeInTheDocument();
    expect(picker.getByText("라벨 2015년")).toBeInTheDocument();
    expect(picker.getByText("라벨 비교: 합성 AI")).toBeInTheDocument();
    expect(picker.getByText("다른 술로 보이는 이미지 1장")).toBeInTheDocument();
    const links = picker.getAllByRole("link").map((link) => link.getAttribute("href"));
    expect(links).toEqual(["https://www.a.example.org/item", "https://www.c.example.org/item"]);

    hasCover(COVER);
    click(/대표 이미지로 쓰기 · 같은 술로 보임 · a\.example\.org/);
    await screen.findByText("대표 이미지를 넣었습니다");
    expect(api.chooseCover).toHaveBeenCalledExactlyOnceWith("p1", {
      image_url: "https://img.example.org/a.png",
      page_url: "https://www.a.example.org/item",
      title: "a 700ml",
      original_sha256: "a".repeat(64),
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await screen.findByRole("button", { name: "대표 이미지 크게 보기" });
  });

  it("맞는 이미지가 없으면 주소로 넣을 수 있고, 넣지 못하면 이유를 보이고 창을 닫지 않는다", async () => {
    vi.mocked(api.findCover).mockResolvedValue(result({ status: "none", judged_by: null }));
    vi.mocked(api.chooseCover).mockRejectedValueOnce(
      new ApiError({ status: 422, detail: "이미지가 아닌 주소입니다" }),
    );
    open();
    await find();
    await screen.findByRole("dialog", { name: "맞는 이미지를 찾지 못했습니다" });
    const address = screen.getByLabelText("이미지 주소로 넣기");
    fireEvent.change(address, { target: { value: "https://img.example.org/page" } });
    click("넣기");
    expect(await screen.findByRole("alert")).toHaveTextContent("이미지가 아닌 주소입니다");
    fireEvent.change(address, { target: { value: "https://img.example.org/mine.png" } });
    click("넣기");
    await screen.findByText("대표 이미지를 넣었습니다");
    expect(api.chooseCover).toHaveBeenLastCalledWith("p1", {
      image_url: "https://img.example.org/mine.png",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("다른 화면에 다녀와도 진행과 결과가 남고, 닫은 결과는 다시 열리지 않는다", async () => {
    const answer = pending<CoverSearch>();
    vi.mocked(api.findCover).mockReturnValue(answer.promise);
    const qc = createQueryClient();
    const first = open(qc);
    await find();
    await screen.findByText(/비교하고 있습니다/);
    first.unmount();

    // 다른 술의 화면에는 진행도 결과도 보이지 않는다.
    const other = open(qc, "p2");
    await screen.findByRole("button", { name: "대표 이미지 찾기" });
    expect(screen.queryByText(/비교하고 있습니다/)).toBeNull();
    await act(async () => answer.resolve(result({ candidates: [candidate("a")] })));
    expect(screen.queryByRole("dialog")).toBeNull();
    other.unmount();

    const back = open(qc);
    await screen.findByRole("dialog", { name: "대표 이미지 고르기" });
    click("닫기");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    back.unmount();
    open(qc);
    await screen.findByRole("button", { name: "대표 이미지 찾기" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.findCover).toHaveBeenCalledTimes(1);
  });

  it("검색 키가 없으면 설정으로 안내하고, 그래도 주소로 넣을 수 있다", async () => {
    vi.mocked(api.findCover).mockRejectedValue(
      new ApiError({
        status: 409,
        type: "https://sooljang.local/errors/image-search-not-ready",
        detail: "Exa 검색 키가 필요합니다",
      }),
    );
    open();
    await find();
    const alert = within(await screen.findByRole("alert"));
    expect(alert.getByText("Exa 검색 키가 필요합니다")).toBeInTheDocument();
    expect(alert.getByRole("link", { name: "설정 열기" })).toHaveAttribute("href", "/settings");
    expect(alert.queryByRole("button", { name: "다시 찾기" })).toBeNull();
    click("주소로 넣기");
    await screen.findByRole("dialog", { name: "이미지 주소로 넣기" });
    click("닫기");
    await screen.findByRole("button", { name: "대표 이미지 찾기" });
  });

  it("연결이 끊겨 결과를 모르면 다시 찾을 수 있고, 그 사이 들어간 이미지는 보인다", async () => {
    vi.mocked(api.findCover)
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValue(result({ candidates: [candidate("a")] }));
    open();
    await screen.findByRole("button", { name: "대표 이미지 찾기" });
    hasCover(COVER);
    click("대표 이미지 찾기");
    expect(await screen.findByRole("alert")).toHaveTextContent("결과를 확인하지 못했습니다");
    await screen.findByRole("button", { name: "대표 이미지 크게 보기" });
    click("다시 찾기");
    await screen.findByRole("dialog", { name: "대표 이미지 고르기" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("대표 이미지가 있으면 크게 보기에서 다른 이미지를 찾는다", async () => {
    hasCover(COVER);
    vi.mocked(api.findCover).mockResolvedValue(result({ candidates: [candidate("a")] }));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "대표 이미지 크게 보기" }));
    click("다른 이미지 찾기");
    await screen.findByRole("dialog", { name: "대표 이미지 고르기" });
    expect(api.findCover).toHaveBeenCalledExactlyOnceWith("p1");
  });
});
