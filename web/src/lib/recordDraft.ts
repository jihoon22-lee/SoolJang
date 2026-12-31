import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, type User } from "@/api/client";
import { isOffline } from "./connectivity";
import { clearDraft, loadDraft, saveDraft } from "./drafts";

export const OFFLINE_MESSAGE = "오프라인입니다. 입력은 보관하고 연결 후 직접 저장해 주세요.";

export { isOffline };

export function isVersionConflict(error: unknown) {
  return error instanceof ApiError && error.status === 409 && error.type.endsWith("/stale-version");
}

export interface Submission<T> {
  key: string;
  fields: T;
}

interface RecordDraft<T, P> {
  revision: string;
  fields: T;
  pending: Submission<T> | null;
  progress: P;
  savedEarlier: boolean;
}

function freshKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
}

function unchanged<T>(a: T, b: T) {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** 예전 버전이 남긴 초안을 지금 칸으로 바꾼다. 입력과 보내던 요청에 똑같이 적용해야 같은 요청으로 본다. */
interface Upgrade<T, P> {
  fields: (saved: T) => T;
  progress?: (saved: P) => P;
}

/**
 * 폼의 최초 진입 대상별로 입력과 전송 직전 스냅샷을 함께 보관한다.
 * 같은 입력은 같은 요청으로 확인한다. 새 입력과 다른 탭의 수정본을 성공 응답으로 지우지 않는다.
 * 파일은 저장하지 않으며 자동 재전송하지 않는다.
 */
export function useRecordDraft<T extends object, P extends object>(
  scope: string,
  initial: T,
  emptyProgress: P,
  upgrade?: Upgrade<T, P>,
) {
  const qc = useQueryClient();
  const currentOwner = () => qc.getQueryData<User>(["auth", "me"])?.id;
  const [owner] = useState(currentOwner);
  const key = owner ? `entry.${owner}.${scope}` : null;
  const read = (): RecordDraft<T, P> | null => {
    const saved = key ? loadDraft<RecordDraft<T, P>>(key) : null;
    if (!saved?.fields || !upgrade) return saved;
    return {
      ...saved,
      fields: upgrade.fields(saved.fields),
      pending: saved.pending && {
        ...saved.pending,
        fields: upgrade.fields(saved.pending.fields),
      },
      progress:
        saved.progress && upgrade.progress ? upgrade.progress(saved.progress) : saved.progress,
    };
  };
  const fresh = (): RecordDraft<T, P> => ({
    revision: "",
    fields: initial,
    pending: null,
    progress: emptyProgress,
    savedEarlier: false,
  });
  const [state, setState] = useState(() => {
    const saved = read();
    if (
      saved &&
      typeof saved.revision === "string" &&
      saved.progress &&
      saved.fields &&
      Object.keys(initial).every((k) => Object.hasOwn(saved.fields, k))
    )
      return saved;
    return fresh();
  });
  const [restored, setRestored] = useState(Boolean(state.revision));
  const [conflict, setConflict] = useState(false);
  const [temporary, setTemporary] = useState(false);
  const ref = useRef(state);
  const mounted = useRef(true);
  const active = useRef(false);
  const diskVersion = useRef(state.revision);
  const sameOwner = () => currentOwner() === owner;
  const isCurrent = () => sameOwner() && (!key || (read()?.revision ?? "") === diskVersion.current);
  useEffect(() => {
    mounted.current = true;
    const detectConflict = (event: StorageEvent) => {
      if (!key || (event.key !== null && event.key !== `sooljang.draft.${key}`)) return;
      const revision = loadDraft<RecordDraft<T, P>>(key)?.revision ?? "";
      if (revision !== diskVersion.current) setConflict(true);
    };
    window.addEventListener("storage", detectConflict);
    return () => {
      mounted.current = false;
      window.removeEventListener("storage", detectConflict);
    };
  }, [key]);

  function write(value: RecordDraft<T, P>) {
    const next = { ...value, revision: freshKey() };
    const current = isCurrent();
    if (key && current) {
      saveDraft(key, next);
      if (read()?.revision === next.revision) diskVersion.current = next.revision;
      else setTemporary(true);
    }
    if (!current) setConflict(true);
    ref.current = next;
    setState(next);
  }
  function update(changes: Partial<T>) {
    const prev = ref.current;
    const fields = { ...prev.fields, ...changes };
    if (!unchanged(prev.fields, fields)) write({ ...prev, fields });
  }
  function reload() {
    const saved = read() ?? fresh();
    ref.current = saved;
    diskVersion.current = saved.revision;
    setState(saved);
    setRestored(Boolean(saved.revision));
    setConflict(false);
    setTemporary(false);
  }
  function discard() {
    if (!isCurrent()) {
      setConflict(true);
      return;
    }
    if (key) clearDraft(key);
    reload();
  }
  function start(replay = false): Submission<T> | null {
    if (active.current || isOffline()) return null;
    if (!isCurrent()) {
      setConflict(true);
      return null;
    }
    const value = ref.current;
    if (
      value.savedEarlier ||
      (value.pending && !replay && !unchanged(value.fields, value.pending.fields))
    )
      return null;
    const pending = value.pending ?? { key: freshKey(), fields: value.fields };
    active.current = true;
    write({ ...value, pending });
    return pending;
  }
  function remember(part: Partial<P>) {
    write({ ...ref.current, progress: { ...ref.current.progress, ...part } });
  }
  function checkOwner() {
    if (!isCurrent())
      throw new ApiError({ status: 409, detail: "계정 또는 초안이 바뀌어 저장을 중단했습니다." });
    if (isOffline()) throw new ApiError({ status: 0, detail: OFFLINE_MESSAGE });
  }
  function fail(error: unknown) {
    active.current = false;
    // 명확히 거절된 요청만 폐기한다. 연결 끊김·서버 오류 시에는 원래 요청을 보존한다.
    if (
      error instanceof ApiError &&
      error.status >= 400 &&
      error.status < 500 &&
      error.status !== 408 &&
      isCurrent()
    ) {
      write({ ...ref.current, pending: null });
    }
  }
  function finish(submitted: Submission<T>) {
    active.current = false;
    if (!isCurrent()) {
      setConflict(true);
      return false;
    }
    if (!unchanged(submitted.fields, ref.current.fields)) {
      write({ ...ref.current, pending: null, progress: emptyProgress, savedEarlier: true });
      return false;
    }
    discard();
    return mounted.current;
  }
  return {
    ...state,
    restored,
    temporary,
    conflict,
    update,
    start,
    remember,
    checkOwner,
    fail,
    finish,
    isCurrent,
    sameOwner,
    reload,
    discard,
    isMounted: () => mounted.current,
    changedWhilePending: !!state.pending && !unchanged(state.fields, state.pending.fields),
    acceptNew: () => write({ ...ref.current, pending: null, savedEarlier: false }),
  };
}
