import { useSyncExternalStore } from "react";

type Updater = (reloadPage?: boolean) => Promise<void>;

// 서비스 워커는 인증보다 먼저 준비될 수 있다. 새 문서가 열릴 때까지 업데이트를 유지한다.
let pending: Updater | null = null;
const listeners = new Set<() => void>();

export function setPendingUpdate(updater: Updater | null) {
  pending = updater;
  for (const notify of listeners) notify();
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}

export function usePendingUpdate() {
  return useSyncExternalStore(subscribe, () => pending);
}
