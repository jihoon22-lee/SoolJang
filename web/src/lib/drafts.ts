/**
 * 간단한 localStorage 폼 임시 저장(v2.0).
 * 복잡한 IndexedDB outbox 대신 작성 중이던 시음·등록 폼 초안만 안전하게 보존한다.
 */

const PREFIX = "sooljang.draft.";

export function loadDraft<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(`${PREFIX}${key}`);
    if (!raw) return null;
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function saveDraft<T>(key: string, value: T): void {
  try {
    localStorage.setItem(`${PREFIX}${key}`, JSON.stringify(value));
  } catch {
    // quota or private mode
  }
}

export function clearDraft(key: string): void {
  try {
    localStorage.removeItem(`${PREFIX}${key}`);
  } catch {
    // ignore
  }
}
