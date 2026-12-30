import { useState } from "react";

export type ViewMode = "grid" | "list";
export type ViewScreen = "cellar" | "home" | "tastings" | "wishlist";

const storageKey = (screen: ViewScreen) => `sooljang.view.${screen}`;

function readStored(screen: ViewScreen): ViewMode {
  try {
    return localStorage.getItem(storageKey(screen)) === "list" ? "list" : "grid";
  } catch {
    return "grid";
  }
}

/** 화면별 카드/목록 선택. 개인 기록이 아닌 기기 설정이라 로그아웃해도 남긴다. */
export function useViewMode(screen: ViewScreen): [ViewMode, (next: ViewMode) => void] {
  const [mode, setModeState] = useState(() => readStored(screen));
  const setMode = (next: ViewMode) => {
    setModeState(next);
    try {
      localStorage.setItem(storageKey(screen), next);
    } catch {
      // 저장소를 쓸 수 없으면 화면이 열려 있는 동안만 유지한다.
    }
  };
  return [mode, setMode];
}
