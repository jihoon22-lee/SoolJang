import aliasDictionary from "../../src/sooljang/domain/search_aliases.json";

/**
 * 검색·자동완성 랭킹.
 *
 * 사용자 요청: "글" 을 치면 "글"로 시작하는 술이 위, "글"이 포함되기만 하는 술이 아래.
 * "글렌"이 되면 "글렌"으로 시작하는 것이 다시 우선. 검색창과 자동완성이 같은 규칙을 쓰도록
 * 여기 모은다 — `sync/queries.ts::matchesText` 는 예전엔 단순 `includes()` 라 순위가 없었다.
 *
 * 한글 초성 검색("ㄱㄹㄱㅇ" → "글렌고인")도 여기서 처리한다. 외부 의존성 없이 유니코드
 * 한글 음절(가~힣, U+AC00~U+D7A3) 분해 공식으로 구현한다.
 */

const CHOSUNG = [
  "ㄱ",
  "ㄲ",
  "ㄴ",
  "ㄷ",
  "ㄸ",
  "ㄹ",
  "ㅁ",
  "ㅂ",
  "ㅃ",
  "ㅅ",
  "ㅆ",
  "ㅇ",
  "ㅈ",
  "ㅉ",
  "ㅊ",
  "ㅋ",
  "ㅌ",
  "ㅍ",
  "ㅎ",
] as const;

const HANGUL_SYLLABLE_BASE = 0xac00;
const HANGUL_SYLLABLE_LAST = 0xd7a3;
//: 중성 21개 × 종성 28개 — 한 초성이 차지하는 음절 코드 범위.
const SYLLABLES_PER_CHOSUNG = 21 * 28;

/** 한글 음절을 초성으로 분해한다. 초성이 아닌 문자(영문·숫자·이미 자모인 문자)는 그대로 둔다. */
export function extractChosung(text: string): string {
  let result = "";
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 0;
    if (code >= HANGUL_SYLLABLE_BASE && code <= HANGUL_SYLLABLE_LAST) {
      const index = Math.floor((code - HANGUL_SYLLABLE_BASE) / SYLLABLES_PER_CHOSUNG);
      result += CHOSUNG[index];
    } else {
      result += ch;
    }
  }
  return result;
}

function isChosungOnly(text: string): boolean {
  if (text.length === 0) return false;
  return [...text].every((ch) => (CHOSUNG as readonly string[]).includes(ch));
}

/**
 * 제품 중복 판정용 정규화 키. 백엔드 `normalize_name_for_matching`(`legacy/normalize.py`)
 * 과 규칙을 맞춘다 — 공백·구두점·대소문자 차이를 제거해 같은 술이 다른 문자열로 갈리지
 * 않게 한다.
 */
export function normalizeNameForMatching(name: string): string {
  const value = name.normalize("NFKC").toLowerCase().replaceAll("ß", "ss").replaceAll("ς", "σ");
  if (!/[\p{L}\p{N}]/u.test(value)) return "";
  return value.replace(/[^\p{L}\p{N}\p{M}]+/gu, " ").trim();
}

//: 이 문자 뒤는 "단어 시작"으로 친다. 접두사 다음으로 높은 순위.
const WORD_BOUNDARY = /[\s\-_·,./()]/;

/** 검색어가 후보 이름 안에서 몇 번째 순위로 일치하는지. 일치하지 않으면 `null`. */
function matchRank(haystack: string, needle: string): number | null {
  const index = haystack.indexOf(needle);
  if (index === -1) return null;
  if (index === 0) return 0; // 접두사
  if (WORD_BOUNDARY.test(haystack[index - 1] ?? "")) return 1; // 단어 시작
  return 2; // 부분 일치
}

/** `rankByQuery` 가 쓰는 것과 같은 규칙으로 일치 여부만 확인한다(초성 포함). */
export function matchesQuery(name: string, query: string): boolean {
  return rankOf(name, query) !== null;
}

/**
 * "1.1" → "1100". 부동소수 곱셈(1.1 * 1000 = 1100.0000000000002)을 피하려고 소수점을 문자열로
 * 세 자리 옮긴다. 서버 `domain/search.py::_liters_to_ml`과 같은 결과여야 한다(D244).
 */
export function litersToMl(liters: string): string {
  const [whole = "", fraction = ""] = liters.split(".");
  const padded = fraction.padEnd(3, "0");
  const integer = `${whole}${padded.slice(0, 3)}`.replace(/^0+(?=\d)/, "");
  const rest = padded.slice(3).replace(/0+$/, "");
  return rest ? `${integer}.${rest}` : integer;
}

