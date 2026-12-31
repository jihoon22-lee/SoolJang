import { describe, expect, it } from "vitest";
import type { TastingItem } from "@/api/client";
import {
  afterPour,
  defaultPour,
  editBody,
  editValues,
  glassMl,
  isWorthKeeping,
  newTasting,
  type PourTarget,
  pourChoices,
  pourOf,
  recentValues,
  spokenDate,
  tagsInText,
  tastingBody,
  upgradeEdit,
  upgradeTasting,
} from "./tastingForm";

const WHISKY = ["양주", "위스키", "싱글몰트 위스키"];
const BEER = ["맥주", "Lager"];
const MAKGEOLLI = ["전통주", "탁주"];
const today = "2026-12-31";
const unopened = (volumeMl: number): PourTarget => ({
  status: "unopened",
  volumeMl,
  remainingMl: null,
});
const open = (volumeMl: number, remainingMl: number | null): PourTarget => ({
  status: "open",
  volumeMl,
  remainingMl,
});
const labels = (target: PourTarget | null, path = WHISKY, abv: string | null = "46") =>
  pourChoices(path, abv, target).map((c) => `${c.label} ${c.pouredMl || "?"}/${c.left || "-"}`);

describe("술에 맞는 한 잔", () => {
  it.each([
    [WHISKY, "46", 30],
    [["와인", "레드와인"], "13.5", 150],
    [["와인", "스위트와인", "토카이"], "11", 75],
    [["와인", "주정강화와인", "포트와인"], "20", 75],
    [["사케"], "15", 90],
    [["사케", "고구마쇼추"], "25", 50],
    [BEER, "5", 250],
    [MAKGEOLLI, "6", 200],
    [["전통주", "약주"], "13", 90],
    [["전통주", "증류주"], "40", 50],
    [["전통주", "탁주"], null, 200],
    [["전통주", "증류주"], null, 50],
    [["전통주", "약주"], null, 90],
    [["양주", "기타 양주", "리큐르"], "17", 90],
    [[], null, 30],
  ])("%j %s도는 %dml", (path, abv, ml) => {
    expect(glassMl(path, abv)).toBe(ml);
  });

  it("병의 상태에 맞는 양만 고를 수 있다", () => {
    expect(labels(unopened(700))).toEqual([
      "한 잔 30/-",
      "두 잔 60/-",
      "반 병 350/-",
      "한 병 다 700/0",
    ]);
    expect(labels(open(700, 450))).toEqual([
      "한 잔 30/-",
      "두 잔 60/-",
      "반 병 350/-",
      "남은 것 다 450/0",
    ]);
    // 남은 양보다 큰 잔은 보이지 않고, 잔량을 모르면 마신 양 없이 비웠다고만 적는다.
    expect(labels(open(700, 50))).toEqual(["한 잔 30/-", "남은 것 다 50/0"]);
    expect(labels(open(700, 20))).toEqual(["남은 것 다 20/0"]);
    expect(labels(open(700, null))).toEqual([
      "한 잔 30/-",
      "두 잔 60/-",
      "반 병 350/-",
      "남은 것 다 ?/0",
    ]);
    expect(labels(null)).toEqual(["한 잔 30/-", "두 잔 60/-"]);
    // 이미 비운 병에는 병을 바꾸는 값을 보내지 않는다.
    expect(labels({ status: "finished", volumeMl: 500, remainingMl: 0 }, BEER, "5")).toEqual([
      "한 잔 250/-",
      "한 병 다 500/-",
    ]);
  });

  it("맥주와 작은 병은 한 병을 다 마신 것으로, 나머지는 한 잔으로 시작한다", () => {
    const start = (path: string[], abv: string | null, target: PourTarget | null) => {
      const { pouredMl, left } = defaultPour(path, abv, target);
      return [pouredMl, left];
    };
    expect(start(BEER, "5", unopened(500))).toEqual(["500", "0"]);
    expect(start(BEER, "5", open(500, 200))).toEqual(["200", "0"]);
    expect(start(MAKGEOLLI, "6", unopened(750))).toEqual(["200", ""]);
    expect(start(MAKGEOLLI, "6", unopened(360))).toEqual(["360", "0"]);
    expect(start(MAKGEOLLI, "12", unopened(500))).toEqual(["90", ""]);
    expect(start(WHISKY, "46", unopened(50))).toEqual(["50", "0"]);
    expect(start(WHISKY, "46", unopened(700))).toEqual(["30", ""]);
    // 남은 양을 모르는 병을 묻지 않고 비우지는 않는다.
    expect(start(BEER, "5", open(500, null))).toEqual(["250", ""]);
    expect(start(BEER, "5", null)).toEqual(["250", ""]);
    const finished = (volumeMl: number) => ({ status: "finished", volumeMl, remainingMl: 0 });
    expect(start(BEER, "5", finished(500))).toEqual(["500", ""]);
    // 큰 병은 여러 날에 걸쳐 비웠을 수 있어 양을 비워 둔다.
    expect(start(WHISKY, "46", finished(700))).toEqual(["", ""]);
  });

  it("손대지 않은 양은 병을 따라가고, 적은 양은 그대로 둔다", () => {
    const fields = newTasting({ bottleId: "b1" }, today);
    expect(pourOf(fields, WHISKY, "46", unopened(700))).toMatchObject({ pouredMl: "30", left: "" });
    expect(pourOf({ ...fields, pouredMl: "45" }, WHISKY, "46", unopened(700))).toEqual({
      pouredMl: "45",
      left: "",
    });
    expect(pourOf({ ...fields, pouredMl: "" }, WHISKY, "46", unopened(700)).pouredMl).toBe("");
    const emptied: PourTarget = { status: "finished", volumeMl: 700, remainingMl: 0 };
    expect(pourOf({ ...fields, pouredMl: "45", left: "0" }, WHISKY, "46", emptied)).toEqual({
      pouredMl: "45",
      left: "",
    });
    // 어림해 둔 남은 양은 잔량을 모르는 병에만 뜻이 있다. 비웠다는 표시는 잔량을 알아도 남긴다.
    const half = { ...fields, pouredMl: "30", left: "350" };
    expect(pourOf(half, WHISKY, "46", open(700, null)).left).toBe("350");
    expect(pourOf(half, WHISKY, "46", open(700, 400)).left).toBe("");
    expect(pourOf(half, WHISKY, "46", unopened(700)).left).toBe("");
    expect(pourOf({ ...half, left: "0" }, WHISKY, "46", open(700, 400)).left).toBe("0");
    const finishing = newTasting({ bottleId: "b1", finishing: true }, today);
    expect(pourOf(finishing, WHISKY, "46", open(700, 120))).toMatchObject({
      pouredMl: "120",
      left: "0",
    });
    expect(pourOf(finishing, WHISKY, "46", open(700, null))).toMatchObject({
      pouredMl: "",
      left: "0",
    });
  });
});

