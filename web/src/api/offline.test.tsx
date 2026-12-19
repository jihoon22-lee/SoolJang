import { webcrypto } from "node:crypto";
import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AuthGate, useAuth } from "@/components/AuthGate";
import { OfflineAccess } from "@/components/OfflineAccess";
import { ApiError, api, setReadOnlySnapshot, type User } from "./client";
import {
  ACCESS_KEY,
  accessMarker,
  discardSnapshot,
  notifyAccountChange,
  SNAPSHOT_KEY,
  savedSnapshot,
  saveSnapshot,
  unlockSnapshot,
} from "./offline";
import { clearLegacyCache, createQueryClient, shouldPersistQuery } from "./queryClient";

const user: User = {
  id: "test-a",
  email: "a@example.com",
  role: "owner",
  display_name: "테스트 사용자",
};
const passphrase = "local synthetic phrase";
function testClient() {
  const qc = createQueryClient();
  qc.setQueryData(["auth", "me"], user);
  qc.setQueryData(["history", "purchases", "p1"], "제외할 변경 이력");
  qc.setQueryData(["tastings", "deleted"], "휴지통");
  qc.setQueryData(["ai", "settings"], "민감 설정");
  return qc;
}

function PrivateView() {
  const auth = useAuth();
  return (
    <button type="button" onClick={() => void auth.logout()}>
      사본 닫기 {auth.user.display_name}
    </button>
  );
}

beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
  vi.spyOn(api, "me").mockResolvedValue(user);
  vi.spyOn(api, "statsSummary").mockResolvedValue({ in_stock_count: 7 } as never);
  vi.spyOn(api, "listDrinkSoonBottles").mockResolvedValue([]);
  vi.spyOn(api, "listTastings").mockResolvedValue({ items: [] });
  vi.spyOn(api, "listProducts").mockResolvedValue({ items: [{ name: "저장할 제품" }] } as never);
  vi.spyOn(api, "listDrinkableBottles").mockResolvedValue([]);
  vi.spyOn(api, "listCategories").mockResolvedValue({ items: [], max_depth: 0, depth_limit: 6 });
  vi.spyOn(api, "listTags").mockResolvedValue([]);
  vi.spyOn(api, "listStorageLocations").mockResolvedValue([]);
});
afterEach(() => {
  setReadOnlySnapshot(false);
  onlineManager.setOnline(true);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("stores only selected queries behind local unlock, never credentials or pending mutations", async () => {
  const qc = testClient();
  expect(savedSnapshot()).toBeNull();
  const expiry = await saveSnapshot(qc, user, passphrase);
  const stored = localStorage.getItem(SNAPSHOT_KEY);
  expect(stored).not.toContain(passphrase);
  expect(stored).not.toContain(user.email);
  expect(stored).not.toContain("저장할 제품");
  const info = savedSnapshot(user.id);
  expect(info?.expires).toBe(expiry);
  await expect(unlockSnapshot("wrong phrase")).rejects.toThrow();
  const unlocked = await unlockSnapshot(passphrase);
  expect(unlocked.user.id).toBe(user.id);
  expect(unlocked.data.mutations).toEqual([]);
  expect(JSON.stringify(unlocked.data)).toContain("저장할 제품");
  expect(JSON.stringify(unlocked.data)).not.toMatch(/휴지통|민감 설정|변경 이력/);
  for (const key of ["history", "backup", "auth", "ai", "unknown"]) {
    expect(shouldPersistQuery({ state: { status: "success" }, queryKey: [key] } as never)).toBe(
      false,
    );
  }
  localStorage.setItem(SNAPSHOT_KEY, JSON.stringify({ ...info, owner: "other" }));
  await expect(unlockSnapshot(passphrase)).rejects.toThrow();
  expect(savedSnapshot(user.id)).toBeNull();
  expect(localStorage.getItem(SNAPSHOT_KEY)).toBeNull();
});

it("rejects malformed, removed and expired snapshots and a changed account while saving", async () => {
  localStorage.setItem(SNAPSHOT_KEY, "{");
  expect(savedSnapshot()).toBeNull();
  localStorage.setItem(
    SNAPSHOT_KEY,
    JSON.stringify({ owner: user.id, payload: "test", expires: Date.now() - 1000 }),
  );
  expect(savedSnapshot()).toBeNull();
  await expect(unlockSnapshot(passphrase)).rejects.toThrow();
  const qc = testClient();
  await expect(saveSnapshot(qc, user, "short")).rejects.toThrow();
  await expect(saveSnapshot(qc, { ...user, id: "wrong" }, passphrase)).rejects.toThrow();
  vi.mocked(api.me).mockResolvedValueOnce({ ...user, id: "changed" });
  await expect(saveSnapshot(qc, user, passphrase)).rejects.toThrow();
  vi.mocked(api.me).mockImplementationOnce(async () => {
    notifyAccountChange("logout");
    return user;
  });
  await expect(saveSnapshot(qc, user, passphrase)).rejects.toThrow();
  expect(accessMarker()).toMatch(/^logout:/);
  localStorage.setItem("sooljang.v2.query-cache", "old");
  clearLegacyCache();
  expect(localStorage.getItem("sooljang.v2.query-cache")).toBeNull();
});

it("keeps offline reading locked by default then restores an explicit snapshot", async () => {
  const qc = testClient();
  const first = render(
    <QueryClientProvider client={qc}>
      <OfflineAccess user={user} />
    </QueryClientProvider>,
  );
  fireEvent.change(screen.getByLabelText(/이 기기 전용 암호/), { target: { value: passphrase } });
  fireEvent.click(screen.getByRole("button", { name: "읽기용 사본 저장" }));
  expect(
    await screen.findByText(/사본을 이 기기에 저장했습니다/, {}, { timeout: 5000 }),
  ).toBeInTheDocument();
  first.unmount();
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  onlineManager.setOnline(false);
  const cold = createQueryClient();
  render(
    <QueryClientProvider client={cold}>
      <AuthGate>
        <PrivateView />
      </AuthGate>
    </QueryClientProvider>,
  );
  expect(screen.queryByText(/테스트 사용자/)).toBeNull();
  fireEvent.change(screen.getByLabelText("이 기기 전용 암호"), { target: { value: "wrong" } });
  fireEvent.click(screen.getByRole("button", { name: "저장한 사본 열기" }));
  expect(await screen.findByRole("alert", {}, { timeout: 5000 })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("이 기기 전용 암호"), { target: { value: passphrase } });
  fireEvent.click(screen.getByRole("button", { name: "저장한 사본 열기" }));
  const close = await screen.findByText(/사본 닫기/, {}, { timeout: 5000 });
  expect(cold.getQueryData(["stats", "summary"])).toEqual({ in_stock_count: 7 });
  await expect(api.createTag({ name: "가상" })).rejects.toMatchObject({ status: 0 });
  fireEvent.click(close);
  expect(await screen.findByText(/유효한 사본이 없습니다/)).toBeInTheDocument();
  expect(localStorage.getItem(SNAPSHOT_KEY)).toBeNull();
});

it("deletes device data on 401 and hides an open session on another tab's account change", async () => {
  const qc = testClient();
  const view = render(
    <QueryClientProvider client={qc}>
      <AuthGate>
        <PrivateView />
      </AuthGate>
    </QueryClientProvider>,
  );
  expect(await screen.findByText(/사본 닫기/)).toBeInTheDocument();
  fireEvent(window, new StorageEvent("storage", { key: ACCESS_KEY, newValue: "login:b" }));
  expect(await screen.findByText(/로그인하세요/)).toBeInTheDocument();
  expect(qc.getQueryData(["history", "purchases", "p1"])).toBeUndefined();
  view.unmount();
  localStorage.setItem(SNAPSHOT_KEY, "private");
  localStorage.setItem("sooljang.draft.1", "private");
  vi.mocked(api.me).mockRejectedValue(new ApiError({ status: 401 }));
  vi.spyOn(api, "setupStatus").mockResolvedValue({ needs_setup: false });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <AuthGate>
        <PrivateView />
      </AuthGate>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(localStorage.getItem(SNAPSHOT_KEY)).toBeNull());
  expect(localStorage.getItem("sooljang.draft.1")).toBeNull();
  discardSnapshot();
});