// 리터는 `0.7l병`처럼 한글이 붙어도 바꾸되, `batch 1l2` 같은 판본 표기(뒤에 숫자·밑줄)는 그대로 둔다.
export function normalizeSearchText(value: string): string {
  return value
    .normalize("NFKC")
    .toLowerCase()
    .normalize("NFD")
    .replace(/(\p{Script=Latin})\p{M}+/gu, "$1")
    .normalize("NFC")
    .replace(/(\d+)\s*(?:years?\s*old|years?|yo|yr|y|년)(?![a-z])/g, "$1")
    .replace(/(\d+(?:\.\d+)?)\s*l(?![a-z0-9_])/g, (_, n: string) => `${litersToMl(n)}ml`)
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}
const ALIAS_RULES = aliasDictionary.flatMap((entry) =>
  [...entry.aliases]
    .sort((a, b) => b.length - a.length)
    .map((alias) => ({
      pattern: new RegExp(
        `(?<![a-z가-힣])${normalizeSearchText(alias).split(" ").join("\\s*")}(?![a-z가-힣])`,
        "g",
      ),
      canonical: normalizeSearchText(entry.canonical),
    })),
);
const canonicalCache = new Map<string, string>();
function canonicalSearch(value: string): string {
  const cached = canonicalCache.get(value);
  if (cached !== undefined) return cached;
  let result = normalizeSearchText(value);
  for (const rule of ALIAS_RULES) result = result.replace(rule.pattern, rule.canonical);
  if (canonicalCache.size >= 16384) {
    const first = canonicalCache.keys().next();
    if (!first.done) canonicalCache.delete(first.value);
  }
  canonicalCache.set(value, result);
  return result;
}
export function expandSearchQueries(query: string): string[] {
  const original = query.trim();
  if (!original) return [];
  for (const entry of aliasDictionary) {
    for (const alias of [...entry.aliases].sort((a, b) => b.length - a.length)) {
      const target = /[가-힣]/.test(alias)
        ? entry.canonical
        : (entry.aliases[0] ?? entry.canonical);
      const needle = alias
        .split(/\s+/)
        .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
        .join("\\s*")
        .replaceAll("’", "['’]");
      const expanded = original.replace(
        new RegExp(`(?<![a-z가-힣])${needle}(?![a-z가-힣])`, "gi"),
        target,
      );
      if (expanded !== original) return [original, expanded];
    }
  }
  return [original];
}

// 한글 별칭(공백 제거). 입력 중인 앞부분("발렌", "글렌리")을 별칭 전체로 채워 볼 때 쓴다.
const KOREAN_ALIASES = [
  ...new Set(
    aliasDictionary.flatMap((entry) =>
      entry.aliases
        .filter((alias) => /[가-힣]/.test(alias))
        .map((alias) => normalizeSearchText(alias).replaceAll(" ", "")),
    ),
  ),
].sort();

const completionCache = new Map<string, string[]>();

/**
 * 질의 끝의 한글 두 글자 이상이 별칭의 앞부분이면 그 별칭으로 채운 질의들(서버와 같은 규칙).
 * 후보마다 다시 계산하지 않게 질의별로 기억하고, 끝 글자는 뒤에서 한 번만 훑는다(정규식
 * 역추적으로 긴 입력에서 제곱 시간이 들지 않게).
 */
function aliasPrefixCompletions(query: string): string[] {
  const cached = completionCache.get(query);
  if (cached) return cached;
  const compact = normalizeSearchText(query).replaceAll(" ", "");
  let start = compact.length;
  while (start > 0 && isHangulSyllable(compact.charAt(start - 1))) start -= 1;
  const typed = compact.slice(start);
  const result =
    typed.length < 2
      ? []
      : KOREAN_ALIASES.filter((alias) => alias !== typed && alias.startsWith(typed)).map(
          (alias) => compact.slice(0, start) + alias,
        );
  if (completionCache.size >= 256) completionCache.clear();
  completionCache.set(query, result);
  return result;
}

function isHangulSyllable(character: string): boolean {
  return character >= "가" && character <= "힣";
}

function rankOf(name: string, query: string): number | null {
  const exact = exactRankOf(name, query);
  if (exact !== null) return exact;
  // 별칭을 끝까지 치기 전에도 후보를 보여 준다. 직접 일치보다 뒤에 둔다.
  const completed = aliasPrefixCompletions(query)
    .map((candidate) => exactRankOf(name, candidate))
    .filter((rank): rank is number => rank !== null);
  return completed.length ? Math.min(...completed) + 3 : null;
}

