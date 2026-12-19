import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button, Card } from "./ui/primitives";

const explanations = {
  startup: "서비스 시작에 실패했습니다. 실행 계정과 경로를 확인하세요.",
  verification: "복원 검증에 실패했습니다. 기존 백업을 보존하세요.",
  backup: "덤프 생성 또는 격리 복원에 실패했습니다.",
  retention: "백업은 완료했지만 오래된 백업 정리에 실패했습니다.",
  replication: "로컬 백업은 완료했지만 외부 복제에 실패했습니다.",
  success: "",
};

export function BackupStatusCard() {
  const query = useQuery({
    queryKey: ["backup", "status"],
    queryFn: () => api.backupStatus(),
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000,
    retry: false,
  });
  const status = query.isError || query.isPaused ? "unknown" : (query.data?.status ?? "unknown");
  const report = query.data?.report;
  const label = {
    unknown: "확인 필요",
    ok: "복원 검증 완료",
    stale: "25시간 이상 지연",
    failed: "최근 실행 실패",
  }[status];
  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-base font-bold">야간 백업</h2>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => void query.refetch()}
          loading={query.isFetching}
        >
          상태 새로고침
        </Button>
      </div>
      <output className="text-sm font-medium">{query.isLoading ? "상태 확인 중…" : label}</output>
      {status === "unknown" && !query.isLoading && (
        <p className="text-xs text-[var(--ink-muted)]">
          서버의 백업 상태를 확인할 수 없습니다. 연결과 상태 파일을 확인하세요.
        </p>
      )}
      {report && (
        <>
          {status === "failed" && <p className="text-sm">{explanations[report.result]}</p>}
          <dl className="space-y-1 text-xs tabular-nums">
            {(
              [
                ["최근 시도", report.attempted_at],
                ["마지막 백업", report.completed_at],
                ["파일 검증", report.verified_at],
                ["격리 DB 복원", report.restored_at],
              ] as const
            ).map(([name, value]) => (
              <div key={name} className="flex flex-wrap justify-between gap-1">
                <dt className="text-[var(--ink-muted)]">{name}</dt>
                <dd>
                  {value ? (
                    <time dateTime={value}>{new Date(value).toLocaleString("ko-KR")}</time>
                  ) : (
                    "기록 없음"
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </Card>
  );
}
