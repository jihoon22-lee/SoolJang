import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// 나중에 불러오는 화면은 부하가 있으면 기본 1초 안에 뜨지 않는다.
configure({ asyncUtilTimeout: 5_000 });

window.scrollTo = () => {};

// jsdom 은 고른 파일의 미리보기 주소를 만들지 못한다.
URL.createObjectURL = () => "blob:preview";
URL.revokeObjectURL = () => {};

// jsdom 31 부터 matchMedia 를 직접 제공하고 항상 light 로 답한다. 테스트는 기기 설정이
// 어두운 화면이라는 전제를 쓰므로 버전과 관계없이 같은 값으로 고정한다.
window.matchMedia = (query: string) =>
  ({
    matches: query.includes("dark"),
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }) as MediaQueryList;

if (typeof ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
  localStorage.clear();
  sessionStorage.clear();
});
