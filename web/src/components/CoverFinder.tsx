import {
  type Mutation,
  type MutationState,
  useMutation,
  useMutationState,
  useQueryClient,
} from "@tanstack/react-query";
import { ExternalLink, ImageDown } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link } from "react-router";
import { ApiError, api, type CoverCandidate, type CoverSearch, type Schemas } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import { Badge, type BadgeTone, Button, FieldLabel, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { safeHttpUrl } from "@/format";
import { cn } from "@/lib/cn";
import { useRefreshPhotos } from "@/lib/photos";

type Search = MutationState<CoverSearch, Error, string>;
const SEARCHES = ["cover-search"];

const HINT: Record<CoverCandidate["hint"], { label: string; tone: BadgeTone }> = {
  same: { label: "같은 술로 보임", tone: "success" },
  unsure: { label: "확실하지 않음", tone: "warn" },
  unchecked: { label: "비교하지 않음", tone: "default" },
  other: { label: "다른 술로 보임", tone: "default" },
};

function reasonOf(error: unknown) {
  return error instanceof ApiError
    ? error.detail
    : "결과를 확인하지 못했습니다. 연결을 확인하고 다시 해 주세요.";
}

function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-[var(--accent)] border-t-transparent"
    />
  );
}

/**
 * 제품 id로 대표 이미지를 찾는다.
 *
 * 찾는 데 20초쯤 걸린다. 진행과 결과를 화면이 아닌 공용 캐시에 두어, 다른 화면에 다녀오거나 등록
 * 창에서 시작해도 술 상세에서 이어 볼 수 있다.
 */
export function useCoverSearch() {
  const toast = useToast();
  const refresh = useRefreshPhotos();
  return useMutation({
    mutationKey: SEARCHES,
    gcTime: Number.POSITIVE_INFINITY,
    mutationFn: (productId: string) => api.findCover(productId),
    onSuccess: (result) => {
      if (result.status === "applied") toast.success("대표 이미지를 넣었습니다");
    },
    // 응답을 못 받았어도 서버가 이미 넣었을 수 있다.
    onSettled: () => void refresh(),
  });
}

