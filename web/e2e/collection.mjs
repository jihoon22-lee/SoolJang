/** 격리 DB를 생성한 tests/browser/test_collection_browser.py에서만 실행한다. */
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "playwright";

const base = process.argv[2];
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
const api = `${base}/api/v1/`;
const reports = process.env.SOOLJANG_BROWSER_REPORT_DIR;
const browser = await chromium.launch({ headless: true });
const result = { browser: browser.version(), errors: [], steps: [], mobileTargets: [], widths: {} };
const fixture = {
  email: "browser@example.com",
  password: randomUUID(),
  display_name: "합성 컬렉터",
};
const button = (page, name) => page.getByRole("button", { name, exact: true }).first();

async function inspect(page, label) {
  const size = await page.evaluate(() => [
    document.documentElement.clientWidth,
    document.documentElement.scrollWidth,
  ]);
  result.widths[label] = size;
  assert.equal(size[0], size[1], label);
  if (reports)
    await page.screenshot({ path: join(reports, `${label}.png`), animations: "disabled" });
}
function observe(page) {
  page.setDefaultTimeout(14000);
  page.on("pageerror", (err) => result.errors.push(`${err.name} ${err.message.slice(0, 160)}`));
}
async function blockExternal(context) {
  await context.route(/^https?:\/\/(?!127\.0\.0\.1:)/, (route) => route.abort());
}

async function dropFirst(page, path) {
  const posts = [];
  await page.route(api + path, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    const response = await route.fetch();
    posts.push({ status: response.status(), key: route.request().headers()["idempotency-key"] });
    if (posts.length === 1 && response.ok()) return route.abort("failed");
    await route.fulfill({ response });
  });
  return posts;
}
function checkRepeated(posts) {
  assert.deepEqual(
    posts.map((p) => p.status),
    [201, 201],
  );
  assert.ok(posts[0].key);
  assert.equal(posts[0].key, posts[1].key);
}

/** 한 잔 기록 창에서 사진 목록의 술을 고르고 양과 메모를 적는다. */
async function writeTasting(page, name, ml, note) {
  await button(page, "한 잔 기록").click();
  await page.getByRole("dialog").getByRole("button", { name }).first().click();
  await page.getByLabel("마신 양 (ml)").fill(ml);
  await page.getByLabel("시음 메모").fill(note);
}

/** 점수 없이 보유한 술은 '지금 마시면 좋은 술'에 나오고, 근거가 없는 취향 문장은 나오지 않는다. */
async function checkInsights(page, label) {
  await page.goto(`${base}/insights`);
  await page
    .getByRole("region", { name: "지금 마시면 좋은 술" })
    .getByText("합성 응답 유실", { exact: true })
    .first()
    .waitFor();
  assert.equal(await page.getByText(/점수를 후하게|박하게/).count(), 0);
  await inspect(page, label);
  result.steps.push(label);
}

/** 끝자리만 다른 술을 구별할 수 있게, 휴대폰의 목록·검색·고르기는 이름을 끝까지 보여 준다. */
async function checkFullNames(page) {
  const name = "합성 증류소 아메리칸 오크 캐스크 스트렝스 스몰 배치 한정판 열두 번째 겨울 B525";
  const shown = async (scope, where) => {
    const text = scope.getByText(name, { exact: true }).first();
    await text.waitFor();
    const whole = await text.evaluate(
      (el) => el.scrollHeight <= el.clientHeight + 2 && el.scrollWidth <= el.clientWidth + 1,
    );
    assert.ok(whole, where);
  };
  const rename = (path, change) =>
    page.route(api + path, async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      change(json);
      await route.fulfill({ response, json });
    });
  await rename("products?*", (json) => {
    for (const item of json.items) item.name = name;
  });
  await rename("bottles/drinkable*", (json) => {
    for (const row of json) row.product_name = name;
  });
  await page.evaluate(() => localStorage.setItem("sooljang.view.cellar", "list"));
  await page.goto(`${base}/cellar`);
  await shown(page.getByRole("table"), "셀러 목록");
  await inspect(page, "mobile-long-names");
  await button(page, "빠른 검색").click();
  await page.getByRole("dialog").getByRole("searchbox").fill("합성");
  await shown(page.getByRole("dialog"), "빠른 검색");
  await page.goto(base);
  await button(page, "한 잔 기록").click();
  // 앞 단계에서 취소한 초안이 남아 있어 고른 술부터 바꾼다.
  await button(page, "바꾸기").click();
  await shown(page.getByRole("dialog"), "술 고르기");
  await page.evaluate(() => localStorage.removeItem("sooljang.view.cellar"));
  await page.unroute(`${api}products?*`);
  await page.unroute(`${api}bottles/drinkable*`);
  result.steps.push("full-names");
}

