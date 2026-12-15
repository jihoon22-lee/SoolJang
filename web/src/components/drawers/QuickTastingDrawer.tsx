import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Sparkles } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "@/api/client";
import { Drawer } from "@/components/ui/ModalDrawer";
import {
  Button,
  FieldLabel,
  Input,
  Rating10Picker,
  SelectField,
  Textarea,
} from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { categoryAccentOf, formatVolume, todayLocal } from "@/format";
import { clearDraft, loadDraft, saveDraft } from "@/lib/drafts";

const POUR_PRESETS = [15, 30, 45, 60, 150];
const DRAFT_KEY = "quick-tasting";

interface DraftState {
  mode: "bottle" | "bar";
  bottleId: string;
  productId: string;
  tastedOn: string;
  pouredMl: string;
  rating: number | null;
  place: string;
  companions: string;
  nose: string;
  palate: string;
  finish: string;
  note: string;
  flavorTags: string[];
  sensory: Record<string, number>;
}

export function QuickTastingDrawer({
  open,
  onOpenChange,
  initialBottleId,
  initialProductId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialBottleId?: string | null;
  initialProductId?: string | null;
}) {
  const qc = useQueryClient();
  const toast = useToast();

  const [mode, setMode] = useState<"bottle" | "bar">("bottle");
  const [bottleId, setBottleId] = useState("");
  const [productId, setProductId] = useState("");
  const [tastedOn, setTastedOn] = useState(todayLocal());
  const [pouredMl, setPouredMl] = useState("30");
  const [rating, setRating] = useState<number | null>(null);
  const [place, setPlace] = useState("");
  const [companions, setCompanions] = useState("");
  const [nose, setNose] = useState("");
  const [palate, setPalate] = useState("");
  const [finish, setFinish] = useState("");
  const [note, setNote] = useState("");
  const [flavorTags, setFlavorTags] = useState<string[]>([]);
  const [sensory, setSensory] = useState<Record<string, number>>({});
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [barSearch, setBarSearch] = useState("");
  const [debouncedBarSearch, setDebouncedBarSearch] = useState("");

  const hydratedRef = useRef(false);
  const createdTastingIdRef = useRef<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedBarSearch(barSearch.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [barSearch]);

  const drinkablesQuery = useQuery({
    queryKey: ["bottles", "drinkable"],
    queryFn: () => api.listDrinkableBottles({ limit: 100 }),
    enabled: open,
  });

  const productsQuery = useQuery({
    queryKey: ["products", "for-tasting", debouncedBarSearch],
    queryFn: () => api.listProducts({ q: debouncedBarSearch || undefined, limit: 100 }),
    enabled: open && mode === "bar",
  });

  const taxonomyQuery = useQuery({
    queryKey: ["tastings", "taxonomy"],
    queryFn: () => api.tastingTaxonomy(),
    enabled: open,
    staleTime: 1000 * 60 * 60,
  });

  const resetTastingFields = useCallback(() => {
    setTastedOn(todayLocal());
    setPouredMl("30");
    setRating(null);
    setPlace("");
    setCompanions("");
    setNose("");
    setPalate("");
    setFinish("");
    setNote("");
    setFlavorTags([]);
    setSensory({});
    setPhotoFile(null);
    createdTastingIdRef.current = null;
  }, []);

  useEffect(() => {
    if (!open) {
      hydratedRef.current = false;
      createdTastingIdRef.current = null;
      return;
    }
    if (initialBottleId) {
      resetTastingFields();
      setMode("bottle");
      setBottleId(initialBottleId);
      setProductId("");
      hydratedRef.current = true;
      return;
    }
    if (initialProductId) {
      resetTastingFields();
      setMode("bar");
      setProductId(initialProductId);
      setBottleId("");
      hydratedRef.current = true;
      return;
    }
    const draft = loadDraft<DraftState>(DRAFT_KEY);
    if (draft) {
      setMode(draft.mode);
      setBottleId(draft.bottleId);
      setProductId(draft.productId);
      setTastedOn(draft.tastedOn || todayLocal());
      setPouredMl(draft.pouredMl);
      setRating(draft.rating);
      setPlace(draft.place);
      setCompanions(draft.companions);
      setNose(draft.nose);
      setPalate(draft.palate);
      setFinish(draft.finish);
      setNote(draft.note);
      setFlavorTags(draft.flavorTags ?? []);
      setSensory(draft.sensory ?? {});
    } else {
      setTastedOn(todayLocal());
    }
    hydratedRef.current = true;
  }, [open, initialBottleId, initialProductId, resetTastingFields]);

  useEffect(() => {
    if (!open || !hydratedRef.current || initialBottleId || initialProductId) return;
    saveDraft<DraftState>(DRAFT_KEY, {
      mode,
      bottleId,
      productId,
      tastedOn,
      pouredMl,
      rating,
      place,
      companions,
      nose,
      palate,
      finish,
      note,
      flavorTags,
      sensory,
    });
  }, [
    open,
    initialBottleId,
    initialProductId,
    mode,
    bottleId,
    productId,
    tastedOn,
    pouredMl,
    rating,
    place,
    companions,
    nose,
    palate,
    finish,
    note,
    flavorTags,
    sensory,
  ]);

  const selectedBottle = useMemo(
    () => drinkablesQuery.data?.find((b) => b.id === bottleId),
    [drinkablesQuery.data, bottleId],
  );
  const selectedProduct = useMemo(
    () => productsQuery.data?.items.find((p) => p.id === productId),
    [productsQuery.data, productId],
  );
  const activeCategoryPath =
    mode === "bottle"
      ? (selectedBottle?.category_path ?? [])
      : (selectedProduct?.category_path ?? []);

  const flavorGroup = categoryAccentOf(activeCategoryPath);
  const suggestedChips = taxonomyQuery.data?.flavors[flavorGroup] ?? [];
  const sensoryAxes = taxonomyQuery.data?.sensory_axes ?? [];

  const aiSuggestMutation = useMutation({
    mutationFn: () =>
      api.aiSuggestFlavors({
        note: [nose, palate, finish, note].filter(Boolean).join(" "),
        category_path: activeCategoryPath,
      }),
    onSuccess: (res) => {
      setFlavorTags((prev) => Array.from(new Set([...prev, ...res.flavor_tags])).slice(0, 12));
      if (Object.keys(res.sensory_profile).length > 0) {
        setSensory((prev) => ({ ...prev, ...res.sensory_profile }));
      }
      toast.success(`AI(${res.provider})가 향미 태그 ${res.flavor_tags.length}개를 추천했습니다`);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "AI 향미 추천에 실패했습니다");
    },
  });

  const createMutation = useMutation({
    mutationFn: async () => {
      let tastingId = createdTastingIdRef.current;
      if (!tastingId) {
        const payload = {
          bottle_id: mode === "bottle" ? bottleId || null : null,
          product_id: mode === "bar" ? productId || null : null,
          tasted_on: tastedOn,
          poured_ml: pouredMl ? Number(pouredMl) : null,
          rating,
          place: place.trim() || null,
          companions: companions.trim() || null,
          nose: nose.trim() || null,
          palate: palate.trim() || null,
          finish: finish.trim() || null,
          note: note.trim() || null,
          flavor_tags: flavorTags,
          sensory_profile: Object.keys(sensory).length > 0 ? sensory : null,
        };
        const created = await api.createTasting(payload);
        tastingId = created.id;
        createdTastingIdRef.current = tastingId;
      }
      let photoFailed = false;
      if (photoFile && tastingId) {
        try {
          const fd = new FormData();
          fd.append("file", photoFile);
          fd.append("kind", "tasting");
          fd.append("tasting_session_id", tastingId);
          await api.uploadAttachment(fd);
        } catch {
          photoFailed = true;
        }
      }
      return { tastingId, photoFailed };
    },
    onSuccess: ({ photoFailed }) => {
      clearDraft(DRAFT_KEY);
      resetTastingFields();
      qc.invalidateQueries({ queryKey: ["tastings"] });
      qc.invalidateQueries({ queryKey: ["bottles"] });
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["stats"] });
      qc.invalidateQueries({ queryKey: ["attachments"] });
      if (photoFailed) {
        toast.push("시음은 저장되었으나 사진 업로드에 실패했습니다.", "info");
      } else {
        toast.success("시음 기록을 저장했습니다");
      }
      onOpenChange(false);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "시음 저장에 실패했습니다");
    },
  });

  const toggleFlavor = (tag: string) => {
    setFlavorTags((prev) => (prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]));
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (createMutation.isPending) return;
    if (mode === "bottle" && !bottleId) {
      toast.error("마실 병을 선택하세요");
      return;
    }
    if (mode === "bar" && !productId) {
      toast.error("제품을 선택하세요");
      return;
    }
    createMutation.mutate();
  };

  const combinedNoteLength = [nose, palate, finish, note].join("").trim().length;

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="한 잔 시음 기록"
      description="열린 병의 잔량을 자동 차감하거나 바·식당에서 마신 한 잔을 남깁니다."
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-2 gap-2 rounded-xl bg-[var(--surface-raised)] p-1">
          <button
            type="button"
            onClick={() => setMode("bottle")}
            className={`rounded-lg py-2 text-xs font-semibold transition-colors ${
              mode === "bottle"
                ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            내 술장 병에서
          </button>
          <button
            type="button"
            onClick={() => setMode("bar")}
            className={`rounded-lg py-2 text-xs font-semibold transition-colors ${
              mode === "bar"
                ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            바·식당 한 잔 (비보유)
          </button>
        </div>

        {mode === "bottle" ? (
          <div>
            <FieldLabel htmlFor="tasting-bottle">병 선택</FieldLabel>
            <SelectField
              id="tasting-bottle"
              value={bottleId}
              onChange={(e) => setBottleId(e.target.value)}
              required
            >
              <option value="">마실 병을 고르세요...</option>
              {drinkablesQuery.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.status === "open" ? "[개봉]" : "[미개봉]"} {b.product_name} (
                  {formatVolume(b.remaining_ml ?? b.volume_ml)}
                  {b.storage_location_name ? ` · ${b.storage_location_name}` : ""})
                </option>
              ))}
            </SelectField>
          </div>
        ) : (
          <div className="space-y-2">
            <div>
              <FieldLabel htmlFor="tasting-product-search">제품 검색</FieldLabel>
              <Input
                id="tasting-product-search"
                type="search"
                value={barSearch}
                onChange={(e) => setBarSearch(e.target.value)}
                placeholder="술 이름, 초성, 영문명으로 필터..."
              />
            </div>
            <div>
              <FieldLabel htmlFor="tasting-product">제품 선택</FieldLabel>
              <SelectField
                id="tasting-product"
                value={productId}
                onChange={(e) => setProductId(e.target.value)}
                required
              >
                <option value="">제품을 고르세요...</option>
                {productsQuery.data?.items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} {p.vintage ? `(${p.vintage})` : ""}
                  </option>
                ))}
              </SelectField>
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="tasting-date">시음 날짜</FieldLabel>
            <Input
              id="tasting-date"
              type="date"
              value={tastedOn}
              onChange={(e) => setTastedOn(e.target.value)}
              required
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-ml" hint="선택">
              따른 양 (ml)
            </FieldLabel>
            <Input
              id="tasting-ml"
              type="number"
              min={1}
              max={5000}
              value={pouredMl}
              onChange={(e) => setPouredMl(e.target.value)}
              placeholder="30"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {POUR_PRESETS.map((ml) => (
            <button
              key={ml}
              type="button"
              onClick={() => setPouredMl(String(ml))}
              className={`tabular-nums rounded-full border px-2.5 py-1 text-xs ${
                pouredMl === String(ml)
                  ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "border-[var(--border)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
              }`}
            >
              {ml}ml
            </button>
          ))}
        </div>

        <Rating10Picker value={rating} onChange={setRating} />

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <FieldLabel htmlFor="tasting-note">시음 메모</FieldLabel>
            <Button
              size="sm"
              variant="ghost"
              disabled={combinedNoteLength < 3}
              loading={aiSuggestMutation.isPending}
              onClick={() => aiSuggestMutation.mutate()}
            >
              <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
              AI 향미 추천
            </Button>
          </div>
          <Textarea
            id="tasting-note"
            rows={3}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="향, 첫 모금, 여운, 오늘의 인상을 자유롭게 적어보세요..."
          />
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <FieldLabel htmlFor="tasting-nose">향 (Nose)</FieldLabel>
            <Input
              id="tasting-nose"
              value={nose}
              onChange={(e) => setNose(e.target.value)}
              placeholder="바닐라, 꿀"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-palate">맛 (Palate)</FieldLabel>
            <Input
              id="tasting-palate"
              value={palate}
              onChange={(e) => setPalate(e.target.value)}
              placeholder="부드러운 오크"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-finish">여운 (Finish)</FieldLabel>
            <Input
              id="tasting-finish"
              value={finish}
              onChange={(e) => setFinish(e.target.value)}
              placeholder="길고 스파이시"
            />
          </div>
        </div>

        {suggestedChips.length > 0 && (
          <div>
            <FieldLabel hint={`${flavorTags.length}개 선택`}>향미 태그</FieldLabel>
            <div className="flex flex-wrap gap-1.5">
              {Array.from(new Set([...suggestedChips, ...flavorTags])).map((tag) => {
                const selected = flavorTags.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    onClick={() => toggleFlavor(tag)}
                    className={`rounded-full border px-2.5 py-1 text-xs transition-colors ${
                      selected
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] font-medium text-[var(--accent)]"
                        : "border-[var(--border)] bg-[var(--surface)] text-[var(--ink-muted)] hover:border-[var(--border-strong)]"
                    }`}
                  >
                    #{tag}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {sensoryAxes.length > 0 && (
          <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)]/50 p-3">
            <p className="text-xs font-medium text-[var(--ink-muted)]">
              5축 감각 프로필 (선택, 1~5)
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {sensoryAxes.map((axis) => {
                const key = axis.key ?? "";
                const label = axis.label ?? key;
                const val = sensory[key] ?? 0;
                return (
                  <div key={key} className="flex items-center justify-between gap-2 text-xs">
                    <span className="w-20 text-[var(--ink-muted)]">{label}</span>
                    <div className="flex gap-1">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() =>
                            setSensory((prev) => {
                              const next = { ...prev };
                              if (next[key] === n) delete next[key];
                              else next[key] = n;
                              return next;
                            })
                          }
                          className={`tabular-nums min-h-10 min-w-10 rounded-md text-xs font-semibold sm:min-h-8 sm:min-w-8 ${
                            val === n
                              ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                              : "bg-[var(--surface)] text-[var(--ink-muted)]"
                          }`}
                        >
                          {n}
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <FieldLabel htmlFor="tasting-place">장소</FieldLabel>
            <Input
              id="tasting-place"
              value={place}
              onChange={(e) => setPlace(e.target.value)}
              placeholder="집, 청담 바"
            />
          </div>
          <div>
            <FieldLabel htmlFor="tasting-comp">함께한 사람</FieldLabel>
            <Input
              id="tasting-comp"
              value={companions}
              onChange={(e) => setCompanions(e.target.value)}
              placeholder="혼술, 친구"
            />
          </div>
        </div>

        <div>
          <FieldLabel htmlFor="tasting-photo" hint="선택">
            시음 사진
          </FieldLabel>
          <label
            htmlFor="tasting-photo"
            className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--border-strong)] px-3 py-2.5 text-xs text-[var(--ink-muted)] hover:border-[var(--accent)]"
          >
            <Camera className="h-4 w-4 text-[var(--accent)]" />
            {photoFile ? photoFile.name : "잔·병 사진 첨부하기 (WebP 자동 최적화)"}
            <input
              id="tasting-photo"
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
            />
          </label>
        </div>

        <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-3">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            취소
          </Button>
          <Button type="submit" variant="primary" loading={createMutation.isPending}>
            시음 저장
          </Button>
        </div>
      </form>
    </Drawer>
  );
}