describe("저장하면 병이 어떻게 되는지", () => {
  const outcome = (target: PourTarget | null, pouredMl: string, left = "", day = today) =>
    afterPour(target, { pouredMl, left }, day, today);

  it.each([
    [unopened(700), "30", "", "오늘 딴 병이 되고 670ml 남습니다."],
    [unopened(700), "", "", "오늘 딴 병이 되고, 양을 비우면 700ml 그대로 둡니다."],
    [unopened(500), "500", "0", "오늘 따서 다 마신 병으로 옮깁니다."],
    [unopened(500), "500", "", "오늘 따서 다 마신 병으로 옮깁니다."],
    [open(700, 450), "30", "", "병에 420ml 남습니다."],
    [open(700, 450), "", "", "양을 비우면 잔량 450ml는 그대로입니다."],
    [open(700, 450), "450", "", "다 마신 병으로 옮깁니다."],
    [open(700, 450), "600", "0", "다 마신 병으로 옮깁니다."],
    [open(700, null), "30", "350", "병에 350ml 남은 것으로 적습니다."],
    [open(700, null), "", "0", "다 마신 병으로 옮깁니다."],
  ])("%j에서 %s을 마시면(남은 양 %s) %s", (target, poured, left, text) => {
    expect(outcome(target, poured, left)).toEqual({
      text,
      blocked: false,
      emptied: text.includes("다 마신 병으로"),
    });
  });

  it("지난 날짜로 적으면 그날 딴 것으로 말한다", () => {
    expect(outcome(unopened(700), "30", "", "2026-12-30")?.text).toMatch(/^어제 딴 병이 되고/);
    expect(outcome(unopened(700), "30", "", "2026-11-03")?.text).toMatch(
      /^11월 3일에 딴 병이 되고/,
    );
    expect(outcome(unopened(500), "500", "0", "2025-11-03")?.text).toMatch(
      /^2025년 11월 3일에 따서/,
    );
  });

  it("저장할 수 없는 양은 이유를 말하고 막는다", () => {
    expect(outcome(open(700, 450), "451")).toMatchObject({
      blocked: true,
      text: "남은 450ml보다 많습니다. 다 마셨다면 ‘병을 비웠음’을 골라 주세요.",
    });
    expect(outcome(unopened(700), "701", "0")).toMatchObject({ blocked: true });
    expect(outcome(open(700, null), "300", "525")).toMatchObject({
      blocked: true,
      text: "마신 양과 남은 양을 더하면 병 용량 700ml보다 많습니다.",
    });
    for (const wrong of ["0", "-3", "12.5", "9e9"])
      expect(outcome(null, wrong)).toMatchObject({
        blocked: true,
        text: "마신 양은 1ml부터 정수로 적어 주세요.",
      });
  });

  it("병 없이 적거나 이미 비운 병이면 바뀌는 병이 없다", () => {
    expect(outcome(null, "30")).toBeNull();
    expect(outcome({ status: "finished", volumeMl: 700, remainingMl: 0 }, "30")).toMatchObject({
      text: "이미 다 마신 병이라 잔량은 바뀌지 않습니다.",
      blocked: false,
    });
  });
});

