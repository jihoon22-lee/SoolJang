import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, type ProductGalleryData, type ProductItem } from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { ProductGallery } from "./ProductGallery";

const product = { id: "p1", name: "합성 표본", category_path: ["위스키"] } as ProductItem;

function photo(id: string, extra: object = {}) {
  return { id, kind: "other", caption: null, created_at: "2026-12-20T12:00:00Z", ...extra };
}

function cover(extra: object = {}) {
  return photo("cover", {
    kind: "cover",
    source: {
      image_url: "https://img.example.org/bottle.png",
      page_url: "https://shop.example.org/item/1",
      title: "합성 표본 700ml",
      match: "exact",
      fetched_at: "2026-12-31T00:00:00Z",
      ...extra,
    },
  });
}

function gallery(photos: object[], front: object | null = cover(), total = photos.length) {
  return { cover: front, photos, total } as unknown as ProductGalleryData;
}

function open(data: ProductGalleryData) {
  vi.spyOn(api, "productPhotos").mockResolvedValue(data);
  return render(
    <ToastProvider>
      <QueryClientProvider client={createQueryClient()}>
        <ProductGallery product={product} />
      </QueryClientProvider>
    </ToastProvider>,
  );
}

const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const files = (...names: string[]) => names.map((name) => new File(["mock"], name));
const add = (list: File[]) =>
  fireEvent.change(screen.getByLabelText("사진 추가"), { target: { files: list } });

async function openFirstPhoto() {
  const [first] = await screen.findAllByRole("button", { name: /내 사진 크게 보기/ });
  if (first) fireEvent.click(first);
}

beforeEach(() => {
  vi.spyOn(api, "uploadAttachment").mockResolvedValue(photo("new") as never);
  vi.spyOn(api, "deleteAttachment").mockResolvedValue(undefined);
});
afterEach(() => {
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
});