// OCR 응답만 고정하고 통화 입력, 원화 환산, 저장, 영수증 연결은 실제 API로 검증한다.
async function checkReceipts(page, get) {
  await page.unroute(`${api}purchases`);
  const png = await page.request.get(`${base}/icons/icon-192.png`);
  assert.equal(png.status(), 200);
  const image = { mimeType: "image/png", buffer: await png.body() };
  result.receipts = [];
  for (const currency of ["USD", "JPY", "EUR", "GBP", "CNY", "HKD", "TWD", "SGD", "AUD"]) {
    await page.goto(base);
    await button(page, "산 술 등록").click();
    const name = `합성 OCR ${currency}`;
    await page.route(
      `${api}ai/extract-intake`,
      (route) =>
        route.fulfill({
          json: {
            provider: "gemini",
            model: "synthetic",
            name,
            currency,
            unit_paid_price: "95",
            volume_ml: 750,
            quantity: 1,
            duplicate_candidates: [],
          },
        }),
      { times: 1 },
    );
    const inputs = page.locator('input[type="file"]');
    await inputs.nth(0).setInputFiles({ ...image, name: "label.png" });
    await inputs.nth(1).setInputFiles({ ...image, name: "receipt.png" });
    await button(page, "AI 분석하기").click();
    await page.locator("#intake-fx-rate").waitFor();
    assert.equal(await page.locator("#intake-currency").inputValue(), currency);
    assert.equal(await page.locator("#intake-fx-price").inputValue(), "95");
    assert.equal(await page.locator("#intake-paid").inputValue(), "");
    await page.locator("#intake-fx-rate").fill("9.123456");
    await button(page, "술장에 등록").click();
    await page.waitForURL("**/cellar/*");
    const pid = new URL(page.url()).pathname.split("/").at(-1);
    const rows = await get(`purchases?product_id=${pid}`);
    assert.equal(rows.length, 1);
    const [purchase] = rows;
    assert.equal(purchase.currency, currency);
    assert.equal(Number(purchase.fx_rate), 9.123456);
    assert.equal(Number(purchase.foreign_unit_price), 95);
    assert.equal(Number(purchase.unit_paid_price), 867);
    const photos = await get(`attachments?purchase_id=${purchase.id}`);
    assert.equal(photos.length, 1);
    assert.equal(photos[0].kind, "receipt");
    assert.equal(photos[0].purchase_id, purchase.id);
    result.receipts.push({
      currency,
      stored: purchase.currency,
      paid: Number(purchase.unit_paid_price),
      linked: true,
    });
  }
  result.steps.push("ocr-currency-receipts");
}

