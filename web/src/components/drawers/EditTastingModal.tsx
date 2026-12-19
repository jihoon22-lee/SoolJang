import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { ApiError, api, type TastingItem } from "@/api/client";
import { Modal } from "@/components/ui/ModalDrawer";
import { Button, FieldLabel, Input, Rating10Picker, Textarea } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import {
  isOffline,
  isVersionConflict,
  OFFLINE_MESSAGE,
  type Submission,
  useRecordDraft,
} from "@/lib/recordDraft";
import { dirtyFields } from "./purchaseForm";
import { RecordNotice } from "./RecordNotice";

interface EditProps {
  tasting: TastingItem | null;
  onClose: () => void;
  onSaved?: () => void;
}

export function EditTastingModal(props: EditProps) {
  if (!props.tasting) return null;
  return <TastingEditor {...props} key={props.tasting.id} tasting={props.tasting} />;
}

function editValues(tasting: TastingItem) {
  return {
    tastedOn: tasting.tasted_on,
    pouredMl: tasting.poured_ml != null ? String(tasting.poured_ml) : "",
    rating: tasting.rating ?? null,
    place: tasting.place ?? "",
    companions: tasting.companions ?? "",
    nose: tasting.nose ?? "",
    palate: tasting.palate ?? "",
    finish: tasting.finish ?? "",
    note: tasting.note ?? "",
    flavorTagsText: (tasting.flavor_tags ?? []).join(", "),
  };
}

function normalized(fields: ReturnType<typeof editValues>) {
  return {
    tasted_on: fields.tastedOn,
    poured_ml: fields.pouredMl.trim() ? Number(fields.pouredMl) : null,
    rating: fields.rating,
    place: fields.place.trim() || null,
    companions: fields.companions.trim() || null,
    nose: fields.nose.trim() || null,
    palate: fields.palate.trim() || null,
    finish: fields.finish.trim() || null,
    note: fields.note.trim() || null,
    flavor_tags: fields.flavorTagsText
      .split(",")
      .map((t) => t.trim().replace(/^#/, ""))
      .filter(Boolean),
  };
}

function TastingEditor({ tasting, onClose, onSaved }: EditProps & { tasting: TastingItem }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [base] = useState(() => ({ values: editValues(tasting), updatedAt: tasting.updated_at }));
  const draft = useRecordDraft(`edit-tasting.${tasting.id}`, base.values, base);
  const { fields, update } = draft;
  const {
    tastedOn,
    pouredMl,
    rating,
    place,
    companions,
    nose,
    palate,
    finish,
    note,
    flavorTagsText,
  } = fields;
  const changes = (values: typeof fields) =>
    dirtyFields(normalized(draft.progress.values), normalized(values));
  const stale = draft.progress.updatedAt !== tasting.updated_at;
  const mutation = useMutation({
    mutationFn: (submission: Submission<typeof fields>) => {
      draft.checkOwner();
      const body = { ...changes(submission.fields), if_unmodified_since: draft.progress.updatedAt };
      return api.updateTasting(tasting.id, body);
    },
    onSuccess: (_res, submission) => {
      if (!draft.sameOwner()) return;
      for (const key of ["tastings", "products", "bottles", "stats"])
        void qc.invalidateQueries({ queryKey: [key] });
      if (!draft.finish(submission)) return;
      toast.success("시음 기록을 수정했습니다");
      onSaved?.();
      onClose();
    },
    onError: (err) => {
      draft.fail(err);
      if (isVersionConflict(err)) void qc.invalidateQueries({ queryKey: ["tastings"] });
      toast.error(err instanceof ApiError ? err.detail : "시음 수정에 실패했습니다");
    },
  });
  const conflict = stale || isVersionConflict(mutation.error);
  function save(replay = false) {
    if (mutation.isPending || conflict) return;
    if (isOffline()) return toast.error(OFFLINE_MESSAGE);
    if (!replay && !Object.keys(changes(fields)).length)
      return toast.push("바뀐 내용이 없습니다.", "info");
    const submission = draft.start(replay);
    if (submission) mutation.mutate(submission);
  }
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    save();
  }
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`시음 수정: ${tasting.product_name}`}>
      <form onSubmit={handleSubmit} className="space-y-3.5">
        <RecordNotice editing draft={draft} busy={mutation.isPending} onReplay={() => save(true)} />
        {conflict && (
          <div role="alert" className="space-y-2 text-sm text-[var(--warn)]">
            <p>
              다른 곳에서 이 시음이 변경됐습니다. 입력을 복사한 뒤 최신 기록을 다시 열어 주세요.
            </p>
            <Button
              onClick={() => {
                draft.discard();
                void qc.invalidateQueries({ queryKey: ["tastings"] });
                onClose();
              }}
            >
              내 수정 취소하고 최신 목록 보기
            </Button>
          </div>
        )}
        <fieldset disabled={mutation.isPending} className="space-y-3.5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel htmlFor="edit-tasting-date">시음 날짜</FieldLabel>
              <Input
                id="edit-tasting-date"
                type="date"
                value={tastedOn}
                onChange={(e) => update({ tastedOn: e.target.value })}
                required
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-tasting-ml">따른 양 (ml)</FieldLabel>
              <Input
                id="edit-tasting-ml"
                type="number"
                min={1}
                max={5000}
                value={pouredMl}
                onChange={(e) => update({ pouredMl: e.target.value })}
              />
            </div>
          </div>

          <Rating10Picker value={rating} onChange={(rating) => update({ rating })} />

          <div>
            <FieldLabel htmlFor="edit-tasting-note">시음 메모</FieldLabel>
            <Textarea
              id="edit-tasting-note"
              rows={3}
              value={note}
              onChange={(e) => update({ note: e.target.value })}
            />
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <FieldLabel htmlFor="edit-tasting-nose">향 (Nose)</FieldLabel>
              <Input
                id="edit-tasting-nose"
                value={nose}
                onChange={(e) => update({ nose: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-tasting-palate">맛 (Palate)</FieldLabel>
              <Input
                id="edit-tasting-palate"
                value={palate}
                onChange={(e) => update({ palate: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-tasting-finish">여운 (Finish)</FieldLabel>
              <Input
                id="edit-tasting-finish"
                value={finish}
                onChange={(e) => update({ finish: e.target.value })}
              />
            </div>
          </div>

          <div>
            <FieldLabel htmlFor="edit-tasting-flavors">향미 태그 (쉼표 구분)</FieldLabel>
            <Input
              id="edit-tasting-flavors"
              value={flavorTagsText}
              onChange={(e) => update({ flavorTagsText: e.target.value })}
              placeholder="바닐라, 셰리, 스모크"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel htmlFor="edit-tasting-place">장소</FieldLabel>
              <Input
                id="edit-tasting-place"
                value={place}
                onChange={(e) => update({ place: e.target.value })}
              />
            </div>
            <div>
              <FieldLabel htmlFor="edit-tasting-comp">함께한 사람</FieldLabel>
              <Input
                id="edit-tasting-comp"
                value={companions}
                onChange={(e) => update({ companions: e.target.value })}
              />
            </div>
          </div>
        </fieldset>
        {tasting.bottle_id && (
          <p className="text-xs text-[var(--ink-muted)]">
            날짜와 양을 고쳐도 현재 병 잔량은 유지됩니다.
          </p>
        )}
        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={onClose}>
            취소
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={mutation.isPending}
            disabled={conflict || draft.conflict || draft.changedWhilePending || draft.savedEarlier}
          >
            수정 저장
          </Button>
        </div>
      </form>
    </Modal>
  );
}