/** 찾기 단추와 진행 상황. 확실한 이미지가 없으면 고르는 창을 연다. */
export function CoverFinder({ productId, hasCover }: { productId: string; hasCover: boolean }) {
  const cache = useQueryClient().getMutationCache();
  const start = useCoverSearch();
  const filters = {
    mutationKey: SEARCHES,
    predicate: (mutation: Mutation) => mutation.state.variables === productId,
  };
  const search = useMutationState<Search>({ filters }).at(-1);
  const [pasting, setPasting] = useState(false);
  const found = search?.data?.status === "applied" ? undefined : search?.data;

  function close() {
    setPasting(false);
    for (const mutation of cache.findAll(filters)) cache.remove(mutation);
  }

  if (search?.status === "pending")
    return (
      <output className="flex items-center gap-2.5 rounded-xl bg-[var(--surface-raised)] p-3 text-xs">
        <Spinner />
        인터넷에서 찾아 같은 술인지 비교하고 있습니다. 20초쯤 걸립니다.
      </output>
    );
  return (
    <>
      {search?.status === "error" ? (
        <div role="alert" className="space-y-2 rounded-xl bg-[var(--warn-soft)] p-3 text-xs">
          <p className="font-semibold">대표 이미지를 찾지 못했습니다</p>
          <p>{reasonOf(search.error)}</p>
          <div className="flex flex-wrap gap-2">
            {search.error instanceof ApiError &&
            search.error.type.endsWith("image-search-not-ready") ? (
              <Link
                to="/settings"
                className="inline-flex min-h-11 items-center font-semibold text-[var(--accent)] underline underline-offset-2"
              >
                설정 열기
              </Link>
            ) : (
              <Button size="sm" onClick={() => start.mutate(productId)}>
                다시 찾기
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => setPasting(true)}>
              주소로 넣기
            </Button>
          </div>
        </div>
      ) : (
        !hasCover && (
          <div className="space-y-1.5">
            <Button className="w-full" onClick={() => start.mutate(productId)}>
              <ImageDown className="h-4 w-4 text-[var(--accent)]" />
              대표 이미지 찾기
            </Button>
            <p className="text-xs text-[var(--ink-muted)]">
              이름·주종·빈티지를 Exa와 설정한 AI로 보내 찾습니다.
            </p>
          </div>
        )
      )}
      {(found || pasting) && <CoverPicker productId={productId} found={found} onClose={close} />}
    </>
  );
}

function CoverPicker({
  productId,
  found,
  onClose,
}: {
  productId: string;
  found: CoverSearch | undefined;
  onClose: () => void;
}) {
  const toast = useToast();
  const refresh = useRefreshPhotos();
  const [address, setAddress] = useState("");
  const choose = useMutation({
    mutationFn: (choice: Schemas["CoverChoice"]) => api.chooseCover(productId, choice),
    onSuccess: async () => {
      toast.success("대표 이미지를 넣었습니다");
      onClose();
      await refresh();
    },
  });
  const candidates = found?.candidates ?? [];
  const likely = candidates.filter((item) => item.hint !== "other");
  const others = candidates.filter((item) => item.hint === "other");
  const grid = (items: CoverCandidate[]) => (
    <CandidateGrid
      items={items}
      choosing={choose.isPending ? choose.variables.image_url : null}
      onChoose={({ image_url, page_url, title, original_sha256 }) =>
        choose.mutate({ image_url, page_url, title: title || null, original_sha256 })
      }
    />
  );

  function paste(event: FormEvent) {
    event.preventDefault();
    choose.mutate({ image_url: address });
  }

  return (
    <Drawer
      open
      onOpenChange={(open) => !open && onClose()}
      title={
        likely.length
          ? "대표 이미지 고르기"
          : found
            ? "맞는 이미지를 찾지 못했습니다"
            : "이미지 주소로 넣기"
      }
      description={
        likely.length
          ? "같은 술을 누르면 바로 대표 이미지가 됩니다."
          : "아는 이미지가 있으면 주소로 넣을 수 있습니다."
      }
    >
      <div className="space-y-5">
        {found?.notice && (
          <p className="rounded-xl bg-[var(--warn-soft)] p-3 text-xs">{found.notice}</p>
        )}
        {choose.isError && (
          <p role="alert" className="rounded-xl bg-[var(--danger-soft)] p-3 text-xs">
            {reasonOf(choose.error)}
          </p>
        )}
        {likely.length > 0 && grid(likely)}
        {others.length > 0 && (
          <details>
            <summary className="min-h-11 cursor-pointer py-3.5 text-xs text-[var(--ink-muted)]">
              다른 술로 보이는 이미지 {others.length}장
            </summary>
            {grid(others)}
          </details>
        )}
        <form onSubmit={paste} className="space-y-1.5 border-t border-[var(--border)] pt-4">
          <FieldLabel htmlFor="cover-address">이미지 주소로 넣기</FieldLabel>
          <div className="flex gap-2">
            <Input
              id="cover-address"
              type="url"
              inputMode="url"
              required
              value={address}
              onChange={(event) => setAddress(event.target.value)}
              placeholder="https://"
            />
            <Button
              type="submit"
              className="shrink-0"
              disabled={choose.isPending}
              loading={choose.isPending && !choose.variables.original_sha256}
            >
              넣기
            </Button>
          </div>
          <p className="text-xs text-[var(--ink-muted)]">
            이미지를 길게 눌러 ‘이미지 주소 복사’한 값을 넣으세요.
          </p>
        </form>
        {found?.judged_by && (
          <p className="text-xs text-[var(--ink-muted)]">라벨 비교: {found.judged_by}</p>
        )}
      </div>
    </Drawer>
  );
}

function CandidateGrid({
  items,
  choosing,
  onChoose,
}: {
  items: CoverCandidate[];
  /** 지금 넣고 있는 이미지의 주소. */
  choosing: string | null;
  onChoose: (item: CoverCandidate) => void;
}) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {items.map((item) => {
        const page = safeHttpUrl(item.page_url);
        const site = page && new URL(page).hostname.replace(/^www\./, "");
        const hint = HINT[item.hint];
        return (
          <li key={item.original_sha256} className="min-w-0 space-y-1.5">
            <button
              type="button"
              disabled={choosing !== null}
              onClick={() => onChoose(item)}
              aria-label={`대표 이미지로 쓰기 · ${hint.label}${site ? ` · ${site}` : ""}`}
              className={cn(
                "cover-tile relative block aspect-[3/4] w-full overflow-hidden rounded-xl border border-[var(--border)] p-2 hover:border-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
                choosing !== null && "cursor-not-allowed opacity-60",
              )}
            >
              <img src={item.preview} alt="" className="h-full w-full object-contain" />
              {choosing === item.image_url && (
                <span className="absolute inset-0 flex items-center justify-center">
                  <Spinner />
                </span>
              )}
            </button>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={hint.tone} className="px-2">
                {hint.label}
              </Badge>
              {item.label_year && (
                <span className="tabular-nums text-xs text-[var(--ink-muted)]">
                  라벨 {item.label_year}년
                </span>
              )}
            </div>
            {page && (
              <a
                href={page}
                title={item.title || undefined}
                target="_blank"
                rel="noopener noreferrer"
                className="flex min-h-11 items-center gap-1 text-xs text-[var(--ink-muted)] hover:text-[var(--ink)]"
              >
                <span className="truncate">{site}</span>
                <ExternalLink className="h-3.5 w-3.5 shrink-0" />
              </a>
            )}
          </li>
        );
      })}
    </ul>
  );
}