function chosungRank(name: string, chosungNeedle: string): number | null {
  const direct = matchRank(extractChosung(name).replaceAll(" ", ""), chosungNeedle);
  if (direct !== null) return direct;
  const canonical = canonicalSearch(name);
  for (const entry of aliasDictionary) {
    const key = normalizeSearchText(entry.canonical);
    if (!canonical.includes(key)) continue;
    for (const alias of entry.aliases) {
      const rank = matchRank(
        extractChosung(canonical.replace(key, alias)).replaceAll(" ", ""),
        chosungNeedle,
      );
      if (rank !== null) return rank + 3;
    }
  }
  return null;
}

function exactRankOf(name: string, query: string): number | null {
  const needle = query.trim().toLowerCase();
  if (!needle) return 0;
  if (isChosungOnly(needle)) {
    return chosungRank(name, needle);
  }
  const rawTokens = needle
    .replace(/(?<=[ㄱ-ㅎ])(?=\d)|(?<=\d)(?=[ㄱ-ㅎ])/g, " ")
    .split(/\s+/)
    .filter(Boolean);
  const chosungTokens = rawTokens.filter(isChosungOnly);
  if (chosungTokens.length > 0) {
    let best = 0;
    for (const tok of chosungTokens) {
      const r = chosungRank(name, tok);
      if (r === null) return null;
      best = Math.max(best, r);
    }
    const rest = rawTokens.filter((tok) => !isChosungOnly(tok)).join(" ");
    if (!rest) return best;
    const restRank = exactRankOf(name, rest);
    return restRank === null ? null : Math.max(best, restRank);
  }
  const haystack = canonicalSearch(name);
  const canonicalNeedle = canonicalSearch(needle);
  // 질의의 숫자는 정규화한 이름의 숫자와 통째로 맞아야 한다. 이름 원문의 소수("0.7L"의 "0.7")도
  // 인정하되 소수 전체로만 본다 — "0"·"7" 조각으로 나누면 "7"이 700ml에 걸린다(서버와 같은 규칙).
  const haystackNumbers = new Set(haystack.match(/\d+/g) ?? []);
  const rawNumbers = new Set([
    ...(name.toLowerCase().match(/\d+(?:\.\d+)?/g) ?? []),
    ...haystackNumbers,
  ]);
  const wholeNumbers = (canonicalNeedle.match(/\d+/g) ?? []).every((n) => haystackNumbers.has(n));
  // 정규화는 "0.7"을 "0 7"로 나누므로 소수는 질의 원문에서 읽는다.
  const rawDecimals = (needle.toLowerCase().match(/\d+(?:\.\d+)?/g) ?? []).every((n) =>
    rawNumbers.has(n),
  );
  if (!wholeNumbers && !rawDecimals) return null;
  if (name.toLowerCase() === needle) return -1;
  const direct = matchRank(name.toLowerCase(), needle);
  if (direct !== null) return direct;
  if (!canonicalNeedle) return null;
  const compactHaystack = haystack.replaceAll(" ", "");
  const canonicalRank = matchRank(compactHaystack, canonicalNeedle.replaceAll(" ", ""));
  if (canonicalRank !== null) return canonicalRank + 3;
  const tokens = canonicalNeedle.split(" ").filter(Boolean);
  if (tokens.length > 1 && tokens.every((tok) => compactHaystack.includes(tok))) {
    return 5;
  }
  return null;
}

/**
 * 후보를 이름과 검색어로 랭킹한다: 접두사 > 단어 시작 > 부분 일치, 동순위는 이름순.
 * 검색어가 모두 한글 초성이면 후보 이름의 초성과 비교한다. 일치하지 않는 후보는 뺀다.
 */
export function rankByQuery<T>(
  items: readonly T[],
  query: string,
  nameOf: (item: T) => string,
): T[] {
  const needle = query.trim();
  if (!needle) return [...items];

  const scored: { item: T; rank: number; name: string }[] = [];
  for (const item of items) {
    const name = nameOf(item);
    const rank = rankOf(name, needle);
    if (rank === null) continue;
    scored.push({ item, rank, name });
  }

  scored.sort((a, b) => (a.rank !== b.rank ? a.rank - b.rank : a.name.localeCompare(b.name)));
  return scored.map((s) => s.item);
}
