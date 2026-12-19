import { onlineManager } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

export function isOffline() {
  return !onlineManager.isOnline() || navigator.onLine === false;
}

export function useOffline() {
  return useSyncExternalStore(onlineManager.subscribe, isOffline);
}
