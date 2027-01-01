import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, type BottleItem } from "@/api/client";
import { createQueryClient } from "@/api/queryClient";
import { ToastProvider } from "@/components/ui/Toast";
import { plainDate, todayLocal } from "@/format";
import { OpenedOnControl } from "./OpenedOnControl";

const unknown = {
  id: "b1",
  label_no: 1,
  status: "open",
  opened_on: null,
  updated_at: "2026-12-01T00:00:00Z",
} as BottleItem;
const known = { ...unknown, opened_on: "2026-11-03" } as BottleItem;
const later = "2026-12-02T00:00:00Z";

/** 서버에 있는 병. 새로 읽으면 화면의 병이 이 값으로 바뀐다. */
let server: BottleItem;
const refresh = vi.fn();

function Screen() {
  const [bottle, setBottle] = useState(server);
  refresh.mockImplementation(async () => setBottle(server));
  return <OpenedOnControl bottle={bottle} refresh={refresh} />;
}

function show(bottle: BottleItem) {
  server = bottle;
  render(
    <QueryClientProvider client={createQueryClient()}>
      <ToastProvider>
        <Screen />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const field = () => screen.getByLabelText<HTMLInputElement>("병 1 개봉일");
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const write = (value: string) => fireEvent.change(field(), { target: { value } });

beforeEach(() => {
  refresh.mockReset();
  vi.spyOn(api, "setOpenedOn").mockImplementation(async (_id, { opened_on }) => {
    server = { ...server, opened_on, updated_at: later };
    return server;
  });
});
afterEach(() => vi.restoreAllMocks());

describe("열린 병의 개봉일", () => {
  it("모르는 날은 빈 칸으로 열고, 적은 날을 저장하면 그 날짜와 누른 자리로 돌아온다", async () => {
    show(unknown);
    expect(screen.getByText("미기록")).toBeInTheDocument();
    press("병 1 개봉일 적기");
    // 오늘을 미리 채워 두면 잘못 저장했을 때 없던 날짜가 생긴다.
    expect(field()).toHaveValue("");
    expect(field()).toHaveFocus();
    expect(screen.queryByRole("button", { name: "날짜 지우기" })).toBeNull();
    write("2026-10-09");
    press("저장");
    expect(await screen.findByText("개봉일을 저장했습니다")).toBeInTheDocument();
    expect(await screen.findByText(plainDate("2026-10-09"))).toBeInTheDocument();
    expect(api.setOpenedOn).toHaveBeenCalledExactlyOnceWith("b1", {
      opened_on: "2026-10-09",
      if_unmodified_since: unknown.updated_at,
    });
    expect(screen.queryByLabelText("병 1 개봉일")).toBeNull();
    expect(screen.getByRole("button", { name: "병 1 개봉일 고치기" })).toHaveFocus();
  });

  it("아는 날은 고치거나 지워 미기록으로 되돌릴 수 있다", async () => {
    show(known);
    press("병 1 개봉일 고치기");
    expect(field()).toHaveValue("2026-11-03");
    press("날짜 지우기");
    expect(await screen.findByText("미기록")).toBeInTheDocument();
    expect(api.setOpenedOn).toHaveBeenCalledExactlyOnceWith("b1", {
      opened_on: null,
      if_unmodified_since: known.updated_at,
    });
    expect(screen.getByRole("button", { name: "병 1 개봉일 적기" })).toBeInTheDocument();
  });

  it.each([
    ["비어 있는", ""],
    ["오늘보다 늦은", `${Number(todayLocal().slice(0, 4)) + 1}-01-01`],
    ["연도를 덜 적은", "0026-11-03"],
  ])("%s 날짜는 보내지 않는다", async (_, value) => {
    show(known);
    press("병 1 개봉일 고치기");
    write(value);
    press("저장");
    // 요청은 한 박자 뒤에 나가므로 기다린 다음 확인한다.
    await act(async () => {});
    expect(api.setOpenedOn).not.toHaveBeenCalled();
    expect(field()).toHaveValue(value);
  });

  it("취소하면 적던 날짜를 버리고 적혀 있던 날짜로 돌아간다", () => {
    show(known);
    press("병 1 개봉일 고치기");
    write("2026-11-20");
    press("취소");
    expect(screen.getByText(plainDate("2026-11-03"))).toBeInTheDocument();
    press("병 1 개봉일 고치기");
    expect(field()).toHaveValue("2026-11-03");
  });

  it("거절한 까닭은 날짜를 바꿀 때까지 칸 아래에 남고, 적은 날짜는 그대로 둔다", async () => {
    vi.mocked(api.setOpenedOn).mockRejectedValueOnce(
      new ApiError({ status: 422, detail: "그날보다 먼저 마신 기록이 있습니다" }),
    );
    show(unknown);
    press("병 1 개봉일 적기");
    write("2026-11-20");
    press("저장");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "그날보다 먼저 마신 기록이 있습니다",
    );
    expect(field()).toHaveValue("2026-11-20");
    expect(field()).toBeInvalid();
    write("2026-11-10");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    press("저장");
    expect(await screen.findByText(plainDate("2026-11-10"))).toBeInTheDocument();
  });

  it("서버에 닿지 못해도 적은 날짜를 두고 다시 저장할 수 있다", async () => {
    vi.mocked(api.setOpenedOn).mockRejectedValueOnce(new TypeError("fetch failed"));
    show(unknown);
    press("병 1 개봉일 적기");
    write("2026-11-20");
    press("저장");
    expect(await screen.findByRole("alert")).toHaveTextContent("개봉일을 저장하지 못했습니다");
    press("저장");
    expect(await screen.findByText(plainDate("2026-11-20"))).toBeInTheDocument();
    expect(api.setOpenedOn).toHaveBeenCalledTimes(2);
  });

  const conflict = new ApiError({
    type: "https://sooljang.local/errors/stale-version",
    status: 409,
    detail: "다른 화면에서 기록을 수정했습니다",
  });

  it("다른 화면에서 잔량만 바뀌었으면 새로 읽은 뒤 적던 날짜를 그대로 저장한다", async () => {
    vi.mocked(api.setOpenedOn).mockRejectedValueOnce(conflict);
    show(unknown);
    press("병 1 개봉일 적기");
    write("2026-11-20");
    server = { ...unknown, remaining_ml: 300, updated_at: later };
    press("저장");
    expect(await screen.findByText("다른 화면에서 기록을 수정했습니다")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    expect(field()).toHaveValue("2026-11-20");
    expect(screen.queryByRole("alert")).toBeNull();
    press("저장");
    await waitFor(() =>
      expect(api.setOpenedOn).toHaveBeenLastCalledWith("b1", {
        opened_on: "2026-11-20",
        if_unmodified_since: later,
      }),
    );
  });

  it("다른 화면에서 개봉일이 바뀌었으면 적던 날짜로 덮지 않고 새 날짜를 보인다", async () => {
    vi.mocked(api.setOpenedOn).mockRejectedValueOnce(conflict);
    show(known);
    press("병 1 개봉일 고치기");
    write("2026-11-20");
    server = { ...known, opened_on: "2026-10-31", updated_at: later };
    press("저장");
    expect(await screen.findByText(plainDate("2026-10-31"))).toBeInTheDocument();
    expect(screen.queryByLabelText("병 1 개봉일")).toBeNull();
    expect(api.setOpenedOn).toHaveBeenCalledTimes(1);
  });

  it("오프라인이면 보내지 않고 적던 날짜를 지킨다", async () => {
    show(unknown);
    press("병 1 개봉일 적기");
    write("2026-11-20");
    act(() => onlineManager.setOnline(false));
    press("저장");
    expect(await screen.findByText(/오프라인입니다/)).toBeInTheDocument();
    expect(field()).toHaveValue("2026-11-20");
    await act(async () => onlineManager.setOnline(true));
    expect(api.setOpenedOn).not.toHaveBeenCalled();
  });
});
