import type { DrinkableBottleItem, Schemas, TastingItem } from "@/api/client";
import { categoryAccentOf, formatVolume, todayLocal } from "@/format";

/** 새 기록과 고치기가 함께 쓰는 칸. */
export interface TastingValues {
  tastedOn: string;
  /** null은 손대지 않은 양이다. 고른 술과 병에 맞는 기본값을 보여 준다. */
  pouredMl: string | null;
  rating: number | null;
  place: string;
  companions: string;
  nose: string;
  palate: string;
  finish: string;
  note: string;
  flavorTags: string[];
  sensory: Record<string, number>;
}

/** 새 기록의 초안. 칸 이름을 바꾸면 쓰던 초안과 답을 못 받은 요청을 알아보지 못한다. */
export interface TastingDraft extends TastingValues {
  mode: "bottle" | "bar";
  bottleId: string;
  productId: string;
  /** 마신 뒤 병에 남은 양. 비어 있으면 적지 않고, "0"이면 병을 비운다. */
  left: string;
  newName: string;
  newCategoryId: string;
}

export interface TastingTarget {
  bottleId?: string | null;
  productId?: string | null;
  /** 병을 다 마셨다고 하며 연 창. */
  finishing?: boolean;
  /** 지난 일을 적을 때 처음 보일 날짜. */
  tastedOn?: string | null;
}

/** 병을 정해 기록 창을 연다. 제품도 알려 주면 병을 한 번 더 찾지 않는다. */
export type PourBottle = (bottleId: string, more?: Omit<TastingTarget, "bottleId">) => void;

/** 나중에 생긴 칸. 그 전에 쓰던 초안에는 없다. */
const ADDED_LATER = { left: "", newName: "", newCategoryId: "" };

export function newTasting(target: TastingTarget, today = todayLocal()): TastingDraft {
  return {
    ...ADDED_LATER,
    mode: target.productId && !target.bottleId ? "bar" : "bottle",
    bottleId: target.bottleId ?? "",
    productId: target.productId ?? "",
    tastedOn: target.tastedOn ?? today,
    pouredMl: null,
    rating: null,
    place: "",
    companions: "",
    nose: "",
    palate: "",
    finish: "",
    note: "",
    flavorTags: [],
    sensory: {},
    ...(target.finishing && { left: "0" }),
  };
}

export function upgradeTasting(fields: Partial<TastingDraft>): TastingDraft {
  if (Object.hasOwn(fields, "left")) return fields as TastingDraft;
  // 예전 창은 방식을 바꿔도 앞서 고른 병이나 제품을 남겨 두었다. 보낼 때 쓰지 않던 쪽을 지운다.
  const unused = fields.mode === "bar" ? { bottleId: "" } : { productId: "" };
  return { ...ADDED_LATER, ...fields, ...unused } as TastingDraft;
}

const TARGET_AND_AMOUNT = new Set([
  "mode",
  "bottleId",
  "productId",
  "newName",
  "newCategoryId",
  "pouredMl",
  "left",
]);

/** 술과 양은 다시 고르기 쉽다. 그 밖에 적은 것이 있을 때만 초안으로 남긴다. */
export function isWorthKeeping(fields: TastingDraft, initial: TastingDraft): boolean {
  return (Object.keys(initial) as (keyof TastingDraft)[]).some(
    (key) =>
      !TARGET_AND_AMOUNT.has(key) && JSON.stringify(fields[key]) !== JSON.stringify(initial[key]),
  );
}

const SWEET_WINE = ["스위트", "주정강화", "포트", "셰리", "마데이라"];
const LOW_ABV = ["탁주", "막걸리"];
const SPIRIT = ["증류", "소주", "쇼추", "리큐르"];

/** 도수를 적지 않은 술은 주종 이름으로 어림한다. */
function abvOf(path: string[], abv: string | number | null | undefined): number | null {
  if (abv !== null && abv !== undefined && abv !== "") return Number(abv);
  const joined = path.join(" ");
  if (LOW_ABV.some((word) => joined.includes(word))) return 6;
  return SPIRIT.some((word) => joined.includes(word)) ? 25 : null;
}

/** 그 술을 보통 따르는 한 잔(ml). */
export function glassMl(path: string[], abv: string | number | null | undefined): number {
  const group = categoryAccentOf(path);
  if (group === "beer") return 250;
  if (group === "whisky") return 30;
  if (group === "wine") return SWEET_WINE.some((w) => path.join(" ").includes(w)) ? 75 : 150;
  const strength = abvOf(path, abv);
  if (strength === null) return group === "spirits" ? 30 : 90;
  if (strength >= 20) return group === "spirits" ? 30 : 50;
  return strength >= 10 ? 90 : 200;
}

export interface PourTarget {
  status: string;
  volumeMl: number;
  remainingMl: number | null;
}

export interface Pour {
  pouredMl: string;
  left: string;
}

export function pourTargetOf(
  bottle: Pick<DrinkableBottleItem, "status" | "volume_ml" | "remaining_ml">,
): PourTarget {
  return {
    status: bottle.status,
    volumeMl: bottle.volume_ml,
    remainingMl: bottle.remaining_ml ?? null,
  };
}

