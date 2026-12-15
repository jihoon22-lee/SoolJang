import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Wine } from "lucide-react";
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useContext,
  useEffect,
  useState,
} from "react";
import { ApiError, api, setUnauthorizedListener, type User } from "@/api/client";
import { clearPersistedQueryCache } from "@/api/queryClient";
import { clearAllDrafts } from "@/lib/drafts";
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

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => api.me(),
    retry: false,
    staleTime: 60_000,
  });

  const setupQuery = useQuery({
    queryKey: ["auth", "setup"],
    queryFn: () => api.setupStatus(),
    enabled: meQuery.isError,
    retry: false,
  });

  useEffect(() => {
    setUnauthorizedListener(() => {
      void qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
      clearPersistedQueryCache();
      clearAllDrafts();
      qc.setQueryData(["auth", "me"], null);
    });
    return () => setUnauthorizedListener(null);
  }, [qc]);

  const logout = async () => {
    await api.logout().catch(() => undefined);
    await qc.cancelQueries();
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    clearPersistedQueryCache();
    clearAllDrafts();
    qc.setQueryData(["auth", "me"], null);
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

  const isAuthExpired =
    meQuery.isError && meQuery.error instanceof ApiError && meQuery.error.status === 401;

  if (meQuery.data && !isAuthExpired) {
    return (
      <AuthContext.Provider value={{ user: meQuery.data, logout, refreshUser }}>
        {children}
      </AuthContext.Provider>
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
