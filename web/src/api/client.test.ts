import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  api,
  attachmentUrl,
  buildQuery,
  readCsrfToken,
  setCsrfToken,
  setUnauthorizedListener,
} from "./client";
import { clearPersistedQueryCache, createQueryClient, shouldPersistQuery } from "./queryClient";

function jsonResponse(body: unknown, status = 200, contentType = "application/json") {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "content-type": contentType },
  });
}

describe("api/client", () => {
  const fetchSpy = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchSpy.mockReset();
    vi.stubGlobal("fetch", fetchSpy);
    setCsrfToken(null);
    setUnauthorizedListener(null);
    // biome-ignore lint/suspicious/noDocumentCookie: reset test CSRF cookie
    document.cookie = "sooljang_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("formats ApiError defaults and custom RFC 9457 fields", () => {
    const basic = new ApiError({ status: 500 });
    expect(basic.status).toBe(500);
    expect(basic.detail).toContain("500");
    expect(basic.type).toBe("about:blank");
    expect(basic.errors).toEqual([]);

    const detailed = new ApiError({
      status: 422,
      type: "urn:sooljang:validation",
      title: "검증 오류",
      detail: "이름이 비어 있습니다",
      errors: [{ field: "name", code: "required", message: "필수" }],
    });
    expect(detailed.title).toBe("검증 오류");
    expect(detailed.errors).toHaveLength(1);
  });

  it("builds query strings omitting empty values and builds attachment URLs", () => {
    expect(buildQuery()).toBe("");
    expect(buildQuery({ q: "맥캘란", empty: "", nil: null, undef: undefined, page: 2 })).toBe(
      "?q=%EB%A7%A5%EC%BA%98%EB%9E%80&page=2",
    );
    expect(attachmentUrl(null)).toBeNull();
    expect(attachmentUrl("att-1")).toBe("/api/v1/attachments/att-1/content?size=medium");
    expect(attachmentUrl("att-1", "thumb")).toBe("/api/v1/attachments/att-1/content?size=thumb");
  });

  it("reads CSRF token from cookie or memory fallback and attaches header on mutations", async () => {
    setCsrfToken("mem-token");
    expect(readCsrfToken()).toBe("mem-token");

    // biome-ignore lint/suspicious/noDocumentCookie: simulate browser CSRF cookie
    document.cookie = "sooljang_csrf=cookie-token; path=/";
    expect(readCsrfToken()).toBe("cookie-token");

    fetchSpy.mockResolvedValueOnce(jsonResponse({ id: "p1" }, 201));
    await api.createTag({ name: "피트" });
    const [, init] = fetchSpy.mock.calls[0] ?? [];
    const headers = init?.headers as Headers;
    expect(headers.get("X-CSRF-Token")).toBe("cookie-token");
    expect(headers.get("Content-Type")).toBe("application/json");
  });

  it("저장 응답이 끊겼거나 HTML로 돌아오면 성공으로 처리하지 않는다", async () => {
    for (const [content, contentType] of [
      ['{"id":', "application/json"],
      ["<html>프록시</html>", "text/html"],
    ]) {
      fetchSpy.mockResolvedValueOnce(
        new Response(content, { status: 201, headers: { "content-type": contentType ?? "" } }),
      );
      await expect(api.createProduct({ name: "테스트" }, "key")).rejects.toMatchObject({
        status: 0,
      });
    }
  });

  it("handles 204, FormData upload, 401 listener, and non-JSON error responses", async () => {
    fetchSpy.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(api.deleteProduct("p1")).resolves.toBeUndefined();

    const fd = new FormData();
    fd.append("kind", "label");
    fetchSpy.mockResolvedValueOnce(jsonResponse({ id: "a1" }));
    await api.uploadAttachment(fd);
    const uploadInit = fetchSpy.mock.calls[1]?.[1];
    expect((uploadInit?.headers as Headers).get("Content-Type")).toBeNull();

    const onUnauth = vi.fn();
    setUnauthorizedListener(onUnauth);
    fetchSpy.mockResolvedValueOnce(
      jsonResponse({ title: "Unauthorized", detail: "세션 만료" }, 401, "application/problem+json"),
    );
    await expect(api.listProducts()).rejects.toThrow("세션 만료");
    expect(onUnauth).toHaveBeenCalledTimes(1);

    // Suppressed on /auth/me
    fetchSpy.mockResolvedValueOnce(new Response("Unauthorized text", { status: 401 }));
    await expect(api.me()).rejects.toThrow("Unauthorized text");
    expect(onUnauth).toHaveBeenCalledTimes(1);
  });

  it("manages CSRF token across setup, login, and logout", async () => {
    const fakePwd = "unit-test-pass-1";
    fetchSpy.mockResolvedValueOnce(
      jsonResponse({ user: { id: "u1" }, csrf_token: "setup-csrf" }, 201), // scan-secrets-allow
    );
    await api.setup({ email: "a@b.c", password: fakePwd, display_name: "관리자" });
    expect(readCsrfToken()).toBe("setup-csrf");

    fetchSpy.mockResolvedValueOnce(
      jsonResponse({ user: { id: "u1" }, csrf_token: "login-csrf" }, 200), // scan-secrets-allow
    );
    await api.login({ email: "a@b.c", password: fakePwd });
    expect(readCsrfToken()).toBe("login-csrf");

    fetchSpy.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.logout();
    expect(readCsrfToken()).toBeNull();
  });

  it("dispatches all REST endpoint wrappers cleanly", async () => {
    fetchSpy.mockImplementation(async () => jsonResponse({}));
    const file = new File(["a,b\n1,2"], "legacy.csv", { type: "text/csv" });
    const fd = new FormData();

    await api.health();
    await api.setupStatus();
    await api.updateProfile("술장지기");
    await api.changePassword("old-pass-1234", "new-pass-1234");
    await api.listProducts({ q: "test" });
    await api.listProducts();
    await api.getProduct("p1");
    await api.createProduct({ name: "테스트" });
    await api.updateProduct("p1", { name: "수정" });
    await api.setProductCover("p1", "a1");
    await api.bulkUpdateProducts({ product_ids: ["p1"], add_tag_names: ["셰리"] });
    await api.addSku("p1", { volume_ml: 700 });
    await api.updateSku("s1", { volume_ml: 750 });
    await api.deleteSku("s1");
    await api.listPurchases({ product_id: "p1" });
    await api.listPurchases();
    await api.createPurchase({ sku_id: "s1", quantity: 1, currency: "KRW", create_bottles: true });
    await api.updatePurchase("pu1", { quantity: 2 });
    await api.deletePurchase("pu1");
    await api.splitPurchase("pu1", { parts: [{ quantity: 1 }] });
    await api.listPurchaseBottles("pu1");
    await api.listVendors();
    await api.createVendor({ name: "마트", kind: "mart" });
    await api.updateVendor("v1", { name: "대형마트" });
    await api.deleteVendor("v1");
    await api.mergeVendor("v1", "v2");
    await api.listDrinkableBottles({ status: "open" });
    await api.listDrinkableBottles();
    await api.listBottles({ product_id: "p1" });
    await api.listBottles();
    await api.openBottle("b1");
    await api.finishBottle("b1");
    await api.giftBottle("b1");
    await api.sellBottle("b1");
    await api.reopenBottle("b1");
    await api.unopenBottle("b1");
    await api.setRemaining("b1", { remaining_ml: 350 });
    await api.moveBottleLocation("b1", "loc1");
    await api.listTastings({ limit: 5 });
    await api.listTastings();
    await api.createTasting({ product_id: "p1", tasted_on: "2026-11-01" });
    await api.updateTasting("t1", { rating: 9 });
    await api.deleteTasting("t1");
    await api.listDeletedTastings();
    await api.restoreTasting("t1");
    await api.tastingSummary({ month: "2026-11" });
    await api.tastingSummary();
    await api.tastingCalendar("2026-11");
    await api.tastingTaxonomy();
    await api.listCategories();
    await api.createCategory({ name: "위스키", sort_order: 0 });
    await api.updateCategory("c1", { name: "싱글몰트" });
    await api.deleteCategory("c1", { reassign_to: "c2" });
    await api.deleteCategory("c1");
    await api.resetCategorySeed();
    await api.listTags();
    await api.updateTag("tg1", { name: "스모키" });
    await api.deleteTag("tg1");
    await api.listStorageLocations();
    await api.createStorageLocation({ name: "거실", kind: "cabinet" });
    await api.updateStorageLocation("l1", { name: "서재" });
    await api.deleteStorageLocation("l1");
    await api.listProducers();
    await api.createProducer({ name: "맥캘란" });
    await api.deleteProducer("pr1");
    await api.mergeProducer("pr1", "pr2");
    await api.listWishlist({ include_archived: false });
    await api.listWishlist();
    await api.createWishlist({ name: "스프링뱅크", currency: "KRW" });
    await api.updateWishlist("w1", { note: "메모" });
    await api.deleteWishlist("w1");
    await api.convertWishlist("w1", { volume_ml: 700, quantity: 1 });
    await api.lookupBarcode("8801234567890");
    await api.listAttachments({ product_id: "p1" });
    await api.deleteAttachment("a1");
    await api.qualityReport();
    await api.analyzeLegacyCsv(file);
    await api.commitLegacyCsv(file);
    await api.statsSummary();
    await api.statsByCategory(true);
    await api.statsByCategory();
    await api.statsRankings(5);
    await api.statsRankings();
    await api.statsTimeseries({ period: "month" });
    await api.statsTimeseries();
    await api.statsFlavors();
    await api.statsInsights({ period: "month" });
    await api.statsInsights();
    await api.statsPivot({ row_dimension: "category", metric: "paid_total" });
    await api.statsRebuyCandidates(5);
    await api.statsRebuyCandidates();
    await api.similarProducts("p1", 4);
    await api.similarProducts("p1");
    await api.listDrinkSoonBottles(5);
    await api.listDrinkSoonBottles();
    expect(api.exportCollectionUrl("json")).toBe("/api/v1/exports/collection?format=json");
    expect(api.exportCollectionUrl("csv")).toBe("/api/v1/exports/collection?format=csv");
    await api.aiSettings();
    await api.upsertAiSetting("openai", { model: "gpt-6-luna", clear_stored_key: false });
    await api.deleteAiSetting("openai");
    await api.listAiModels("openai");
    await api.testAiSetting("openai");
    await api.testAiSetting("openai", "gpt-6.2-sol");
    await api.aiExtractIntake(fd);
    await api.aiSommelier({ mood: "비 오는 날", open_only: false });
    await api.aiLookupProduct({ query: "글렌알라키 15", use_web_search: true });
    await api.aiSuggestFlavors({ note: "꿀과 셰리", category_path: ["위스키"] });

    expect(fetchSpy.mock.calls.length).toBeGreaterThan(75);
  });

  it("excludes auth, ai, and command palette queries from persistence and clears persisted cache", () => {
    const qc = createQueryClient();
    expect(qc).toBeDefined();
    expect(
      shouldPersistQuery({ queryKey: ["products", "list"], state: { status: "success" } } as never),
    ).toBe(true);
    expect(
      shouldPersistQuery({ queryKey: ["products", "list"], state: { status: "error" } } as never),
    ).toBe(false);
    expect(
      shouldPersistQuery({ queryKey: ["auth", "me"], state: { status: "success" } } as never),
    ).toBe(false);
    expect(
      shouldPersistQuery({ queryKey: ["ai", "settings"], state: { status: "success" } } as never),
    ).toBe(false);
    expect(
      shouldPersistQuery({
        queryKey: ["products", "cmd", "glen"],
        state: { status: "success" },
      } as never),
    ).toBe(false);
    window.localStorage.setItem("sooljang.v2.query-cache", "cached");
    clearPersistedQueryCache();
    expect(window.localStorage.getItem("sooljang.v2.query-cache")).toBeNull();
  });
});