/** 지금 병에서 따를 수 있는 양. 모르면 null. */
function roomIn({ status, volumeMl, remainingMl }: PourTarget): number | null {
  return status === "open" ? remainingMl : volumeMl;
}

/** 병을 비우는 양. 이미 비운 병에는 병 상태를 보내지 않는다. */
function wholeOf(target: PourTarget): Pour {
  return {
    pouredMl: String(roomIn(target) ?? ""),
    left: target.status === "finished" ? "" : "0",
  };
}

export interface PourChoice extends Pour {
  label: string;
}

/** 눌러서 고르는 양. 남은 것보다 큰 잔은 뺀다. 병이 없으면 잔만 남는다. */
export function pourChoices(
  path: string[],
  abv: string | number | null | undefined,
  target: PourTarget | null,
): PourChoice[] {
  const glass = glassMl(path, abv);
  const room = target ? (roomIn(target) ?? target.volumeMl) : Number.POSITIVE_INFINITY;
  const choices: PourChoice[] = [];
  const add = (label: string, ml: number) => {
    if (ml < room) choices.push({ label, pouredMl: String(ml), left: "" });
  };
  add("한 잔", glass);
  add("두 잔", glass * 2);
  if (!target) return choices;
  const half = Math.round(target.volumeMl / 2);
  if (half > glass * 2) add("반 병", half);
  choices.push({
    label: target.status === "open" ? "남은 것 다" : "한 병 다",
    ...wholeOf(target),
  });
  return choices;
}

/** 맥주와 미니어처는 대개 한 번에 비운다. 남은 양을 모르는 병은 넘겨짚지 않는다. */
export function defaultPour(
  path: string[],
  abv: string | number | null | undefined,
  target: PourTarget | null,
): Pour {
  const glass = glassMl(path, abv);
  const small = categoryAccentOf(path) === "beer" || (target?.volumeMl ?? 0) <= glass * 2;
  if (target && roomIn(target) !== null && small) return wholeOf(target);
  // 다 마신 뒤에 적는 큰 병은 그날 얼마나 마셨는지 알 수 없다. 어림한 양을 사실처럼 남기지 않는다.
  if (target?.status === "finished") return { pouredMl: "", left: "" };
  return pourChoices(path, abv, target)[0] ?? { pouredMl: "", left: "" };
}

/** 적어 둔 남은 양이 지금 병에도 맞는 말일 때만 쓴다. 초안을 쓰는 사이 병이 바뀌었을 수 있다. */
function leftNow(left: string, target: PourTarget | null): string {
  if (!target || left === "") return left;
  if (target.status === "finished") return "";
  const unknown = target.status === "open" && target.remainingMl === null;
  return left === "0" || unknown ? left : "";
}

/** 화면에 보이고 저장할 양. 직접 고른 값이 없으면 병에 맞춘다. */
export function pourOf(
  fields: Pick<TastingDraft, "pouredMl" | "left">,
  path: string[],
  abv: string | number | null | undefined,
  target: PourTarget | null,
): Pour {
  if (fields.pouredMl !== null)
    return { pouredMl: fields.pouredMl, left: leftNow(fields.left, target) };
  if (target && fields.left === "0") return wholeOf(target);
  return defaultPour(path, abv, target);
}

/** 오늘·어제·12월 3일·2025년 12월 3일 */
export function spokenDate(iso: string, today = todayLocal()): string {
  if (iso === today) return "오늘";
  const [ty = 0, tm = 1, td = 1] = today.split("-").map(Number);
  if (iso === todayLocal(new Date(ty, tm - 1, td - 1))) return "어제";
  const [y = 0, m = 0, d = 0] = iso.split("-").map(Number);
  return `${y === ty ? "" : `${y}년 `}${m}월 ${d}일`;
}

export interface AfterPour {
  text: string;
  /** 이대로는 저장할 수 없다. */
  blocked: boolean;
  /** 저장하면 병을 다 마신 것이 된다. */
  emptied: boolean;
}