describe("대표 이미지와 내 사진 갤러리", () => {
  it("대표 이미지와 내 사진을 한 줄로 이어 크게 넘겨 본다", async () => {
    open(gallery([photo("mine", { tasted_on: "2026-12-24" }), photo("older")]));
    fireEvent.click(await screen.findByRole("button", { name: "대표 이미지 크게 보기" }));
    const viewer = screen.getByRole("dialog");
    expect(within(viewer).getByText("1 / 3")).toBeInTheDocument();
    expect(within(viewer).getByRole("img", { name: "합성 표본 대표 이미지" })).toHaveAttribute(
      "src",
      "/api/v1/attachments/cover/content?size=medium",
    );
    const link = within(viewer).getByRole("link", { name: /shop\.example\.org/ });
    expect(link).toHaveAttribute("href", "https://shop.example.org/item/1");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));

    click("다음 사진");
    expect(within(viewer).getByText("2026-12-24 시음 사진")).toBeInTheDocument();
    fireEvent.keyDown(viewer, { key: "ArrowRight" });
    expect(within(viewer).getByText("2026-12-20에 올린 사진")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "다음 사진" })).toBeDisabled();
    fireEvent.keyDown(viewer, { key: "ArrowRight" });
    expect(within(viewer).getByText("3 / 3")).toBeInTheDocument();
    fireEvent.keyDown(viewer, { key: "ArrowLeft" });
    expect(within(viewer).getByText("2 / 3")).toBeInTheDocument();
    click("닫기");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("크게 보기를 닫으면 열었던 사진으로 키보드 초점이 돌아온다", async () => {
    open(gallery([photo("a"), photo("b")]));
    const [opener] = await screen.findAllByRole("button", { name: /내 사진 크게 보기/ });
    opener?.focus();
    if (opener) fireEvent.click(opener);
    expect(screen.getByRole("dialog")).toContainElement(document.activeElement as HTMLElement);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await waitFor(() => expect(opener).toHaveFocus());
  });

  it("화면을 밀어 넘기고 세로로 움직이거나 두 손가락으로 확대할 때는 넘기지 않는다", async () => {
    open(gallery([photo("a"), photo("b")], null));
    await openFirstPhoto();
    const stage = screen.getByTestId("viewer-stage");
    const swipe = (from: [number, number], to: [number, number], fingers = 1) => {
      const at = ([clientX, clientY]: [number, number]) => ({ clientX, clientY });
      const start = Array(fingers).fill(at(from));
      fireEvent.touchStart(stage, { touches: start, changedTouches: start });
      fireEvent.touchEnd(stage, { changedTouches: [at(to)] });
    };
    swipe([300, 100], [100, 110]);
    expect(screen.getByText("2 / 2")).toBeInTheDocument();
    swipe([100, 100], [140, 300]);
    swipe([100, 100], [300, 100], 2);
    expect(screen.getByText("2 / 2")).toBeInTheDocument();
    swipe([100, 100], [300, 110]);
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
  });

  it.each([
    ["edition", "연도나 도안이 다를 수 있습니다"],
    ["pack", "용량이나 포장이 다를 수 있습니다"],
    ["chosen", "직접 고른 이미지"],
  ])("확인 정도가 %s인 대표 이미지는 그 사실을 알린다", async (match, note) => {
    open(gallery([], cover({ match, page_url: "javascript:alert(1)" })));
    fireEvent.click(await screen.findByRole("button", { name: "대표 이미지 크게 보기" }));
    expect(screen.getByText(note)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /출처/ })).toBeNull();
  });

  it("대표 이미지가 없으면 주종 그림을 보이고 내 사진으로 대신하지 않는다", async () => {
    open(gallery([photo("mine")], null));
    await screen.findByRole("button", { name: /내 사진 크게 보기/ });
    expect(screen.queryByRole("button", { name: "대표 이미지 크게 보기" })).toBeNull();
    expect(screen.queryByRole("img", { name: "합성 표본" })).toBeNull();
  });

  it("사진이 많으면 접어 두고 모두 펼칠 수 있다", async () => {
    open(gallery(Array.from({ length: 11 }, (_, i) => photo(`p${i}`))));
    expect(await screen.findAllByRole("button", { name: /내 사진 크게 보기/ })).toHaveLength(7);
    click("사진 4장 더 보기");
    expect(screen.getAllByRole("button", { name: /내 사진 크게 보기/ })).toHaveLength(11);
  });

  it("종류를 묻지 않고 여러 장을 올리며 실패한 사진만 다시 보낸다", async () => {
    vi.mocked(api.uploadAttachment)
      .mockResolvedValueOnce(photo("one") as never)
      .mockRejectedValueOnce(new ApiError({ status: 422, detail: "파일이 너무 큽니다" }))
      .mockResolvedValue(photo("rest") as never);
    open(gallery([]));
    await screen.findByRole("button", { name: "대표 이미지 크게 보기" });
    add([]);
    expect(api.uploadAttachment).not.toHaveBeenCalled();
    add(files("glass.jpg", "big.jpg", "bar.jpg"));
    await screen.findByText("사진 2장을 추가했습니다");
    expect(screen.getByRole("alert")).toHaveTextContent("big.jpg");
    expect(screen.getByRole("alert")).toHaveTextContent("파일이 너무 큽니다");
    const sent = vi.mocked(api.uploadAttachment).mock.calls.map(([form]) => form);
    expect(sent.map((form) => (form.get("file") as File).name)).toEqual([
      "glass.jpg",
      "big.jpg",
      "bar.jpg",
    ]);
    expect(sent[0]?.get("product_id")).toBe("p1");
    expect(sent[0]?.has("set_as_cover")).toBe(false);

    click("다시 올리기");
    await screen.findByText("사진을 추가했습니다");
    expect(api.uploadAttachment).toHaveBeenCalledTimes(4);
    expect((vi.mocked(api.uploadAttachment).mock.calls[3]?.[0].get("file") as File).name).toBe(
      "big.jpg",
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("연결이 끊겨 있으면 사진을 보내지 않고 알린다", async () => {
    open(gallery([]));
    await screen.findByRole("button", { name: "대표 이미지 크게 보기" });
    act(() => onlineManager.setOnline(false));
    add(files("glass.jpg"));
    await screen.findByText("오프라인입니다. 연결한 뒤 사진을 올려 주세요.");
    expect(api.uploadAttachment).not.toHaveBeenCalled();
  });

  it("사진을 지우면 다음 사진으로 넘어가고 지우지 못하면 그대로 둔다", async () => {
    open(gallery([photo("a"), photo("b")], null));
    await openFirstPhoto();
    vi.mocked(api.deleteAttachment).mockRejectedValueOnce(new Error("failed"));
    click("사진 삭제");
    expect(screen.getByText("이 사진을 삭제할까요?")).toBeInTheDocument();
    // 확인 창에서 누른 화살표가 뒤의 사진을 넘기지 않는다.
    fireEvent.keyDown(screen.getByRole("button", { name: "취소" }), { key: "ArrowRight" });
    click("삭제");
    await screen.findByText("사진을 삭제하지 못했습니다");
    expect(screen.getByText("1 / 2")).toBeInTheDocument();

    vi.mocked(api.productPhotos).mockResolvedValue(gallery([photo("b")], null));
    click("삭제");
    // 한 장만 남으면 넘길 것이 없으므로 화살표와 장 수를 보이지 않는다.
    await waitFor(() => expect(screen.queryByText(/^\d+ \/ \d+$/)).toBeNull());
    expect(screen.queryByRole("button", { name: "다음 사진" })).toBeNull();
    expect(screen.getByRole("button", { name: "사진 삭제" })).toBeInTheDocument();
    expect(api.deleteAttachment).toHaveBeenLastCalledWith("a");
    vi.mocked(api.productPhotos).mockResolvedValue(gallery([], null));
    click("사진 삭제");
    click("삭제");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("대표 이미지를 지우면 주종 그림으로 돌아가고 내 사진은 남는다고 알린다", async () => {
    open(gallery([photo("mine")]));
    fireEvent.click(await screen.findByRole("button", { name: "대표 이미지 크게 보기" }));
    click("대표 이미지 삭제");
    expect(screen.getByText(/주종 그림으로 돌아갑니다/)).toBeInTheDocument();
    click("삭제");
    await waitFor(() => expect(api.deleteAttachment).toHaveBeenCalledWith("cover"));
  });

  it("사진을 불러오지 못해도 술의 그림과 다시 시도를 보인다", async () => {
    vi.spyOn(api, "productPhotos").mockRejectedValue(new ApiError({ status: 500, detail: "x" }));
    render(
      <ToastProvider>
        <QueryClientProvider client={createQueryClient()}>
          <ProductGallery product={{ ...product, cover_attachment_id: "cover" }} />
        </QueryClientProvider>
      </ToastProvider>,
    );
    expect(screen.getByRole("img", { name: "합성 표본" })).toBeInTheDocument();
    await screen.findByText("사진을 불러오지 못했습니다", {}, { timeout: 8000 });
    expect(screen.getByRole("button", { name: /다시/ })).toBeInTheDocument();
  });
});
