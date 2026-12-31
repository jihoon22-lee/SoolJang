import { dehydrate, type QueryClient } from "@tanstack/react-query";
import { api, type User } from "./client";
import { shouldPersistQuery } from "./queryClient";

export const SNAPSHOT_KEY = "sooljang.v3.offline";
export const ACCESS_KEY = "sooljang.v3.access";
const MAX_AGE = 24 * 60 * 60 * 1000;
const encoder = new TextEncoder();

type Envelope = {
  owner: string;
  expires: number;
  salt: string;
  iv: string;
  payload: string;
};

type Snapshot = { user: User; data: ReturnType<typeof dehydrate> };

function bytes(value: string) {
  return Uint8Array.from(atob(value), (c) => c.charCodeAt(0));
}

function base64(value: Uint8Array) {
  let binary = "";
  for (let i = 0; i < value.length; i += 8192)
    binary += String.fromCharCode(...value.subarray(i, i + 8192));
  return btoa(binary);
}

function metadata(owner: string, expires: number) {
  return encoder.encode(JSON.stringify([SNAPSHOT_KEY, owner, expires]));
}

async function encryptionKey(passphrase: string, salt: Uint8Array<ArrayBuffer>) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(passphrase), "PBKDF2", false, [
    "deriveKey",
  ]);
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256" },
    key,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

export function discardSnapshot() {
  try {
    localStorage.removeItem(SNAPSHOT_KEY);
  } catch {
    /* 저장 차단 환경 */
  }
}

export function savedSnapshot(owner?: string): Envelope | null {
  try {
    const raw = localStorage.getItem(SNAPSHOT_KEY);
    if (!raw) return null;
    const info: Envelope = JSON.parse(raw);
    if (
      typeof info.owner !== "string" ||
      typeof info.payload !== "string" ||
      !Number.isFinite(info.expires) ||
      info.expires <= Date.now() ||
      info.expires > Date.now() + MAX_AGE ||
      (owner && info.owner !== owner)
    ) {
      discardSnapshot();
      return null;
    }
    return info;
  } catch {
    discardSnapshot();
    return null;
  }
}

export function accessMarker() {
  try {
    return localStorage.getItem(ACCESS_KEY);
  } catch {
    return null;
  }
}

export function notifyAccountChange(state: "login" | "logout") {
  try {
    localStorage.setItem(ACCESS_KEY, `${state}:${crypto.randomUUID()}`);
  } catch {
    /* 메모리에서만 전환 */
  }
}

/** 홈과 첫 셀러 페이지를 확보한다. 인증·키·변경 이력·재전송 대기열은 저장하지 않는다. */
async function primeSnapshot(qc: QueryClient) {
  const params = { limit: 60, sort: "updated_at", order: "desc" };
  await Promise.all([
    qc.fetchQuery({
      queryKey: ["stats", "summary"],
      queryFn: api.statsSummary,
      staleTime: 0,
    }),
    qc.fetchQuery({
      queryKey: ["bottles", "drink-soon"],
      queryFn: () => api.listDrinkSoonBottles(50),
      staleTime: 0,
    }),
    qc.fetchQuery({
      queryKey: ["tastings", "recent"],
      queryFn: () => api.listTastings({ limit: 6 }),
      staleTime: 0,
    }),
    qc.fetchInfiniteQuery({
      queryKey: ["products", "infinite", params],
      initialPageParam: undefined as string | undefined,
      queryFn: ({ pageParam }) => api.listProducts({ ...params, cursor: pageParam }),
      getNextPageParam: (page) => page.next_cursor ?? undefined,
      staleTime: 0,
    }),
    qc.fetchInfiniteQuery({
      queryKey: ["bottles", "drinkable", "open", "pages"],
      initialPageParam: undefined as string | undefined,
      queryFn: ({ pageParam }) =>
        api.listDrinkableBottles({ status: "open", limit: 12, after_id: pageParam }),
      getNextPageParam: (page) => (page.length === 12 ? page.at(-1)?.id : undefined),
      staleTime: 0,
    }),
    qc.fetchQuery({ queryKey: ["categories"], queryFn: api.listCategories, staleTime: 0 }),
    qc.fetchQuery({
      queryKey: ["storage-locations"],
      queryFn: api.listStorageLocations,
      staleTime: 0,
    }),
    qc.fetchQuery({ queryKey: ["tags"], queryFn: api.listTags, staleTime: 0 }),
  ]);
}

export async function saveSnapshot(qc: QueryClient, user: User, passphrase: string) {
  if (!crypto.subtle || !navigator.onLine || passphrase.trim().length < 10) {
    throw new Error("온라인 상태에서 10자 이상 암호를 사용하세요.");
  }
  const marker = accessMarker();
  const valid = () =>
    qc.getQueryData<User>(["auth", "me"])?.id === user.id && accessMarker() === marker;
  if (!valid()) throw new Error("계정을 다시 확인하세요.");
  await primeSnapshot(qc);
  if ((await api.me()).id !== user.id || !valid()) throw new Error("계정이 변경되었습니다.");
  const snapshot: Snapshot = {
    user,
    data: dehydrate(qc, {
      shouldDehydrateMutation: () => false,
      shouldDehydrateQuery: shouldPersistQuery,
    }),
  };
  const expires = Date.now() + MAX_AGE;
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await encryptionKey(passphrase, salt);
  const encrypted = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: metadata(user.id, expires) },
    key,
    encoder.encode(JSON.stringify(snapshot)),
  );
  if (!valid()) throw new Error("계정이 변경되었습니다.");
  const info: Envelope = {
    owner: user.id,
    expires,
    salt: base64(salt),
    iv: base64(iv),
    payload: base64(new Uint8Array(encrypted)),
  };
  localStorage.setItem(SNAPSHOT_KEY, JSON.stringify(info));
  return expires;
}

export async function unlockSnapshot(passphrase: string) {
  const info = savedSnapshot();
  if (!info) throw new Error("유효한 사본이 없습니다.");
  const key = await encryptionKey(passphrase, bytes(info.salt));
  const data = await crypto.subtle.decrypt(
    {
      name: "AES-GCM",
      iv: bytes(info.iv),
      additionalData: metadata(info.owner, info.expires),
    },
    key,
    bytes(info.payload),
  );
  const decoded: Snapshot = JSON.parse(new TextDecoder().decode(data));
  if (decoded.user.id !== info.owner || savedSnapshot()?.payload !== info.payload) {
    throw new Error("이 기기의 저장 상태가 변경되었습니다.");
  }
  return { user: decoded.user, expires: info.expires, data: { ...decoded.data, mutations: [] } };
}
