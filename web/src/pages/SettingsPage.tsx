import * as Tabs from "@radix-ui/react-tabs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  GitMerge,
  KeyRound,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError, api, type ImportAnalysis, type ProviderStatus } from "@/api/client";
import { useAuth } from "@/components/AuthGate";
import {
  Badge,
  Button,
  Card,
  FieldLabel,
  Input,
  QueryErrorState,
  SelectField,
  Skeleton,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { type ThemePreference, useTheme } from "@/lib/theme";

export function SettingsPage() {
  const [searchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const initialTab =
    tabParam === "appearance" || tabParam === "master" || tabParam === "maintenance"
      ? tabParam
      : "ai";
  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold">설정 · 데이터 관리</h1>
        <p className="text-xs text-[var(--ink-muted)]">
          AI 제공자(OpenAI·Gemini·Claude·Claude Extra), 테마, 마스터 데이터, 백업·복구를 관리합니다
        </p>
      </div>

      <Tabs.Root defaultValue={initialTab} className="space-y-5">
        <Tabs.List className="flex flex-wrap gap-1 border-b border-[var(--border)]">
          {[
            { value: "ai", label: "AI · 검색 키" },
            { value: "appearance", label: "화면 · 계정" },
            { value: "master", label: "주종 · 보관위치 · 태그 · 구매처" },
            { value: "maintenance", label: "품질 · 휴지통 · CSV" },
          ].map((tab) => (
            <Tabs.Trigger
              key={tab.value}
              value={tab.value}
              className="border-b-2 border-transparent px-4 py-2.5 text-sm font-medium text-[var(--ink-muted)] data-[state=active]:border-[var(--accent)] data-[state=active]:text-[var(--accent)]"
            >
              {tab.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>

        <Tabs.Content value="ai">
          <AiSettingsTab />
        </Tabs.Content>
        <Tabs.Content value="appearance">
          <AppearanceAndAccountTab />
        </Tabs.Content>
        <Tabs.Content value="master">
          <MasterDataTab />
        </Tabs.Content>
        <Tabs.Content value="maintenance">
          <MaintenanceTab />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );
}

function AiSettingsTab() {
  const settingsQuery = useQuery({
    queryKey: ["ai", "settings"],
    queryFn: () => api.aiSettings(),
  });

  if (settingsQuery.isError) {
    return (
      <QueryErrorState
        title="AI 설정을 불러오지 못했습니다"
        error={settingsQuery.error}
        onRetry={() => void settingsQuery.refetch()}
      />
    );
  }

  if (settingsQuery.isLoading) {
    return <Skeleton className="h-64" />;
  }

  const data = settingsQuery.data;
  const aiProviders = data?.providers.filter((p) => p.kind === "ai") ?? [];
  const searchProviders = data?.providers.filter((p) => p.kind === "search") ?? [];

  return (
    <div className="space-y-6">
      <Card className="flex flex-wrap items-center justify-between gap-2 border-[var(--accent)]/40 bg-[var(--accent-soft)] p-4">
        <div className="flex items-center gap-2 text-sm">
          <Sparkles className="h-4 w-4 text-[var(--accent)]" />
          <span>
            현재 활성 AI:{" "}
            <strong>
              {data?.active_ai_provider
                ? `${data.active_ai_provider} (${data.active_ai_model})`
                : "미설정"}
            </strong>
          </span>
        </div>
        <span className="text-xs text-[var(--ink-muted)]">
          호스트 환경 변수 키 자동 감지 + 사용자 암호화 키 덮어쓰기 지원
        </span>
      </Card>

      <div className="space-y-3">
        <h2 className="font-display text-lg font-bold">AI 제공자</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {aiProviders.map((item) => (
            <ProviderCard key={item.provider} status={item} />
          ))}
        </div>
      </div>

      <div className="space-y-3">
        <h2 className="font-display text-lg font-bold">경량 외부 검색 키 (선택)</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {searchProviders.map((item) => (
            <ProviderCard key={item.provider} status={item} />
          ))}
        </div>
      </div>
    </div>
  );
}

function ProviderCard({ status }: { status: ProviderStatus }) {
  const qc = useQueryClient();
  const toast = useToast();
  const isNaver = status.provider === "naver_hub" || status.provider === "naver_legacy";

  const [apiKey, setApiKey] = useState("");
  const [extraSecret, setExtraSecret] = useState("");
  const [model, setModel] = useState(status.model ?? status.recommended_models?.[0] ?? "");
  const [liveModels, setLiveModels] = useState<string[] | null>(null);
  const [customMode, setCustomMode] = useState(false);
  const [pendingAction, setPendingAction] = useState<"save" | "default" | "clear" | null>(null);

  useEffect(() => {
    setModel(status.model ?? status.recommended_models?.[0] ?? "");
  }, [status.model, status.recommended_models]);

  const modelOptions = Array.from(
    new Set([
      ...(liveModels ?? status.recommended_models ?? []),
      ...(model.trim() ? [model.trim()] : []),
    ]),
  );

  const saveMutation = useMutation({
    mutationFn: (override?: {
      is_default?: boolean;
      clear_stored_key?: boolean;
      action?: "save" | "default" | "clear";
    }) => {
      setPendingAction(override?.action ?? "save");
      return api.upsertAiSetting(status.provider, {
        api_key: override?.clear_stored_key ? null : apiKey.trim() || null,
        extra_secret: override?.clear_stored_key
          ? null
          : isNaver
            ? extraSecret.trim() || null
            : null,
        model: status.kind === "ai" ? model.trim() || null : null,
        is_default: override?.is_default ?? null,
        clear_stored_key: override?.clear_stored_key ?? false,
      });
    },
    onSuccess: (_res, vars) => {
      setApiKey("");
      setExtraSecret("");
      qc.invalidateQueries({ queryKey: ["ai", "settings"] });
      toast.success(
        vars?.clear_stored_key
          ? `${status.label} DB 저장 키를 삭제했습니다 (환경 변수 키 사용)`
          : `${status.label} 설정을 저장했습니다`,
      );
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "저장 실패"),
    onSettled: () => setPendingAction(null),
  });

  const modelsMutation = useMutation({
    mutationFn: () => api.listAiModels(status.provider),
    onSuccess: (res) => {
      setLiveModels(res.models ?? []);
      if (res.fetched_live) {
        toast.success(res.detail ?? `${res.models?.length ?? 0}개 모델을 불러왔습니다`);
      } else {
        toast.error(res.detail ?? "실시간 모델 목록 조회 실패 (기본 추천 목록 표시)");
      }
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "모델 목록 조회 실패"),
  });

  const testMutation = useMutation({
    mutationFn: () =>
      api.testAiSetting(status.provider, status.kind === "ai" ? model.trim() || null : null),
    onSuccess: (res) => {
      if (res.ok) toast.success(res.detail);
      else toast.error(res.detail);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "테스트 실패"),
  });

  return (
    <Card className="space-y-3 p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-[var(--accent)]" />
            <h3 className="font-semibold">{status.label}</h3>
          </div>
          <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
            {status.source === "db"
              ? `DB 암호화 저장됨 (끝자리 ${status.api_key_hint ?? "****"})`
              : status.source === "env"
                ? `서버 환경 변수 주입됨 (끝자리 ${status.api_key_hint ?? "****"})`
                : "키 미설정"}
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {status.is_default && <Badge tone="accent">기본</Badge>}
          <Badge
            tone={status.decryption_error ? "danger" : status.configured ? "success" : "default"}
          >
            {status.decryption_error ? "복호화 오류" : status.configured ? "연결 가능" : "미설정"}
          </Badge>
        </div>
      </div>

      {status.decryption_error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-[var(--danger)]/40 bg-[var(--danger-soft)] p-2.5 text-xs text-[var(--danger)]"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            암호화 키 불일치로 DB에 저장된 키를 복호화하지 못했습니다. 새 API 키를 입력해 덮어쓰거나
            서버의 <code className="font-mono">SOOLJANG_PREVIOUS_SECRET_KEYS</code> 설정을
            확인하세요.
          </p>
        </div>
      )}

      {status.kind === "ai" && (
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <FieldLabel htmlFor={`model-${status.provider}`}>모델</FieldLabel>
            <div className="flex items-center gap-2">
              {status.configured && (
                <button
                  type="button"
                  disabled={modelsMutation.isPending}
                  onClick={() => modelsMutation.mutate()}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline disabled:opacity-50"
                >
                  <RefreshCw
                    className={`h-3 w-3 ${modelsMutation.isPending ? "animate-spin" : ""}`}
                  />
                  최신 목록 조회
                </button>
              )}
              <button
                type="button"
                onClick={() => setCustomMode((prev) => !prev)}
                className="text-[11px] text-[var(--ink-muted)] hover:text-[var(--ink)] hover:underline"
              >
                {customMode ? "목록에서 선택" : "직접 입력"}
              </button>
            </div>
          </div>
          {customMode ? (
            <Input
              id={`model-${status.provider}`}
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="예: gpt-6.2-sol, gemini-4-hydrogen, claude-sonnet-5-5"
            />
          ) : (
            <SelectField
              id={`model-${status.provider}`}
              value={model}
              onChange={(e) => setModel(e.target.value)}
            >
              {modelOptions.map((m) => (
                <option key={m} value={m}>
                  {m}
                  {m === status.model &&
                  !(status.recommended_models ?? []).includes(m) &&
                  !liveModels
                    ? " (현재 설정)"
                    : ""}
                </option>
              ))}
            </SelectField>
          )}
        </div>
      )}

      <div>
        <FieldLabel htmlFor={`key-${status.provider}`}>
          {isNaver ? "Client ID (새 값 입력 시 교체)" : "API 키 (새 값 입력 시 암호화 저장)"}
        </FieldLabel>
        <Input
          id={`key-${status.provider}`}
          type="password"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder="비워 두면 기존 키 유지"
        />
      </div>

      {isNaver && (
        <div>
          <FieldLabel htmlFor={`sec-${status.provider}`}>Client Secret</FieldLabel>
          <Input
            id={`sec-${status.provider}`}
            type="password"
            value={extraSecret}
            onChange={(e) => setExtraSecret(e.target.value)}
            placeholder="비워 두면 기존 시크릿 유지"
          />
        </div>
      )}

      <div className="flex flex-wrap gap-2 pt-1">
        <Button
          size="sm"
          variant="primary"
          disabled={saveMutation.isPending}
          loading={saveMutation.isPending && pendingAction === "save"}
          onClick={() => saveMutation.mutate({ action: "save" })}
        >
          저장
        </Button>
        {status.kind === "ai" && status.configured && !status.is_default && (
          <Button
            size="sm"
            variant="secondary"
            disabled={saveMutation.isPending}
            loading={saveMutation.isPending && pendingAction === "default"}
            onClick={() => saveMutation.mutate({ is_default: true, action: "default" })}
          >
            기본 AI로 지정
          </Button>
        )}
        <Button
          size="sm"
          variant="secondary"
          disabled={!status.configured}
          loading={testMutation.isPending}
          onClick={() => testMutation.mutate()}
        >
          연결 테스트
        </Button>
        {status.source === "db" && (
          <Button
            size="sm"
            variant="ghost"
            disabled={saveMutation.isPending}
            loading={saveMutation.isPending && pendingAction === "clear"}
            onClick={() => saveMutation.mutate({ clear_stored_key: true, action: "clear" })}
          >
            DB 키 삭제 (env 사용)
          </Button>
        )}
      </div>
    </Card>
  );
}

function AppearanceAndAccountTab() {
  const { user, refreshUser } = useAuth();
  const { preference, setPreference } = useTheme();
  const toast = useToast();

  const [displayName, setDisplayName] = useState(user.display_name);
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
  });

  const profileMutation = useMutation({
    mutationFn: () => api.updateProfile(displayName),
    onSuccess: async () => {
      await refreshUser();
      toast.success("표시 이름을 변경했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "변경 실패"),
  });

  const pwMutation = useMutation({
    mutationFn: () => api.changePassword(currentPw, newPw),
    onSuccess: () => {
      setCurrentPw("");
      setNewPw("");
      toast.success("비밀번호를 변경하고 다른 기기 세션을 모두 종료했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "비밀번호 변경 실패"),
  });

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">테마 · 화면 스타일</h2>
        <div className="grid grid-cols-3 gap-2">
          {(
            [
              { id: "system", label: "시스템 자동" },
              { id: "dark", label: "Cellar Dark" },
              { id: "light", label: "Tasting Light" },
            ] as { id: ThemePreference; label: string }[]
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setPreference(opt.id)}
              className={`rounded-xl border px-3 py-2.5 text-xs font-semibold ${
                preference === opt.id
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] bg-[var(--surface-raised)] text-[var(--ink-muted)]"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="border-t border-[var(--border)] pt-3">
          <h3 className="mb-2 text-xs font-semibold text-[var(--ink-muted)]">시스템 상태</h3>
          {healthQuery.data && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge tone={healthQuery.data.status === "ok" ? "success" : "danger"}>
                <CheckCircle2 className="h-3 w-3" /> {healthQuery.data.status.toUpperCase()}
              </Badge>
              <span>버전 v{healthQuery.data.version}</span>
              <span>스키마 {healthQuery.data.migration_revision ?? "미확인"}</span>
            </div>
          )}
        </div>
      </Card>

      <Card className="space-y-4 p-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            profileMutation.mutate();
          }}
          className="space-y-2.5"
        >
          <h2 className="font-display text-base font-bold">내 계정 ({user.email})</h2>
          <div>
            <FieldLabel htmlFor="prof-name">표시 이름</FieldLabel>
            <Input
              id="prof-name"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
            />
          </div>
          <Button type="submit" size="sm" variant="secondary" loading={profileMutation.isPending}>
            이름 저장
          </Button>
        </form>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            pwMutation.mutate();
          }}
          className="space-y-2.5 border-t border-[var(--border)] pt-3"
        >
          <h3 className="text-xs font-semibold text-[var(--ink-muted)]">비밀번호 변경</h3>
          <div>
            <FieldLabel htmlFor="pw-current">현재 비밀번호</FieldLabel>
            <Input
              id="pw-current"
              type="password"
              value={currentPw}
              onChange={(e) => setCurrentPw(e.target.value)}
              placeholder="현재 비밀번호"
              required
            />
          </div>
          <div>
            <FieldLabel htmlFor="pw-new">새 비밀번호</FieldLabel>
            <Input
              id="pw-new"
              type="password"
              value={newPw}
              onChange={(e) => setNewPw(e.target.value)}
              placeholder="새 비밀번호 (10자 이상)"
              minLength={10}
              required
            />
          </div>
          <Button type="submit" size="sm" variant="primary" loading={pwMutation.isPending}>
            비밀번호 변경
          </Button>
        </form>
      </Card>
    </div>
  );
}

function MasterDataTab() {
  const qc = useQueryClient();
  const toast = useToast();

  const [newLoc, setNewLoc] = useState("");
  const [newTag, setNewTag] = useState("");
  const [newCat, setNewCat] = useState("");
  const [newVendor, setNewVendor] = useState("");

  const locationsQuery = useQuery({
    queryKey: ["storage-locations"],
    queryFn: () => api.listStorageLocations(),
  });
  const tagsQuery = useQuery({ queryKey: ["tags"], queryFn: () => api.listTags() });
  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: () => api.listCategories() });
  const vendorsQuery = useQuery({ queryKey: ["vendors"], queryFn: () => api.listVendors() });

  const addLoc = useMutation({
    mutationFn: () => api.createStorageLocation({ name: newLoc.trim(), kind: "cabinet" }),
    onSuccess: () => {
      setNewLoc("");
      qc.invalidateQueries({ queryKey: ["storage-locations"] });
      toast.success("보관 위치를 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  const delLoc = useMutation({
    mutationFn: (id: string) => api.deleteStorageLocation(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["storage-locations"] }),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "보관 위치 삭제 실패"),
  });

  const addTag = useMutation({
    mutationFn: () => api.createTag({ name: newTag.trim() }),
    onSuccess: () => {
      setNewTag("");
      qc.invalidateQueries({ queryKey: ["tags"] });
      toast.success("태그를 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  const delTag = useMutation({
    mutationFn: (id: string) => api.deleteTag(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tags"] }),
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "태그 삭제 실패"),
  });

  const addCat = useMutation({
    mutationFn: () => api.createCategory({ name: newCat.trim(), sort_order: 0 }),
    onSuccess: () => {
      setNewCat("");
      qc.invalidateQueries({ queryKey: ["categories"] });
      toast.success("주종을 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  const addVendor = useMutation({
    mutationFn: () => api.createVendor({ name: newVendor.trim(), kind: "other" }),
    onSuccess: () => {
      setNewVendor("");
      qc.invalidateQueries({ queryKey: ["vendors"] });
      toast.success("구매처를 추가했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "추가 실패"),
  });

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">보관 위치</h2>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (newLoc.trim()) addLoc.mutate();
          }}
          className="flex gap-2"
        >
          <Input
            value={newLoc}
            onChange={(e) => setNewLoc(e.target.value)}
            placeholder="예: 거실 장식장, 와인셀러"
          />
          <Button type="submit" size="md" variant="primary" loading={addLoc.isPending}>
            추가
          </Button>
        </form>
        <div className="space-y-1.5">
          {locationsQuery.data?.map((loc) => (
            <div
              key={loc.id}
              className="flex items-center justify-between rounded-xl bg-[var(--surface-raised)] px-3 py-2 text-xs"
            >
              <span>
                {loc.name} <span className="text-[var(--ink-muted)]">({loc.in_stock_count}병)</span>
              </span>
              <button
                type="button"
                aria-label={`${loc.name} 삭제`}
                onClick={() => delLoc.mutate(loc.id)}
                className="text-[var(--ink-muted)] hover:text-[var(--danger)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </Card>

      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">사용자 태그</h2>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (newTag.trim()) addTag.mutate();
          }}
          className="flex gap-2"
        >
          <Input
            value={newTag}
            onChange={(e) => setNewTag(e.target.value)}
            placeholder="예: 피트, 데일리, 기념일"
          />
          <Button type="submit" size="md" variant="primary" loading={addTag.isPending}>
            추가
          </Button>
        </form>
        <div className="flex flex-wrap gap-1.5">
          {tagsQuery.data?.map((tag) => (
            <Badge key={tag.id} tone="accent" className="gap-1.5 py-1">
              #{tag.name} ({tag.product_count})
              <button
                type="button"
                aria-label={`${tag.name} 삭제`}
                onClick={() => delTag.mutate(tag.id)}
                className="hover:text-[var(--danger)]"
              >
                ×
              </button>
            </Badge>
          ))}
        </div>
      </Card>

      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">주종 계층</h2>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (newCat.trim()) addCat.mutate();
          }}
          className="flex gap-2"
        >
          <Input
            value={newCat}
            onChange={(e) => setNewCat(e.target.value)}
            placeholder="최상위 주종 이름"
          />
          <Button type="submit" size="md" variant="primary" loading={addCat.isPending}>
            추가
          </Button>
        </form>
        <div className="max-h-48 space-y-1 overflow-y-auto text-xs">
          {catsQuery.data?.items.map((c) => (
            <div key={c.id} className="flex justify-between py-1">
              <span>{c.path.join(" › ")}</span>
              <span className="tabular-nums text-[var(--ink-muted)]">{c.product_count}종</span>
            </div>
          ))}
        </div>
      </Card>

      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">구매처</h2>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (newVendor.trim()) addVendor.mutate();
          }}
          className="flex gap-2"
        >
          <Input
            value={newVendor}
            onChange={(e) => setNewVendor(e.target.value)}
            placeholder="새 구매처 이름"
          />
          <Button type="submit" size="md" variant="primary" loading={addVendor.isPending}>
            추가
          </Button>
        </form>
        <div className="max-h-48 space-y-1 overflow-y-auto text-xs">
          {vendorsQuery.data?.map((v) => (
            <div key={v.id} className="flex justify-between py-1">
              <span>{v.name}</span>
              <span className="tabular-nums text-[var(--ink-muted)]">{v.purchase_count}건</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

function MaintenanceTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [csvPreview, setCsvPreview] = useState<ImportAnalysis | null>(null);
  const [activeQualitySection, setActiveQualitySection] = useState<
    "missing_category" | "missing_price" | "missing_vendor" | "duplicate_vendors" | null
  >(null);

  const qualityQuery = useQuery({
    queryKey: ["quality"],
    queryFn: () => api.qualityReport(),
  });

  const deletedTastingsQuery = useQuery({
    queryKey: ["tastings", "deleted"],
    queryFn: () => api.listDeletedTastings(),
  });

  const restoreMutation = useMutation({
    mutationFn: (id: string) => api.restoreTasting(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tastings"] });
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      toast.success("시음 기록을 복구했습니다");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "복구 실패"),
  });

  const mergeVendorMutation = useMutation({
    mutationFn: ({ sourceId, targetId }: { sourceId: string; targetId: string }) =>
      api.mergeVendor(sourceId, targetId),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["quality"] });
      qc.invalidateQueries({ queryKey: ["vendors"] });
      qc.invalidateQueries({ queryKey: ["purchases"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      toast.success(`중복 구매처를 병합했습니다 (구매 ${res.moved_purchases}건 이동)`);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : "구매처 병합 실패"),
  });

  const analyzeMutation = useMutation({
    mutationFn: async () => {
      if (!csvFile) throw new Error("CSV 파일을 선택하세요");
      return api.analyzeLegacyCsv(csvFile);
    },
    onSuccess: (res) => {
      setCsvPreview(res);
      toast.success(
        `사전 분석 완료: 제품 ${res.totals.products}종, 구매 ${res.totals.purchases}건, 병 ${res.totals.bottles}개`,
      );
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : String(err)),
  });

  const importMutation = useMutation({
    mutationFn: async () => {
      if (!csvFile) throw new Error("CSV 파일을 선택하세요");
      return api.commitLegacyCsv(csvFile);
    },
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["purchases"] });
      qc.invalidateQueries({ queryKey: ["bottles"] });
      qc.invalidateQueries({ queryKey: ["vendors"] });
      qc.invalidateQueries({ queryKey: ["categories"] });
      qc.invalidateQueries({ queryKey: ["tags"] });
      qc.invalidateQueries({ queryKey: ["quality"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      toast.success(
        `임포트 완료: 제품 ${res.products_created}건, 구매 ${res.purchases_created}건, 병 ${res.bottles_created}개`,
      );
      setCsvFile(null);
      setCsvPreview(null);
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.detail : String(err)),
  });

  const q = qualityQuery.data;

  return (
    <div className="space-y-4">
      <Card className="space-y-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-display text-base font-bold">데이터 품질 점검 · 빠른 정리</h2>
          <span className="text-[11px] text-[var(--ink-muted)]">항목 카드를 눌러 바로 수정</span>
        </div>
        {qualityQuery.isError ? (
          <QueryErrorState
            title="데이터 품질 보고서를 불러오지 못했습니다"
            error={qualityQuery.error}
            onRetry={() => void qualityQuery.refetch()}
          />
        ) : q ? (
          <>
            <div className="grid grid-cols-2 gap-3 text-center sm:grid-cols-4">
              {(
                [
                  {
                    key: "missing_category",
                    label: "주종 미지정",
                    count: `${q.missing_category.length}건`,
                  },
                  {
                    key: "missing_price",
                    label: "가격 미기록",
                    count: `${q.missing_price.length}건`,
                  },
                  {
                    key: "missing_vendor",
                    label: "구매처 미지정",
                    count: `${q.missing_vendor.length}건`,
                  },
                  {
                    key: "duplicate_vendors",
                    label: "중복 구매처 후보",
                    count: `${q.duplicate_vendors.length}그룹`,
                  },
                ] as const
              ).map((tile) => (
                <button
                  key={tile.key}
                  type="button"
                  onClick={() =>
                    setActiveQualitySection((prev) => (prev === tile.key ? null : tile.key))
                  }
                  className={`rounded-xl border p-3 text-center transition-colors ${
                    activeQualitySection === tile.key
                      ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                      : "border-transparent bg-[var(--surface-raised)] hover:border-[var(--border-strong)]"
                  }`}
                >
                  <p className="text-xs text-[var(--ink-muted)]">{tile.label}</p>
                  <p className="tabular-nums text-lg font-bold">{tile.count}</p>
                </button>
              ))}
            </div>

            {activeQualitySection && activeQualitySection !== "duplicate_vendors" && (
              <div className="max-h-56 space-y-1.5 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/40 p-3 text-xs">
                {q[activeQualitySection].length === 0 ? (
                  <p className="text-[var(--ink-muted)]">정리할 항목이 없습니다.</p>
                ) : (
                  q[activeQualitySection].slice(0, 30).map((item) => {
                    const targetId = item.product_id ?? item.id;
                    return (
                      <div
                        key={item.id}
                        className="flex items-center justify-between gap-2 rounded-lg bg-[var(--surface)] px-2.5 py-1.5"
                      >
                        <span className="truncate font-medium">{item.label}</span>
                        <Link
                          to={`/cellar/${targetId}`}
                          className="shrink-0 font-semibold text-[var(--accent)] hover:underline"
                        >
                          상세 수정 →
                        </Link>
                      </div>
                    );
                  })
                )}
              </div>
            )}

            {activeQualitySection === "duplicate_vendors" && (
              <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/40 p-3 text-xs">
                {q.duplicate_vendors.length === 0 ? (
                  <p className="text-[var(--ink-muted)]">중복 구매처 후보가 없습니다.</p>
                ) : (
                  q.duplicate_vendors.map((group) => {
                    const primary = group.vendors[0];
                    const others = group.vendors.slice(1);
                    return (
                      <div
                        key={group.normalized_name}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[var(--surface)] px-3 py-2"
                      >
                        <div>
                          <p className="font-semibold">
                            기준: {primary?.name ?? group.normalized_name}
                          </p>
                          <p className="text-[11px] text-[var(--ink-muted)]">
                            중복 후보: {others.map((v) => v.name).join(", ")}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {primary?.id &&
                            others.map((dup) =>
                              dup.id ? (
                                <Button
                                  key={dup.id}
                                  size="sm"
                                  variant="secondary"
                                  loading={mergeVendorMutation.isPending}
                                  onClick={() =>
                                    mergeVendorMutation.mutate({
                                      sourceId: dup.id ?? "",
                                      targetId: primary.id ?? "",
                                    })
                                  }
                                >
                                  <GitMerge className="h-3.5 w-3.5" />
                                  {dup.name} 병합
                                </Button>
                              ) : null,
                            )}
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </>
        ) : (
          <Skeleton className="h-20" />
        )}
      </Card>

      <Card className="space-y-3 p-4">
        <div>
          <h2 className="font-display text-base font-bold">컬렉션 전체 내보내기</h2>
          <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
            보유 제품·구매·병·시음·위시리스트 전체 데이터를 JSON 또는 엑셀 호환 CSV로 백업합니다.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={api.exportCollectionUrl("json")}
            download
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] px-3.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--accent)]"
          >
            <Download className="h-3.5 w-3.5 text-[var(--accent)]" />
            전체 JSON 백업
          </a>
          <a
            href={api.exportCollectionUrl("csv")}
            download
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] px-3.5 text-xs font-medium text-[var(--ink)] hover:border-[var(--accent)]"
          >
            <Download className="h-3.5 w-3.5 text-[var(--accent)]" />
            엑셀 호환 CSV 내보내기
          </a>
        </div>
      </Card>

      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">최근 30일 삭제 시음 휴지통</h2>
        {(deletedTastingsQuery.data?.length ?? 0) === 0 ? (
          <p className="text-xs text-[var(--ink-muted)]">복구 가능한 삭제 시음 기록이 없습니다.</p>
        ) : (
          <div className="space-y-2">
            {deletedTastingsQuery.data?.map((t) => (
              <div
                key={t.id}
                className="flex items-center justify-between rounded-xl bg-[var(--surface-raised)] px-3 py-2 text-xs"
              >
                <span>
                  <strong>{t.product_name}</strong> ({t.tasted_on})
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={restoreMutation.isPending}
                  onClick={() => restoreMutation.mutate(t.id)}
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  복구
                </Button>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card className="space-y-3 p-4">
        <h2 className="font-display text-base font-bold">레거시 엑셀 CSV 일괄 가져오기</h2>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] px-3 py-2 text-xs">
            <Upload className="h-4 w-4 text-[var(--accent)]" />
            {csvFile ? csvFile.name : "CSV 파일 선택 (CP949/UTF-8)"}
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                setCsvFile(e.target.files?.[0] ?? null);
                setCsvPreview(null);
              }}
            />
          </label>
          <Button
            size="sm"
            variant="secondary"
            disabled={!csvFile}
            loading={analyzeMutation.isPending}
            onClick={() => analyzeMutation.mutate()}
          >
            미리보기 분석
          </Button>
          <Button
            size="sm"
            variant="primary"
            disabled={!csvFile}
            loading={importMutation.isPending}
            onClick={() => importMutation.mutate()}
          >
            가져오기 실행
          </Button>
        </div>
        {csvPreview && (
          <div className="space-y-1.5 rounded-xl border border-[var(--accent)]/35 bg-[var(--accent-soft)]/50 p-3 text-xs">
            <p className="font-semibold text-[var(--accent)]">사전 분석 결과</p>
            <p className="tabular-nums">
              원본 {csvPreview.totals.source_rows}행 → 제품 {csvPreview.totals.products}종 · 구매{" "}
              {csvPreview.totals.purchases}건 · 병 {csvPreview.totals.bottles}개
            </p>
            {(csvPreview.review.failing_rows?.length ?? 0) > 0 && (
              <p className="text-[var(--danger)]">
                적재 실패 예상 행: {csvPreview.review.failing_rows?.join(", ")}
              </p>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}
