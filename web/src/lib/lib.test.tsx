import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { ApiError } from "@/api/client";
import { clearPersistedQueryCache, createQueryClient } from "@/api/queryClient";
import { cn } from "./cn";
import { clearDraft, loadDraft, saveDraft } from "./drafts";
import { ThemeProvider, useTheme } from "./theme";

function ThemeHarness() {
  const { preference, resolved, setPreference, cycleTheme } = useTheme();
  return (
    <div>
      <span data-testid="pref">{preference}</span>
      <span data-testid="resolved">{resolved}</span>
      <button type="button" onClick={() => setPreference("light")}>
        라이트
      </button>
      <button type="button" onClick={() => setPreference("dark")}>
        다크
      </button>
      <button type="button" onClick={cycleTheme}>
        전환
      </button>
    </div>
  );
}

describe("lib utilities", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("merges class names cleanly with cn", () => {
    expect(cn("p-2", false && "hidden", "p-4")).toBe("p-4");
  });

  it("saves, loads, clears drafts and handles corrupt JSON", () => {
    expect(loadDraft("missing")).toBeNull();
    saveDraft("tasting", { note: "바닐라" });
    expect(loadDraft<{ note: string }>("tasting")).toEqual({ note: "바닐라" });
    clearDraft("tasting");
    expect(loadDraft("tasting")).toBeNull();

    localStorage.setItem("sooljang.draft.broken", "{invalid");
    expect(loadDraft("broken")).toBeNull();
  });

  it("configures QueryClient retry policy and clears persisted cache", () => {
    const qc = createQueryClient();
    const retry = qc.getDefaultOptions().queries?.retry;
    expect(typeof retry).toBe("function");
    if (typeof retry === "function") {
      expect(retry(0, new ApiError({ status: 400 }))).toBe(false);
      expect(retry(0, new ApiError({ status: 500 }))).toBe(true);
      expect(retry(1, new ApiError({ status: 500 }))).toBe(false);
    }
    localStorage.setItem("sooljang.v2.query-cache", "cached");
    clearPersistedQueryCache();
    expect(localStorage.getItem("sooljang.v2.query-cache")).toBeNull();
  });

  it("switches themes via ThemeProvider and updates documentElement", () => {
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    document.head.appendChild(meta);
    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>,
    );
    expect(screen.getByTestId("pref").textContent).toBe("system");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(meta.getAttribute("content")).toBe("#0F1311");

    fireEvent.click(screen.getByText("라이트"));
    expect(screen.getByTestId("resolved").textContent).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(meta.getAttribute("content")).toBe("#F8F5EE");
    expect(localStorage.getItem("sooljang.theme")).toBe("light");

    fireEvent.click(screen.getByText("전환"));
    expect(screen.getByTestId("resolved").textContent).toBe("dark");
    meta.remove();
  });

  it("throws when useTheme is called outside ThemeProvider", () => {
    expect(() => render(<ThemeHarness />)).toThrow("ThemeProvider");
  });
});
