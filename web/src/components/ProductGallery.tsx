import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, ImagePlus, type LucideIcon } from "lucide-react";
import { useState } from "react";
import {
  ApiError,
  api,
  attachmentUrl,
  type GalleryItem,
  type ProductGalleryData,
  type ProductItem,
} from "@/api/client";
import { CoverFinder, useCoverSearch } from "@/components/CoverFinder";
import { PhotoViewer, photoLabel } from "@/components/PhotoViewer";
import { ConfirmDialog } from "@/components/ui/ModalDrawer";
import { BottleVisual, Button, QueryErrorState } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { cn } from "@/lib/cn";
import { isOffline } from "@/lib/connectivity";
import { useRefreshPhotos } from "@/lib/photos";

/** 접었을 때 보이는 칸 수. 넘치면 마지막 칸이 '더 보기'가 된다. */
const FOLDED = 8;

interface FailedFile {
  file: File;
  reason: string;
}

/** 술의 대표 이미지와 내 사진을 함께 보고, 바로 올리고, 크게 넘겨 본다. */
export function ProductGallery({
  product,
}: {
  product: Pick<ProductItem, "id" | "name" | "category_path" | "cover_attachment_id">;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const refresh = useRefreshPhotos();
  const coverSearch = useCoverSearch();
  const [openId, setOpenId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<GalleryItem | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [progress, setProgress] = useState("");
  const [failed, setFailed] = useState<FailedFile[]>([]);
  const query = useQuery({
    queryKey: ["attachments", "gallery", product.id],
    queryFn: () => api.productPhotos(product.id),
  });
  const cover = query.data?.cover;
  const photos = query.data?.photos ?? [];
  const items: GalleryItem[] = cover ? [cover, ...photos] : photos;
  const current = items.find((item) => item.id === openId);
  const shown = expanded || photos.length <= FOLDED ? photos : photos.slice(0, FOLDED - 1);

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      setFailed([]);
      const errors: FailedFile[] = [];
      // 서버가 한 장씩 줄여 저장하므로 순서대로 보낸다.
      for (const [index, file] of files.entries()) {
        setProgress(files.length > 1 ? `올리는 중 ${index + 1}/${files.length}` : "올리는 중");
        const form = new FormData();
        form.append("file", file);
        form.append("kind", "other");
        form.append("product_id", product.id);
        try {
          await api.uploadAttachment(form);
        } catch (error) {
          errors.push({
            file,
            reason: error instanceof ApiError ? error.detail : "저장 결과를 확인하지 못했습니다",
          });
        }
      }
      return { errors, saved: files.length - errors.length };
    },
    onSuccess: ({ errors, saved }) => {
      setFailed(errors);
      if (!saved) return;
      void refresh();
      toast.success(saved > 1 ? `사진 ${saved}장을 추가했습니다` : "사진을 추가했습니다");
    },
  });

  function add(files: File[]) {
    if (!files.length) return;
    if (isOffline()) return toast.error("오프라인입니다. 연결한 뒤 사진을 올려 주세요.");
    upload.mutate(files);
  }

  const remove = useMutation({
    mutationFn: (item: GalleryItem) => api.deleteAttachment(item.id),
    onSuccess: async (_result, item) => {
      const index = items.findIndex((row) => row.id === item.id);
      setOpenId((items[index + 1] ?? items[index - 1])?.id ?? null);
      setDeleting(null);
      toast.success(item.kind === "cover" ? "대표 이미지를 삭제했습니다" : "사진을 삭제했습니다");
      qc.setQueryData<ProductGalleryData>(
        ["attachments", "gallery", product.id],
        (old) =>
          old && {
            cover: old.cover?.id === item.id ? null : old.cover,
            photos: old.photos.filter((row) => row.id !== item.id),
            total: old.total - (item.kind === "cover" ? 0 : 1),
          },
      );
      await refresh();
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.detail : "사진을 삭제하지 못했습니다"),
  });

  const front = (
    <BottleVisual
      coverId={query.data ? cover?.id : product.cover_attachment_id}
      categoryPath={product.category_path}
      alt={product.name}
      size="lg"
    />
  );

  return (
    <div className="space-y-2">
      {cover ? (
        <button
          type="button"
          aria-label="대표 이미지 크게 보기"
          onClick={() => setOpenId(cover.id)}
          className="block w-full rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]"
        >
          {front}
        </button>
      ) : (
        front
      )}

      {query.isError && (
        <QueryErrorState
          title="사진을 불러오지 못했습니다"
          error={query.error}
          onRetry={() => void query.refetch()}
        />
      )}

      {query.data && <CoverFinder productId={product.id} hasCover={Boolean(cover)} />}

      {photos.length > 0 && (
        <ul aria-label="내 사진" className="grid grid-cols-4 gap-1.5">
          {shown.map((photo) => (
            <li key={photo.id}>
              <button
                type="button"
                aria-label={`내 사진 크게 보기 · ${photoLabel(photo)}`}
                onClick={() => setOpenId(photo.id)}
                className="block aspect-square w-full overflow-hidden rounded-lg border border-[var(--border)] hover:border-[var(--accent)] focus-visible:outline-2 focus-visible:outline-[var(--accent)]"
              >
                <img
                  src={attachmentUrl(photo.id, "thumb") ?? undefined}
                  alt=""
                  loading="lazy"
                  className="h-full w-full object-cover"
                />
              </button>
            </li>
          ))}
          {shown.length < photos.length && (
            <li>
              <button
                type="button"
                aria-label={`사진 ${photos.length - shown.length}장 더 보기`}
                onClick={() => setExpanded(true)}
                className="tabular-nums flex aspect-square w-full items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] text-sm font-semibold hover:border-[var(--accent)]"
              >
                +{photos.length - shown.length}
              </button>
            </li>
          )}
        </ul>
      )}
      {expanded && query.data && query.data.total > photos.length && (
        <p className="text-xs text-[var(--ink-muted)]">
          전체 {query.data.total}장 중 최근 {photos.length}장
        </p>
      )}

      <div className="flex gap-2">
        <PhotoInput
          label="사진 찍기"
          icon={Camera}
          capture
          disabled={upload.isPending}
          onFiles={add}
        />
        <PhotoInput
          label={upload.isPending ? progress : "사진 추가"}
          icon={ImagePlus}
          disabled={upload.isPending}
          onFiles={add}
        />
      </div>

      {failed.length > 0 && (
        <div role="alert" className="space-y-2 rounded-xl bg-[var(--warn-soft)] p-3 text-xs">
          <p className="font-semibold">사진 {failed.length}장을 올리지 못했습니다</p>
          <ul className="space-y-1">
            {failed.map(({ file, reason }) => (
              <li key={`${file.name}-${file.size}-${file.lastModified}`} className="break-words">
                {file.name}: {reason}
              </li>
            ))}
          </ul>
          <Button size="sm" onClick={() => add(failed.map(({ file }) => file))}>
            다시 올리기
          </Button>
        </div>
      )}

      {current && (
        <PhotoViewer
          name={product.name}
          items={items}
          current={current}
          onMove={setOpenId}
          onClose={() => setOpenId(null)}
          onDelete={setDeleting}
          onReplaceCover={() => {
            setOpenId(null);
            coverSearch.mutate(product.id);
          }}
        />
      )}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={deleting?.kind === "cover" ? "대표 이미지를 삭제할까요?" : "이 사진을 삭제할까요?"}
        description={
          deleting?.kind === "cover"
            ? "주종 그림으로 돌아갑니다. 내 사진은 그대로 남습니다."
            : "삭제한 사진은 복구할 수 없습니다."
        }
        loading={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
      />
    </div>
  );
}

function PhotoInput({
  label,
  icon: Icon,
  capture = false,
  disabled,
  onFiles,
}: {
  label: string;
  icon: LucideIcon;
  /** 카메라를 바로 연다. 카메라 앱이 없는 마우스 환경에서는 '사진 추가'와 같으므로 숨긴다. */
  capture?: boolean;
  disabled: boolean;
  onFiles: (files: File[]) => void;
}) {
  return (
    <label
      className={cn(
        "flex min-h-11 flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-raised)] text-xs font-medium hover:border-[var(--accent)] focus-within:outline-2 focus-within:outline-[var(--accent)]",
        capture && "pointer-fine:hidden",
        disabled && "cursor-not-allowed opacity-60",
      )}
    >
      <Icon className="h-4 w-4 text-[var(--accent)]" />
      {label}
      <input
        type="file"
        accept="image/*"
        className="sr-only"
        disabled={disabled}
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = "";
          onFiles(files);
        }}
        {...(capture ? { capture: "environment" as const } : { multiple: true })}
      />
    </label>
  );
}