/** 저장하면 병이 어떻게 되는지 미리 말한다. 병 없이 적으면 말할 것이 없다. */
export function afterPour(
  target: PourTarget | null,
  pour: Pour,
  tastedOn: string,
  today = todayLocal(),
): AfterPour | null {
  const poured = pour.pouredMl === "" ? null : Number(pour.pouredMl);
  const stop = (text: string): AfterPour => ({ text, blocked: true, emptied: false });
  const say = (text: string, emptied = false): AfterPour => ({ text, blocked: false, emptied });
  if (poured !== null && !(Number.isInteger(poured) && poured > 0 && poured <= 100_000))
    return stop("마신 양은 1ml부터 정수로 적어 주세요.");
  if (!target) return null;

  const { status, volumeMl } = target;
  const volume = formatVolume(volumeMl);
  if (poured !== null && poured > volumeMl) return stop(`병 용량 ${volume}보다 많습니다.`);
  if (status === "finished") return say("이미 다 마신 병이라 잔량은 바뀌지 않습니다.");

  const room = roomIn(target);
  const emptied = pour.left === "0" || (poured !== null && poured === room);
  if (status === "unopened") {
    const day = spokenDate(tastedOn || today, today);
    const when = day === "오늘" || day === "어제" ? day : `${day}에`;
    if (emptied) return say(`${when} 따서 다 마신 병으로 옮깁니다.`, true);
    return poured === null
      ? say(`${when} 딴 병이 되고, 양을 비우면 ${volume} 그대로 둡니다.`)
      : say(`${when} 딴 병이 되고 ${formatVolume(volumeMl - poured)} 남습니다.`);
  }
  if (emptied) return say("다 마신 병으로 옮깁니다.", true);
  if (room === null) {
    if (pour.left === "")
      return say("잔량을 적은 적 없는 병입니다. 지금 남은 양을 고르면 다음부터 계산합니다.");
    if ((poured ?? 0) + Number(pour.left) > volumeMl)
      return stop(`마신 양과 남은 양을 더하면 병 용량 ${volume}보다 많습니다.`);
    return say(`병에 ${formatVolume(Number(pour.left))} 남은 것으로 적습니다.`);
  }
  if (poured === null) return say(`양을 비우면 잔량 ${formatVolume(room)}는 그대로입니다.`);
  if (poured > room)
    return stop(
      `남은 ${formatVolume(room)}보다 많습니다. 다 마셨다면 ‘병을 비웠음’을 골라 주세요.`,
    );
  return say(`병에 ${formatVolume(room - poured)} 남습니다.`);
}

/** 순서만 다른 점수를 바뀐 값으로 보내지 않게 늘 같은 순서로 적는다. */
function sensoryBody(sensory: Record<string, number>) {
  const scores = Object.entries(sensory).sort(([a], [b]) => a.localeCompare(b));
  return scores.length > 0 ? Object.fromEntries(scores) : null;
}

export function editBody(f: TastingValues) {
  return {
    tasted_on: f.tastedOn,
    poured_ml: f.pouredMl?.trim() ? Number(f.pouredMl) : null,
    rating: f.rating,
    place: f.place.trim() || null,
    companions: f.companions.trim() || null,
    nose: f.nose.trim() || null,
    palate: f.palate.trim() || null,
    finish: f.finish.trim() || null,
    note: f.note.trim() || null,
    flavor_tags: f.flavorTags,
    sensory_profile: sensoryBody(f.sensory),
  };
}

/** `productId`는 병 없이 적을 때의 술이다. 새 술이면 방금 만든 제품이다. */
export function tastingBody(f: TastingDraft, productId: string | null): Schemas["TastingCreate"] {
  const fromBottle = f.mode === "bottle";
  return {
    ...editBody(f),
    bottle_id: fromBottle ? f.bottleId : null,
    product_id: fromBottle ? null : productId,
    ...(fromBottle && f.left !== "" && { bottle_remaining_ml: Number(f.left) }),
  };
}

export function editValues(tasting: TastingItem): TastingValues {
  return {
    tastedOn: tasting.tasted_on,
    pouredMl: tasting.poured_ml != null ? String(tasting.poured_ml) : "",
    rating: tasting.rating ?? null,
    place: tasting.place ?? "",
    companions: tasting.companions ?? "",
    nose: tasting.nose ?? "",
    palate: tasting.palate ?? "",
    finish: tasting.finish ?? "",
    note: tasting.note ?? "",
    flavorTags: tasting.flavor_tags ?? [],
    sensory: { ...(tasting.sensory_profile as Record<string, number> | null) },
  };
}

/** 예전에는 태그를 쉼표로 이은 글로 적었고 감각 점수는 고칠 수 없었다. */
export function upgradeEdit(
  fields: Partial<TastingValues> & { flavorTagsText?: string },
  tasting: TastingItem,
): TastingValues {
  const { flavorTagsText, ...rest } = fields;
  return {
    ...editValues(tasting),
    ...rest,
    ...(typeof flavorTagsText === "string" && {
      flavorTags: flavorTagsText
        .split(",")
        .map((tag) => tag.trim().replace(/^#/, ""))
        .filter(Boolean),
    }),
  };
}

const RECENT = 5;

export function recentValues(rows: TastingItem[], field: "place" | "companions"): string[] {
  const values = rows.map((row) => row[field]?.trim() ?? "").filter(Boolean);
  return [...new Set(values)].slice(0, RECENT);
}

/** 적은 글에 맞는 향미 태그를 말이 나온 차례로 고른다. 무늬의 첫 묶음이 잡힌 말만 맛을 가리킨다. */
export function tagsInText(
  text: string,
  tags: string[],
  patterns: Record<string, string>,
): string[] {
  // " 배향"처럼 앞을 띄운 말을 글머리와 줄머리에서도 찾는다.
  const spaced = ` ${text}`.replace(/\s/g, " ");
  return tags
    .flatMap((tag) => {
      const pattern = patterns[tag];
      if (!pattern) return [];
      const hit = [...spaced.matchAll(new RegExp(pattern, "g"))].find((match) => match[1]);
      return hit ? [{ tag, at: hit.index }] : [];
    })
    .sort((a, b) => a.at - b.at)
    .map(({ tag }) => tag);
}
