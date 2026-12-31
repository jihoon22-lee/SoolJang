import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, api, attachmentUrl } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import { Button } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { isOffline } from "@/lib/recordDraft";

const TARGET = {
  label: { field: "product_id", label: "라벨 사진" },
  receipt: { field: "purchase_id", label: "영수증 사진" },
  tasting: { field: "tasting_session_id", label: "시음 사진" },
} as const;

export type Photo = { kind: keyof typeof TARGET; id: string; file: File };
export interface FailedPhoto extends Photo {
  /** 시음 사진은 여러 장이라 종류로는 구별할 수 없다. */
  key: string;
  reason: string;
}

let failures = 0;

/** 원본 파일은 화면이 열린 동안에만 유지하고 이미 저장한 기록은 다시 제출하지 않는다. */
export async function uploadPhotos(photos: Photo[], checkOwner: () => void) {
  const failed: FailedPhoto[] = [];
  for (const photo of photos) {
    try {
      checkOwner();
      const data = new FormData();
      data.append("file", photo.file);
      data.append("kind", photo.kind);
      data.append(TARGET[photo.kind].field, photo.id);
      await api.uploadAttachment(data);
    } catch (error) {
      failures += 1;
      failed.push({
        ...photo,
        key: `photo-${failures}`,
        reason: error instanceof ApiError ? error.detail : "업로드 결과를 확인하지 못했습니다.",
      });
    }
  }
  return failed;
}

function StoredPhotos({ photo, checkOwner }: { photo: Photo; checkOwner: () => void }) {
  const check = useMutation({
    mutationFn: async () => {
      checkOwner();
      const field = TARGET[photo.kind].field;
      const result = await api.listAttachments({ [field]: photo.id });
      return result.filter((row) => row.kind === photo.kind && row[field] === photo.id);
    },
  });
  return (
    <>
      <Button
        size="sm"
        variant="secondary"
        loading={check.isPending}
        onClick={() => check.mutate()}
      >
        저장된 {TARGET[photo.kind].label} 확인
      </Button>
      {check.isError && <p role="alert">저장된 사진을 확인하지 못했습니다.</p>}
      {check.data &&
        (check.data.length ? (
          <div className="flex flex-wrap gap-2">
            {check.data.map((row, index) => (
              <a
                key={row.id}
                href={attachmentUrl(row.id, "original") ?? undefined}
                target="_blank"
                rel="noopener noreferrer"
              >
                <img
                  alt={`저장된 ${TARGET[photo.kind].label} ${index + 1}`}
                  className="h-24 w-24 object-contain"
                  src={attachmentUrl(row.id, "thumb") ?? undefined}
                />
              </a>
            ))}
          </div>
        ) : (
          <p>저장된 사진이 없습니다.</p>
        ))}
    </>
  );
}

export function PhotoRecovery({
  failed,
  checkOwner,
  onDone,
}: {
  failed: FailedPhoto[];
  checkOwner: () => void;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const [remaining, setRemaining] = useState(failed);
  const send = useMutation({
    mutationFn: (photo: FailedPhoto) => uploadPhotos([photo], checkOwner),
    onSuccess: (errors, photo) => {
      if (errors.length) {
        setRemaining((prev) =>
          prev.map((p) => (p.key === photo.key ? { ...p, reason: errors[0]?.reason ?? "" } : p)),
        );
        return;
      }
      void qc.invalidateQueries({ queryKey: ["attachments"] });
      toast.success(`${TARGET[photo.kind].label}을 등록했습니다`);
      if (remaining.length === 1) onDone();
      else setRemaining((prev) => prev.filter((p) => p.key !== photo.key));
    },
  });
  return (
    <Drawer
      open
      onOpenChange={(open) => {
        if (!open && !send.isPending) onDone();
      }}
      title="기록은 저장됐습니다"
      description="네트워크 응답이 끊겼다면 먼저 저장된 사진을 확인하세요. 이 창을 닫으면 보내지 못한 사진은 기기에 보관되지 않습니다."
    >
      <div className="space-y-4 text-sm">
        {remaining.map((photo) => (
          <section
            key={photo.key}
            className="space-y-2 rounded-xl border border-[var(--border)] p-3"
          >
            <p role="alert" className="text-[var(--warn)]">
              {photo.kind === "tasting"
                ? "시음은 저장되었으나 사진 업로드에 실패했습니다."
                : `${TARGET[photo.kind].label} 업로드에 실패했습니다.`}{" "}
              {photo.reason}
            </p>
            <p className="break-words">{photo.file.name}</p>
            <StoredPhotos photo={photo} checkOwner={checkOwner} />
            <Button
              size="sm"
              variant="primary"
              disabled={send.isPending}
              onClick={() => {
                if (isOffline())
                  return toast.error("오프라인입니다. 이 창을 열어 두고 연결 후 다시 시도하세요.");
                send.mutate(photo);
              }}
            >
              {TARGET[photo.kind].label}만 다시 보내기
            </Button>
          </section>
        ))}
        <Button variant="secondary" disabled={send.isPending} onClick={onDone}>
          추가 전송 없이 마치기
        </Button>
      </div>
    </Drawer>
  );
}