describe("보내는 내용", () => {
  const filled = {
    ...newTasting({ bottleId: "b1" }, today),
    pouredMl: "30",
    rating: 8,
    note: " 한 줄 ",
    flavorTags: ["꿀"],
  };

  it("병에서 마신 기록은 병만, 병 없는 기록은 제품만 보낸다", () => {
    expect(tastingBody(filled, "p9")).toEqual({
      bottle_id: "b1",
      product_id: null,
      tasted_on: today,
      poured_ml: 30,
      rating: 8,
      place: null,
      companions: null,
      nose: null,
      palate: null,
      finish: null,
      note: "한 줄",
      flavor_tags: ["꿀"],
      sensory_profile: null,
    });
    expect(tastingBody({ ...filled, left: "0" }, "p9")).toMatchObject({ bottle_remaining_ml: 0 });
    expect(tastingBody({ ...filled, mode: "bar", left: "0" }, "p9")).toMatchObject({
      bottle_id: null,
      product_id: "p9",
    });
    expect(tastingBody({ ...filled, mode: "bar", left: "0" }, "p9")).not.toHaveProperty(
      "bottle_remaining_ml",
    );
  });

  it("새 칸이 없던 초안은 같은 요청을 그대로 다시 보낸다", () => {
    const { left, newName, newCategoryId, ...old } = filled;
    const upgraded = upgradeTasting(old);
    expect(upgraded).toMatchObject({ left: "", newName: "", newCategoryId: "" });
    expect(tastingBody(upgraded, null)).toEqual(tastingBody(filled, null));
    expect(JSON.stringify(tastingBody(upgraded, null))).not.toContain("bottle_remaining_ml");
  });

  it("예전 초안에 남은 쓰지 않던 병이나 제품은 지우고, 지금 초안은 그대로 둔다", () => {
    const { left, newName, newCategoryId, ...old } = filled;
    const both = { ...old, bottleId: "b1", productId: "p2" };
    expect(upgradeTasting({ ...both, mode: "bottle" })).toMatchObject({
      bottleId: "b1",
      productId: "",
    });
    expect(upgradeTasting({ ...both, mode: "bar" })).toMatchObject({
      bottleId: "",
      productId: "p2",
    });
    const current = { ...filled, bottleId: "b1", productId: "p1" };
    expect(upgradeTasting(current)).toBe(current);
  });

  it("술과 양만 고르고 닫은 창은 초안으로 남길 것이 없다", () => {
    const initial = newTasting({}, today);
    expect(isWorthKeeping({ ...initial, bottleId: "b1", pouredMl: "60", left: "0" }, initial)).toBe(
      false,
    );
    expect(isWorthKeeping({ ...initial, rating: 7 }, initial)).toBe(true);
    expect(isWorthKeeping({ ...initial, newName: "새 술" }, initial)).toBe(false);
    expect(isWorthKeeping({ ...initial, newName: "새 술", note: "향이 좋다" }, initial)).toBe(true);
  });
});