try {
  if (reports) await mkdir(reports, { recursive: true });
  const ctx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    locale: "ko-KR",
    colorScheme: "dark",
    timezoneId: "Asia/Seoul",
    serviceWorkers: "block",
  });
  await blockExternal(ctx);
  const setup = await ctx.request.post(`${api}auth/setup`, { data: fixture });
  assert.equal(setup.status(), 201);
  async function get(path) {
    const res = await ctx.request.get(api + path);
    assert.equal(res.status(), 200, path);
    return res.json();
  }
  const p = await ctx.newPage();
  observe(p);
  const purchases = await dropFirst(p, "purchases");
  await p.goto(base);
  for (const name of ["한 잔 기록", "산 술 등록", "매장 스캔", "AI 소믈리에", "빠른 검색"]) {
    const target = p.getByRole("button", { name, exact: true }).filter({ visible: true }).first();
    await target.waitFor();
    const rect = await target.boundingBox();
    assert.ok(rect && rect.width >= 44 && rect.height >= 44, name);
    result.mobileTargets.push({ name, width: rect.width, height: rect.height });
  }
  await button(p, "산 술 등록").click();
  await p.locator("#intake-name").fill("합성 응답 유실");
  await p.locator("#intake-vol").fill("700");
  await p.locator("#intake-paid").fill("70000");
  await button(p, "술장에 등록").click();
  await button(p, "이전 요청 다시 확인").waitFor();
  await inspect(p, "mobile-retry");
  const before = await get("stats/summary");
  await p.reload();
  await button(p, "산 술 등록").click();
  await button(p, "이전 요청 다시 확인").click();
  await p.waitForURL("**/cellar/*");
  const after = await get("stats/summary");
  checkRepeated(purchases);
  assert.equal(before.purchased_count, 1);
  assert.equal(after.purchased_count, 1);
  assert.equal(Number(after.paid_total), 70000);
  result.purchase = {
    attempts: purchases.length,
    count: after.purchased_count,
    paid: Number(after.paid_total),
  };
  result.steps.push("purchase-reload");
  const b = (await get("bottles/drinkable"))[0];
  const tastings = await dropFirst(p, "tastings");
  await p.goto(base);
  await writeTasting(p, "합성 응답 유실", "30", "바닐라가 나는 같은 잔");
  // 메모에서 찾은 말은 눌러야 태그가 되고, 새로고침 뒤 다시 보낼 때도 그대로여야 한다.
  await p
    .getByRole("group", { name: "메모에 맞는 태그" })
    .getByRole("button", { name: "바닐라/카라멜" })
    .click();
  await button(p, "기록 저장").click();
  await button(p, "이전 요청 다시 확인").waitFor();
  await p.reload();
  await button(p, "한 잔 기록").click();
  await button(p, "이전 요청 다시 확인").click();
  await p.getByRole("dialog").waitFor({ state: "detached" });
  checkRepeated(tastings);
  assert.deepEqual((await get("tastings")).items[0].flavor_tags, ["바닐라/카라멜"]);
  const poured = await get("tastings/summary");
  assert.equal(poured.session_count, 1);
  assert.equal(poured.total_poured_ml, 30);
  assert.equal((await get(`bottles/${b.id}`)).remaining_ml, 670);
  result.tasting = {
    attempts: tastings.length,
    count: poured.session_count,
    poured: poured.total_poured_ml,
  };
  result.steps.push("tasting-reload");
  await writeTasting(p, "합성 응답 유실", "50", "오프라인 취소");
  await ctx.setOffline(true);
  await p.getByText("오프라인 읽기 모드", { exact: false }).first().waitFor();
  await button(p, "기록 저장").click();
  await button(p, "취소").click();
  await p.getByRole("dialog").waitFor({ state: "detached" });
  await ctx.setOffline(false);
  await p.waitForFunction(() => navigator.onLine);
  await p.waitForLoadState("networkidle");
  assert.equal((await get("tastings/summary")).session_count, 1);
  assert.equal((await get(`bottles/${b.id}`)).remaining_ml, 670);
  assert.equal(tastings.length, 2);
  result.steps.push("cancel-without-replay");
  await p.goto(base);
  await p.getByText("합성 응답 유실", { exact: true }).first().waitFor();
  const glass = button(p, "한 잔");
  await glass.waitFor();
  const rect = await glass.boundingBox();
  assert.ok(rect && rect.width >= 44 && rect.height >= 44);
  result.mobileTargets.push({ name: "한 잔", width: rect.width, height: rect.height });
  await inspect(p, "mobile-home");
  await checkInsights(p, "mobile-insights");
  await checkFullNames(p);
  await checkReceipts(p, get);
  const state = await ctx.storageState();
  await ctx.close();

  const desktop = await browser.newContext({
    viewport: { width: 1440, height: 980 },
    serviceWorkers: "allow",
    storageState: state,
    colorScheme: "light",
    timezoneId: "Asia/Seoul",
    locale: "ko-KR",
  });
  await blockExternal(desktop);
  const page = await desktop.newPage();
  observe(page);
  await page.goto(base);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
  await page.getByText("합성 응답 유실", { exact: true }).first().waitFor();
  await inspect(page, "desktop-home");
  await checkInsights(page, "desktop-insights");
  await page.goto(base);
  await desktop.setOffline(true);
  await page.reload();
  await page.getByText(/유효한 사본이 없습니다/).waitFor();
  assert.equal(await page.getByText("합성 응답 유실").count(), 0);
  result.steps.push("locked-by-default");
  await desktop.setOffline(false);
  await page.goto(`${base}/settings?tab=appearance`);
  await page.locator("#offline-key").fill("local-only-passphrase");
  await button(page, "읽기용 사본 저장").click();
  await page.getByText(/사본을 이 기기에 저장했습니다/).waitFor();
  const stored = await page.evaluate(() => localStorage.getItem("sooljang.v3.offline"));
  assert.ok(
    stored && !stored.includes("합성 응답 유실") && !stored.includes("local-only-passphrase"),
  );
  await page.goto(`${base}/settings?tab=maintenance`);
  await page.getByText("데이터 품질 점검 · 빠른 정리").waitFor();
  await button(page, "파일·중복 정밀 점검").click();
  await page.getByText("첨부 파일 이상").waitFor();
  await inspect(page, "desktop-quality");
  await desktop.setOffline(true);
  for (const [route, label] of [
    ["/", "home"],
    ["/cellar", "cellar"],
  ]) {
    await page.goto(base + route);
    await page.reload();
    await page.locator("#unlock-snapshot").fill("local-only-passphrase");
    await button(page, "저장한 사본 열기").click();
    await page.getByText("합성 응답 유실", { exact: true }).first().waitFor();
    await inspect(page, `offline-${label}`);
    if (label === "cellar") {
      assert.equal(await page.locator("main img").count(), 0);
      const search = page.getByLabel("저장한 제품 검색");
      await search.fill("OCR JPY");
      await page.getByText(/저장된 10종 중 1종 표시/).waitFor();
      await page.getByText("합성 OCR JPY", { exact: true }).click();
      await page.getByText(/상세 이력이 이 기기에 저장되지 않았습니다/).waitFor();
      await page.getByText("내 셀러로 돌아가기").click();
      await page.getByText("합성 응답 유실", { exact: true }).first().waitFor();
      result.steps.push("offline-search-detail");
    }
    result.steps.push(`offline-${label}`);
  }
  await desktop.setOffline(false);
  await page.waitForFunction(() => navigator.onLine);
  await page.getByText(/읽기용 사본 ·/).waitFor({ state: "detached" });
  await page.getByText("합성 응답 유실", { exact: true }).first().waitFor();
  await button(page, "로그아웃").click();
  await page.getByText(/컬렉션에 로그인하세요/).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("sooljang.v3.offline")), null);
  result.steps.push("logout-purge");
  assert.deepEqual(result.errors, []);
} finally {
  if (reports) await writeFile(join(reports, "browser.json"), JSON.stringify(result, null, 2));
  await browser.close();
}
