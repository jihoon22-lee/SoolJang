import { hydrate, onlineManager, useQuery, useQueryClient } from "@tanstack/react-query";
import { Wine } from "lucide-react";
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import {
  ApiError,
  api,
  setReadOnlySnapshot,
  setUnauthorizedListener,
  type User,
} from "@/api/client";
import {
  ACCESS_KEY,
  accessMarker,
  notifyAccountChange,
  SNAPSHOT_KEY,
  savedSnapshot,
} from "@/api/offline";
import { clearPersistedQueryCache } from "@/api/queryClient";
import { clearAllDrafts } from "@/lib/drafts";
import { OfflineUnlock } from "./OfflineAccess";
import { Button, FieldLabel, Input } from "./ui/primitives";

interface AuthContextValue {
  user: User;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthGate");
  return ctx;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();

  const [online, setOnline] = useState(() => navigator.onLine);
  const [localLock, setLocalLock] = useState(() => accessMarker()?.startsWith("logout:") ?? false);
  const [snapshot, setSnapshot] = useState<{ user: User; expires: number } | null>(null);

  const reset = useCallback(
    (clearDisk = true) => {
      setReadOnlySnapshot(false);
      setSnapshot(null);
      void qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
      if (clearDisk) {
        clearPersistedQueryCache();
        clearAllDrafts();
      }
      qc.setQueryData(["auth", "me"], null);
    },
    [qc],
  );

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      const account = await api.me();
      const previous = qc.getQueryData<User>(["auth", "me"]);
      if (previous && previous.id !== account.id) {
        qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
        clearAllDrafts();
        clearPersistedQueryCache();
      }
      savedSnapshot(account.id);
      return account;
    },
    enabled: online && !localLock && !snapshot,
    retry: false,
    refetchOnWindowFocus: true,
    staleTime: 60000,
  });
  const isAuthExpired = meQuery.error instanceof ApiError && meQuery.error.status === 401;
  const setupQuery = useQuery({
    queryKey: ["auth", "setup"],
    queryFn: () => api.setupStatus(),
    enabled: online && isAuthExpired,
    retry: false,
  });

  useEffect(() => {
    if (isAuthExpired) {
      clearPersistedQueryCache();
      clearAllDrafts();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    }
  }, [isAuthExpired, qc]);

  useEffect(() => {
    setUnauthorizedListener(() => {
      reset();
      setLocalLock(true);
      notifyAccountChange("logout");
    });
    const onStorage = (e: StorageEvent) => {
      if (e.key === ACCESS_KEY) {
        reset(false);
        setLocalLock(true);
      } else if (snapshot && (e.key === SNAPSHOT_KEY || e.key === null)) {
        reset(false);
      }
    };
    const offline = () => {
      setOnline(false);
      onlineManager.setOnline(false);
    };
    const reconnect = () => {
      setOnline(true);
      if (snapshot) {
        reset(false);
        void qc.invalidateQueries({ queryKey: ["auth", "me"] });
      }
      onlineManager.setOnline(true);
    };
    window.addEventListener("storage", onStorage);
    window.addEventListener("online", reconnect);
    window.addEventListener("offline", offline);
    return () => {
      setUnauthorizedListener(null);
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("online", reconnect);
      window.removeEventListener("offline", offline);
    };
  }, [qc, reset, snapshot]);

  useEffect(() => {
    if (!snapshot) return;
    setReadOnlySnapshot(true);
    const expire = () => {
      if (Date.now() >= snapshot.expires) reset();
    };
    const timer = window.setTimeout(expire, Math.max(0, snapshot.expires - Date.now()));
    document.addEventListener("visibilitychange", expire);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", expire);
      setReadOnlySnapshot(false);
    };
  }, [snapshot, reset]);

  const logout = async () => {
    const server = online && !snapshot ? api.logout().catch(() => undefined) : undefined;
    reset();
    notifyAccountChange("logout");
    setLocalLock(true);
    await server;
  };

  const refreshUser = async () => {
    await qc.invalidateQueries({ queryKey: ["auth", "me"] });
  };

  if (meQuery.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg)]">
        <div className="flex flex-col items-center gap-3 text-[var(--ink-muted)]">
          <Wine className="h-8 w-8 animate-pulse text-[var(--accent)]" />
          <p className="text-sm">술장을 여는 중...</p>
        </div>
      </div>
    );
  }

  const signedIn = snapshot?.user ?? (!isAuthExpired && !localLock ? meQuery.data : null);
  if (signedIn) {
    return (
      <AuthContext.Provider key={signedIn.id} value={{ user: signedIn, logout, refreshUser }}>
        {snapshot && (
          <output className="block bg-[var(--warn-soft)] px-3 py-2 text-center text-xs">
            읽기용 사본 · {new Date(snapshot.expires - 24 * 60 * 60 * 1000).toLocaleString("ko-KR")}{" "}
            기준
          </output>
        )}
        {children}
      </AuthContext.Provider>
    );
  }
  if (!online) {
    return (
      <OfflineUnlock
        onUnlock={(next) => {
          onlineManager.setOnline(false);
          setReadOnlySnapshot(true);
          hydrate(qc, next.data);
          qc.setQueryData(["auth", "me"], next.user);
          setSnapshot({ user: next.user, expires: next.expires });
        }}
      />
    );
  }

  const needsSetup = setupQuery.data?.needs_setup ?? false;

  return (
    <LoginOrSetupCard
      needsSetup={needsSetup}
      onAuthenticated={(user) => {
        // 계정 전환·재로그인 시 이전 사용자의 캐시와 초안을 완전히 분리한다.
        void qc.cancelQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
        qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
        clearPersistedQueryCache();
        clearAllDrafts();
        notifyAccountChange("login");
        setLocalLock(false);
        qc.setQueryData(["auth", "me"], user);
      }}
    />
  );
}

