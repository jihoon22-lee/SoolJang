import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useViewMode } from "./viewMode";

describe("화면별 보기 방식", () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("고른 보기 방식을 다시 열었을 때도 유지한다", () => {
    const first = renderHook(() => useViewMode("cellar"));
    expect(first.result.current[0]).toBe("grid");
    act(() => first.result.current[1]("list"));
    expect(first.result.current[0]).toBe("list");
    first.unmount();
    expect(renderHook(() => useViewMode("cellar")).result.current[0]).toBe("list");
  });

  it("화면마다 따로 기억한다", () => {
    const cellar = renderHook(() => useViewMode("cellar"));
    act(() => cellar.result.current[1]("list"));
    expect(renderHook(() => useViewMode("wishlist")).result.current[0]).toBe("grid");
  });

  it("알 수 없는 저장값은 무시하고 카드로 시작한다", () => {
    localStorage.setItem("sooljang.view.cellar", "table");
    expect(renderHook(() => useViewMode("cellar")).result.current[0]).toBe("grid");
  });

  it("저장소를 쓸 수 없어도 화면이 열려 있는 동안 전환된다", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const hook = renderHook(() => useViewMode("cellar"));
    expect(hook.result.current[0]).toBe("grid");
    act(() => hook.result.current[1]("list"));
    expect(hook.result.current[0]).toBe("list");
  });
});
