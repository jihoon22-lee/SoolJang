import { useState } from "react";

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** 이 기기에 남는 화면 설정. 개인 기록이 아니라 로그아웃해도 남긴다. */
export function useDeviceSetting(key: string): [string | null, (next: string) => void] {
  const [value, setValue] = useState(() => readStored(key));
  const store = (next: string) => {
    setValue(next);
    try {
      localStorage.setItem(key, next);
    } catch {
      // 저장소를 쓸 수 없으면 화면이 열려 있는 동안만 유지한다.
    }
  };
  return [value, store];
}
