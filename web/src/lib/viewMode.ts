import { useDeviceSetting } from "./deviceSetting";

export type ViewMode = "grid" | "list";
export type ViewScreen = "cellar" | "home" | "tastings" | "wishlist";

/** 화면별 카드/목록 선택. */
export function useViewMode(screen: ViewScreen): [ViewMode, (next: ViewMode) => void] {
  const [stored, store] = useDeviceSetting(`sooljang.view.${screen}`);
  return [stored === "list" ? "list" : "grid", store];
}