describe("고치기", () => {
  const tasting = {
    id: "t1",
    tasted_on: "2026-12-01",
    poured_ml: 30,
    rating: 6,
    note: "기존",
    flavor_tags: ["과일", "분류에 없는 말"],
    sensory_profile: { finish: 2, body: 4 },
  } as unknown as TastingItem;

  it("예전 초안의 쉼표 태그를 풀고, 그때 없던 감각은 기록 그대로 둔다", () => {
    const { flavorTags, sensory, ...rest } = editValues(tasting);
    const upgraded = upgradeEdit({ ...rest, flavorTagsText: "#과일, 꿀 ,," }, tasting);
    expect(upgraded.flavorTags).toEqual(["과일", "꿀"]);
    expect(upgraded.sensory).toEqual(tasting.sensory_profile);
    expect(upgraded).not.toHaveProperty("flavorTagsText");
    expect(upgradeEdit(editValues(tasting), tasting)).toEqual(editValues(tasting));
  });

  it("순서만 다른 감각 점수는 바뀐 것으로 보지 않는다", () => {
    const values = editValues(tasting);
    const reordered = { ...values, sensory: { body: 4, finish: 2 } };
    expect(JSON.stringify(editBody(reordered))).toBe(JSON.stringify(editBody(values)));
    expect(editBody({ ...values, sensory: {}, pouredMl: "" })).toMatchObject({
      sensory_profile: null,
      poured_ml: null,
    });
  });
});

describe("날짜와 최근 값", () => {
  it("가까운 날은 말로, 먼 날은 해까지 적는다", () => {
    expect(
      ["2026-12-31", "2026-12-30", "2026-12-03", "2025-01-09"].map((d) => spokenDate(d, today)),
    ).toEqual(["오늘", "어제", "12월 3일", "2025년 1월 9일"]);
    expect(spokenDate("2026-12-31", "2027-01-01")).toBe("어제");
  });

  it("최근에 적은 순서로 겹치지 않게 모은다", () => {
    const rows = ["집", null, "단골 바", " 집 ", "", "친구네", "호텔", "역 앞", "여섯째"].map(
      (place) => ({
        place,
      }),
    );
    expect(recentValues(rows as TastingItem[], "place")).toEqual([
      "집",
      "단골 바",
      "친구네",
      "호텔",
      "역 앞",
    ]);
  });
});

describe("메모에 맞는 태그", () => {
  const patterns = {
    꿀: "(?:꿀꺽)|(꿀|조청)",
    바닐라: "(?:(?!))|(바닐라)",
    "청사과/배": "(?:(?!))|(사과| 배향)",
  };
  const find = (text: string) => tagsInText(text, ["바닐라", "꿀", "청사과/배"], patterns);

  it("고를 수 있는 태그 가운데 적은 말에 맞는 것을 나온 차례로 고른다", () => {
    expect(find("조청 뒤에 바닐라, 다시 꿀")).toEqual(["꿀", "바닐라"]);
    expect(tagsInText("바닐라와 꿀", ["꿀", "셰리"], patterns)).toEqual(["꿀"]);
    expect(find("")).toEqual([]);
  });

  it("맛이 아닌 말 안에서는 찾지 않는다", () => {
    expect(find("꿀꺽 넘어간다")).toEqual([]);
    expect(find("꿀꺽 넘어가는 꿀물")).toEqual(["꿀"]);
  });

  it("띄어 쓴 말은 글머리와 줄머리에서도 찾는다", () => {
    expect(find("배향이 난다")).toEqual(["청사과/배"]);
    expect(find("부드럽다\n배향이 난다")).toEqual(["청사과/배"]);
    expect(find("선배향초")).toEqual([]);
  });
});
