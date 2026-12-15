import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { ApiError, api, type TastingItem } from "@/api/client";
import { Modal } from "@/components/ui/ModalDrawer";
import { Button, FieldLabel, Input, Rating10Picker, Textarea } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";

export function EditTastingModal({
  tasting,
  onClose,
  onSaved,
}: {
  tasting: TastingItem | null;
  onClose: () => void;
  onSaved?: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();

  const [tastedOn, setTastedOn] = useState("");
  const [pouredMl, setPouredMl] = useState("");
  const [rating, setRating] = useState<number | null>(null);
  const [place, setPlace] = useState("");
  const [companions, setCompanions] = useState("");
  const [nose, setNose] = useState("");
  const [palate, setPalate] = useState("");
  const [finish, setFinish] = useState("");
  const [note, setNote] = useState("");
  const [flavorTagsText, setFlavorTagsText] = useState("");

  useEffect(() => {
    if (!tasting) return;
    setTastedOn(tasting.tasted_on);
    setPouredMl(tasting.poured_ml != null ? String(tasting.poured_ml) : "");
    setRating(tasting.rating != null ? Math.round(Number(tasting.rating)) : null);
    setPlace(tasting.place ?? "");
    setCompanions(tasting.companions ?? "");
    setNose(tasting.nose ?? "");
    setPalate(tasting.palate ?? "");
    setFinish(tasting.finish ?? "");
    setNote(tasting.note ?? "");
    setFlavorTagsText((tasting.flavor_tags ?? []).join(", "));
  }, [tasting]);

  const mutation = useMutation({
    mutationFn: async () => {
      if (!tasting) throw new Error("수정할 시음이 없습니다");
      const tags = flavorTagsText
        .split(",")
        .map((t) => t.trim().replace(/^#/, ""))
        .filter(Boolean);
      return api.updateTasting(tasting.id, {
        tasted_on: tastedOn || null,
        poured_ml: pouredMl.trim() ? Number(pouredMl) : null,
        rating,
        place: place.trim() || null,
        companions: companions.trim() || null,
        nose: nose.trim() || null,
        palate: palate.trim() || null,
        finish: finish.trim() || null,
        note: note.trim() || null,
        flavor_tags: tags,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tastings"] });
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["bottles"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      toast.success("시음 기록을 수정했습니다");
      onSaved?.();
      onClose();
    },
    onError: (err) =>
      toast.error(err instanceof ApiError ? err.detail : "시음 수정에 실패했습니다"),
  });

  if (!tasting) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (mutation.isPending) return;
    mutation.mutate();
  };

  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={`시음 수정: ${tasting.product_name}`}>
      <form onSubmit={handleSubmit} className="space-y-3.5">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="edit-tasting-date">시음 날짜</FieldLabel>
            <Input
              id="edit-tasting-date"
              type="date"
              value={tastedOn}
              onChange={(e) => setTastedOn(e.target.value)}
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
              onChange={(e) => setPouredMl(e.target.value)}
            />
          </div>
        </div>

        <Rating10Picker value={rating} onChange={setRating} />

        <div>
          <FieldLabel htmlFor="edit-tasting-note">시음 메모</FieldLabel>
          <Textarea
            id="edit-tasting-note"
            rows={3}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <FieldLabel htmlFor="edit-tasting-nose">향 (Nose)</FieldLabel>
            <Input id="edit-tasting-nose" value={nose} onChange={(e) => setNose(e.target.value)} />
          </div>
          <div>
            <FieldLabel htmlFor="edit-tasting-palate">맛 (Palate)</FieldLabel>
            <Input
              id="edit-tasting-palate"
              value={palate}
              onChange={(e) => setPalate(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="edit-tasting-finish">여운 (Finish)</FieldLabel>
            <Input
              id="edit-tasting-finish"
              value={finish}
              onChange={(e) => setFinish(e.target.value)}
            />
          </div>
        </div>

        <div>
          <FieldLabel htmlFor="edit-tasting-flavors">향미 태그 (쉼표 구분)</FieldLabel>
          <Input
            id="edit-tasting-flavors"
            value={flavorTagsText}
            onChange={(e) => setFlavorTagsText(e.target.value)}
            placeholder="바닐라, 셰리, 스모크"
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="edit-tasting-place">장소</FieldLabel>
            <Input
              id="edit-tasting-place"
              value={place}
              onChange={(e) => setPlace(e.target.value)}
            />
          </div>
          <div>
            <FieldLabel htmlFor="edit-tasting-comp">함께한 사람</FieldLabel>
            <Input
              id="edit-tasting-comp"
              value={companions}
              onChange={(e) => setCompanions(e.target.value)}
            />
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={onClose}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={mutation.isPending}>
            수정 저장
          </Button>
        </div>
      </form>
    </Modal>
  );
}
