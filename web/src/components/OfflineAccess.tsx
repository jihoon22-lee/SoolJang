import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import type { User } from "@/api/client";
import { discardSnapshot, savedSnapshot, saveSnapshot, unlockSnapshot } from "@/api/offline";
import { Button, Card, FieldLabel, Input } from "./ui/primitives";

export function OfflineAccess({ user }: { user: User }) {
  const qc = useQueryClient();
  const [expiry, setExpiry] = useState(() => savedSnapshot(user.id)?.expires);
  const [phrase, setPhrase] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      setExpiry(await saveSnapshot(qc, user, phrase));
      setPhrase("");
      setMessage("읽기용 사본을 이 기기에 저장했습니다.");
    } catch {
      setMessage("사본을 저장하지 못했습니다. 네트워크와 브라우저 저장 공간을 확인하세요.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <Card className="space-y-3 p-4">
      <h2 className="font-display text-base font-bold">신뢰하는 기기에서 오프라인 읽기</h2>
      <p className="text-xs leading-relaxed text-[var(--ink-muted)]">
        홈, 셀러 첫 화면과 이미 조회한 기록을 암호화해 최대 24시간 보관합니다. 저장한 시점의
        사본이며 새로 저장할 때 갱신됩니다. 공용 기기에서는 사용하지 마세요.
      </p>
      {expiry && <p className="text-xs">{new Date(expiry).toLocaleString("ko-KR")}까지 유효</p>}
      <form onSubmit={save} className="space-y-2">
        <FieldLabel htmlFor="offline-key">이 기기 전용 암호 (10자 이상)</FieldLabel>
        <Input
          type="password"
          autoComplete="new-password"
          id="offline-key"
          value={phrase}
          onChange={(e) => setPhrase(e.target.value)}
          minLength={10}
          maxLength={128}
          required
        />
        <div className="flex flex-wrap gap-2">
          <Button
            type="submit"
            variant="secondary"
            loading={saving}
            disabled={!navigator.onLine || phrase.trim().length < 10}
          >
            {expiry ? "사본 갱신" : "읽기용 사본 저장"}
          </Button>
          {expiry && (
            <Button
              type="button"
              variant="ghost"
              disabled={saving}
              onClick={() => {
                discardSnapshot();
                setExpiry(undefined);
                setMessage("사본을 삭제했습니다.");
              }}
            >
              사본 삭제
            </Button>
          )}
        </div>
      </form>
      <output className="text-sm">{message}</output>
    </Card>
  );
}

export function OfflineUnlock({
  onUnlock,
}: {
  onUnlock: (next: Awaited<ReturnType<typeof unlockSnapshot>>) => void;
}) {
  const [phrase, setPhrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [saved, setSaved] = useState(() => savedSnapshot());
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(false);
    try {
      const snapshot = await unlockSnapshot(phrase);
      if (!navigator.onLine) onUnlock(snapshot);
    } catch {
      setSaved(savedSnapshot());
      setError(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="flex min-h-screen items-center justify-center bg-[var(--bg)] p-4">
      <Card className="w-full max-w-md space-y-4 p-6">
        <h1 className="font-display text-xl font-bold">오프라인 · 술장이 잠겨 있습니다</h1>
        {saved ? (
          <form onSubmit={submit} className="space-y-3">
            <FieldLabel htmlFor="unlock-snapshot">이 기기 전용 암호</FieldLabel>
            <Input
              id="unlock-snapshot"
              type="password"
              required
              value={phrase}
              autoComplete="off"
              onChange={(e) => setPhrase(e.target.value)}
            />
            {error && <p role="alert">암호가 맞지 않거나 사본이 손상되었습니다.</p>}
            <Button type="submit" loading={busy} disabled={!phrase}>
              저장한 사본 열기
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                discardSnapshot();
                setSaved(null);
                setPhrase("");
              }}
            >
              사본 삭제
            </Button>
          </form>
        ) : (
          <p className="text-sm">
            이 기기에 유효한 사본이 없습니다. 인터넷에 연결하면 다시 로그인할 수 있습니다.
          </p>
        )}
      </Card>
    </main>
  );
}
