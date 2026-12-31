import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Camera, Heart, Plus, ScanBarcode, Sparkles, X } from "lucide-react";
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import {
  ApiError,
  api,
  type BarcodeLookup,
  type ProductItem,
  type ProductLookupResult,
} from "@/api/client";
import { startScanning } from "@/barcode/scanner";
import { MarketEvidence, matchedRange, productLookupQuery } from "@/components/MarketEvidence";
import { PurchaseBasisCard, selectedBasis, usePurchaseBasis } from "@/components/PurchaseBasisCard";
import { Drawer } from "@/components/ui/ModalDrawer";
import { Badge, Button, FieldLabel, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatMoney, formatRating, formatVolume, safeHttpUrl } from "@/format";
import type { IntakePrefill } from "./QuickIntakeDrawer";

export function StoreScanDrawer({
  open,
  onOpenChange,
  onRegisterPrefill,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRegisterPrefill: (prefill: IntakePrefill) => void;
}) {
  const toast = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stopCameraRef = useRef<(() => void) | null>(null);
  const cameraSession = useRef(0);
  const lookupSession = useRef(0);

  const [scanning, setScanning] = useState(false);
  const [code, setCode] = useState("");
  const [storePrice, setStorePrice] = useState("");
  const [manualVolume, setManualVolume] = useState("");
  const [lookup, setLookup] = useState<BarcodeLookup | null>(null);
  const [localProduct, setLocalProduct] = useState<ProductItem | null>(null);
  const [aiInfo, setAiInfo] = useState<ProductLookupResult | null>(null);

  const stopCamera = () => {
    cameraSession.current += 1;
    stopCameraRef.current?.();
    stopCameraRef.current = null;
    setScanning(false);
  };

  useEffect(() => {
    if (!open) {
      stopCameraRef.current?.();
      stopCameraRef.current = null;
      setScanning(false);
    }
    return () => {
      cameraSession.current += 1;
      lookupSession.current += 1;
      stopCameraRef.current?.();
      stopCameraRef.current = null;
    };
  }, [open]);

  function changeCode(value: string) {
    lookupSession.current += 1;
    setCode(value);
    setLookup(null);
    setLocalProduct(null);
    setAiInfo(null);
    setStorePrice("");
    setManualVolume("");
  }

  const lookupMutation = useMutation({
    mutationFn: async ({ rawCode, session }: { rawCode: string; session: number }) => {
      const res = await api.lookupBarcode(rawCode.trim());
      let prod: ProductItem | null = null;
      if (session === lookupSession.current && res.source === "local" && res.local_match) {
        prod = await api.getProduct(res.local_match.product_id);
      }
      return { res, prod, session };
    },
    onSuccess: ({ res, prod, session }) => {
      if (session !== lookupSession.current) return;
      setLookup(res);
      setLocalProduct(prod);
      setAiInfo(null);
    },
    onError: (err, { session }) => {
      if (session !== lookupSession.current) return;
      toast.error(err instanceof ApiError ? err.detail : "바코드 조회에 실패했습니다");
    },
  });

  const aiLookupMutation = useMutation({
    mutationFn: ({ query, volume }: { query: string; session: number; volume: number | null }) =>
      api.aiLookupProduct({ query, volume_ml: volume, use_web_search: true }),
    onSuccess: (res, { session }) => {
      if (session === lookupSession.current) setAiInfo(res);
    },
    onError: (err, { session }) => {
      if (session !== lookupSession.current) return;
      toast.error(err instanceof ApiError ? err.detail : "AI 시세 조회에 실패했습니다");
    },
  });

  const match = lookup?.local_match;
  const enteredVolume = Number(manualVolume);
  const volume =
    match?.volume_ml ??
    (Number.isInteger(enteredVolume) && enteredVolume > 0 && enteredVolume <= 100000
      ? enteredVolume
      : null);
  const basis = usePurchaseBasis(match?.product_id);
  const paid = match ? selectedBasis(basis, match.sku_id, match.volume_ml) : undefined;
  const wishMutation = useMutation({
    mutationFn: (name: string) =>
      api.createWishlist({
        name,
        currency: "KRW",
        volume_ml: volume,
        ...(lookup?.local_match &&
          localProduct && {
            name_en: localProduct.name_en,
            abv: localProduct.abv,
            vintage: localProduct.vintage,
            age_years: localProduct.age_years,
          }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["wishlist"] });
      toast.success("위시리스트에 담았습니다");
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "위시리스트 추가 실패");
    },
  });

  const startCamera = async () => {
    if (!videoRef.current || scanning) return;
    const camera = ++cameraSession.current;
    setScanning(true);
    try {
      const controller = await startScanning(videoRef.current, (detected) => {
        if (camera !== cameraSession.current) return;
        changeCode(detected);
        stopCamera();
        lookupMutation.mutate({ rawCode: detected, session: lookupSession.current });
      });
      if (camera !== cameraSession.current) {
        controller.stop();
        return;
      }
      stopCameraRef.current = () => controller.stop();
    } catch {
      if (camera !== cameraSession.current) return;
      toast.error("카메라를 시작할 수 없습니다. 바코드 번호를 직접 입력해 주세요.");
      setScanning(false);
    }
  };

  const lookingUp =
    lookupMutation.isPending && lookupMutation.variables?.session === lookupSession.current;
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim() || lookingUp) return;
    stopCamera();
    changeCode(code);
    lookupMutation.mutate({ rawCode: code, session: lookupSession.current });
  };

  const suggestedName =
    localProduct?.name ?? lookup?.external_suggestion?.name ?? aiInfo?.name_ko ?? code;

  const skuMetrics = localProduct?.sku_summaries?.find((s) => s.sku_id === match?.sku_id)?.metrics;
  const storePriceNum = useMemo(() => {
    const n = Number(storePrice);
    return storePrice.trim() && Number.isFinite(n) && n > 0 ? n : null;
  }, [storePrice]);

  const buyVerdict = useMemo(() => {
    if (storePriceNum === null) return null;
    const median = paid?.sample_count && !basis.isError ? Number(paid.median_price) : null;
    const stock =
      skuMetrics?.in_stock_count != null ? ` · 현재 ${skuMetrics.in_stock_count}병 보유` : "";

    if (median && Number.isFinite(median) && median > 0) {
      const diffPct = Math.round(((storePriceNum - median) / median) * 100);
      const diffKrw = storePriceNum - median;
      if (diffPct <= -10) {
        return {
          tone: "success" as const,
          badge: `같은 규격 중앙값보다 ${Math.abs(diffPct)}% 저렴`,
          detail: `유료 구매 중앙값(${formatMoney(median, { short: true })}) 대비 ${formatMoney(Math.abs(diffKrw), { short: true })} 절약${stock}`,
        };
      }
      if (diffPct <= 5) {
        return {
          tone: "accent" as const,
          badge: diffPct < 0 ? `${Math.abs(diffPct)}% 저렴` : `중앙값 수준 (+${diffPct}%)`,
          detail: `유료 구매 중앙값(${formatMoney(median, { short: true })})와 비슷합니다${stock}`,
        };
      }
      return {
        tone: "warn" as const,
        badge: `같은 규격 중앙값보다 ${diffPct}% 비쌈`,
        detail: `유료 구매 중앙값(${formatMoney(median, { short: true })}) 대비 +${formatMoney(diffKrw, { short: true })}${stock}`,
      };
    }

    if (match && (basis.isPending || basis.isError)) return null;
    const range = matchedRange(aiInfo, volume);
    if (!range) return null;
    const { min: minP, max: maxP } = range;
    if (storePriceNum < minP) {
      return {
        tone: "success" as const,
        badge: "확인 가격 하단 미만",
        detail: `확인 가격(${formatMoney(minP, { short: true })} ~ ${formatMoney(maxP, { short: true })})보다 저렴합니다`,
      };
    }
    if (storePriceNum > maxP) {
      return {
        tone: "warn" as const,
        badge: "확인 가격 상단 초과",
        detail: `확인 가격 상단(${formatMoney(maxP, { short: true })})보다 높습니다`,
      };
    }
    return {
      tone: "accent" as const,
      badge: "확인 가격 범위 안",
      detail: `확인 가격(${formatMoney(minP, { short: true })} ~ ${formatMoney(maxP, { short: true })}) 안에 있습니다`,
    };
  }, [storePriceNum, skuMetrics, aiInfo, volume, paid, basis.isError, basis.isPending, match]);

  return (
    <Drawer
      open={open}
      onOpenChange={onOpenChange}
      title="매장 바코드 스캔 · 빠른 비교"
      description="매장에서 병 바코드를 스캔해 과거 구매가·보유 재고·시세를 즉시 확인합니다."
    >
      <div className="space-y-4">
        <div className="relative overflow-hidden rounded-2xl border border-[var(--border)] bg-black/80">
          <video
            ref={videoRef}
            muted
            playsInline
            className={scanning ? "h-48 w-full object-cover" : "hidden"}
          />
          {scanning && (
            <Button
              size="sm"
              variant="secondary"
              onClick={stopCamera}
              className="absolute top-2.5 right-2.5 bg-black/70 text-white hover:bg-black/90"
            >
              <X className="h-3.5 w-3.5" />
              스캔 중지
            </Button>
          )}
          {!scanning && (
            <div className="flex flex-col items-center justify-center gap-2 py-6 text-center">
              <ScanBarcode className="h-8 w-8 text-[var(--accent)]" />
              <Button variant="secondary" size="sm" onClick={() => void startCamera()}>
                <Camera className="h-4 w-4" />
                카메라 스캔 시작
              </Button>
            </div>
          )}
        </div>

        <form onSubmit={handleSubmit} className="flex gap-2">
          <div className="flex-1">
            <FieldLabel htmlFor="barcode-input">바코드 직접 입력</FieldLabel>
            <Input
              id="barcode-input"
              value={code}
              onChange={(e) => changeCode(e.target.value)}
              placeholder="예: 8801007051234"
            />
          </div>
          <Button type="submit" variant="primary" loading={lookingUp} className="self-end">
            조회
          </Button>
        </form>

        {lookup && (
          <div className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/60 p-4">
            {lookup.source === "local" && localProduct ? (
              <>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Badge tone="success">내 술장 보유/기록 있음</Badge>
                    <p className="text-xs text-[var(--ink-muted)]">
                      {formatVolume(match?.volume_ml)} 규격 기준
                    </p>
                    <h3 className="font-display mt-1 text-lg font-bold">{localProduct.name}</h3>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      onOpenChange(false);
                      navigate(`/cellar/${localProduct.id}`);
                    }}
                  >
                    상세 보기
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-2 text-center">
                  <div className="rounded-xl bg-[var(--surface)] p-2.5">
                    <p className="text-[11px] text-[var(--ink-muted)]">현재 보유</p>
                    <p className="tabular-nums text-sm font-bold">
                      {skuMetrics?.in_stock_count ?? "—"}병
                    </p>
                  </div>
                  <div className="rounded-xl bg-[var(--surface)] p-2.5">
                    <p className="text-[11px] text-[var(--ink-muted)]">내 평점</p>
                    <p className="tabular-nums text-sm font-bold">
                      {formatRating(localProduct.effective_rating)}
                    </p>
                  </div>
                </div>
              </>
            ) : lookup.source === "external" && lookup.external_suggestion ? (
              <>
                <Badge tone="accent">Open Food Facts 매칭</Badge>
                {safeHttpUrl(lookup.external_suggestion.source_url) && (
                  <a
                    className="inline-flex min-h-11 items-center px-2 text-xs underline"
                    href={safeHttpUrl(lookup.external_suggestion.source_url) ?? undefined}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    출처 확인
                  </a>
                )}
                <p className="font-display text-base font-bold">
                  {lookup.external_suggestion.name || "이름 미상"}
                </p>
                <p className="text-xs text-[var(--ink-muted)]">
                  {lookup.external_suggestion.brand} · {lookup.external_suggestion.quantity_text}
                </p>
              </>
            ) : (
              <div>
                <Badge>미등록 바코드</Badge>
                <p className="mt-1 text-xs text-[var(--ink-muted)]">
                  {lookup.is_rcn
                    ? "매장 내부용 코드로 내 술장에서만 찾았습니다."
                    : "내 술장에서 찾지 못했습니다. 외부 정보는 확인되지 않았습니다."}
                </p>
              </div>
            )}

            {match ? (
              <PurchaseBasisCard query={basis} skuId={match.sku_id} volume={match.volume_ml} />
            ) : (
              <div>
                <FieldLabel htmlFor="store-volume" hint="시세 비교에 사용">
                  매장 규격 (ml)
                </FieldLabel>
                <Input
                  id="store-volume"
                  type="number"
                  min={1}
                  max={100000}
                  value={manualVolume}
                  placeholder="병에 적힌 용량"
                  onChange={(e) => {
                    lookupSession.current += 1;
                    setManualVolume(e.target.value);
                    setAiInfo(null);
                  }}
                />
              </div>
            )}
            <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3">
              <FieldLabel htmlFor="store-price-input" hint="사도 될까? 즉석 비교">
                매장 판매가 (원)
              </FieldLabel>
              <Input
                id="store-price-input"
                type="number"
                min={0}
                value={storePrice}
                onChange={(e) => setStorePrice(e.target.value)}
                placeholder="예: 129000"
              />
              {buyVerdict && (
                <div className="mt-2 space-y-1">
                  <Badge tone={buyVerdict.tone}>{buyVerdict.badge}</Badge>
                  <p className="text-xs text-[var(--ink-muted)]">{buyVerdict.detail}</p>
                </div>
              )}
              {storePriceNum !== null && !buyVerdict && (
                <p className="mt-1.5 text-[11px] text-[var(--ink-muted)]">
                  {match && basis.isError
                    ? "구매 이력 조회에 실패해 비교를 보류합니다."
                    : match && basis.isPending
                      ? "구매 이력을 확인하고 있습니다."
                      : aiInfo
                        ? "동일 규격의 출처와 가격 범위를 확인할 수 없어 비교를 보류합니다."
                        : !volume
                          ? "매장 규격을 입력한 뒤 AI 시세를 확인하세요."
                          : "같은 규격의 비교 가능한 실구매가가 없습니다."}
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <Button
                size="sm"
                variant="secondary"
                loading={
                  aiLookupMutation.isPending &&
                  aiLookupMutation.variables?.session === lookupSession.current
                }
                onClick={() =>
                  aiLookupMutation.mutate({
                    query: productLookupQuery(
                      suggestedName,
                      localProduct?.vintage,
                      localProduct?.age_years,
                    ),
                    volume,
                    session: lookupSession.current,
                  })
                }
              >
                <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                AI 시세·정보 조회
              </Button>
              <Button
                size="sm"
                variant="secondary"
                loading={wishMutation.isPending}
                onClick={() => wishMutation.mutate(suggestedName)}
              >
                <Heart className="h-3.5 w-3.5" />
                위시 담기
              </Button>
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  onOpenChange(false);
                  onRegisterPrefill({
                    name: suggestedName,
                    barcode: lookup.barcode,
                    volume_ml: volume ?? aiInfo?.volume_ml ?? null,
                    ...(match && {
                      existingProductId: match.product_id,
                      existingSkuId: match.sku_id,
                    }),
                    ...(storePrice.trim() && { unitPaidPrice: storePrice }),
                    abv: aiInfo?.abv ?? null,
                    country: aiInfo?.country ?? null,
                  });
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                바로 등록
              </Button>
            </div>
          </div>
        )}

        {aiInfo && (
          <div className="space-y-2 rounded-2xl border border-[var(--accent)]/40 bg-[var(--accent-soft)] p-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-[var(--accent)]">
                AI 시세 · 정보 요약 ({aiInfo.provider})
              </p>
            </div>
            <MarketEvidence info={aiInfo} volumeMl={volume} />
          </div>
        )}
      </div>
    </Drawer>
  );
}