function LoginOrSetupCard({
  needsSetup,
  onAuthenticated,
}: {
  needsSetup: boolean;
  onAuthenticated: (user: User) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = needsSetup
        ? await api.setup({ email, password, display_name: displayName || "술장 주인" })
        : await api.login({ email, password });
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "로그인에 실패했습니다");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--bg)] p-4">
      <div className="surface-card w-full max-w-md rounded-3xl p-7 sm:p-8">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
            <Wine className="h-6 w-6" />
          </div>
          <div>
            <h1 className="font-display text-2xl font-bold text-[var(--ink)]">술장</h1>
            <p className="text-xs text-[var(--ink-muted)]">
              {needsSetup ? "최초 관리자 계정을 설정합니다" : "내 주류 컬렉션에 로그인하세요"}
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {needsSetup && (
            <div>
              <FieldLabel htmlFor="auth-name">표시 이름</FieldLabel>
              <Input
                id="auth-name"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="예: 지훈"
                required
              />
            </div>
          )}
          <div>
            <FieldLabel htmlFor="auth-email">이메일</FieldLabel>
            <Input
              id="auth-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="owner@example.com"
              required
            />
          </div>
          <div>
            <FieldLabel htmlFor="auth-password" hint={needsSetup ? "10자 이상" : undefined}>
              비밀번호
            </FieldLabel>
            <Input
              id="auth-password"
              type="password"
              autoComplete={needsSetup ? "new-password" : "current-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={needsSetup ? 10 : 1}
              required
            />
          </div>

          {error && (
            <p
              role="alert"
              className="rounded-xl border border-[var(--danger)]/40 bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]"
            >
              {error}
            </p>
          )}

          <Button type="submit" variant="primary" size="lg" loading={submitting} className="w-full">
            {needsSetup ? "술장 시작하기" : "로그인"}
          </Button>
        </form>
      </div>
    </div>
  );
}
