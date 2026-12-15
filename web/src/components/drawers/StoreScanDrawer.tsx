import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Camera, ExternalLink, Heart, Plus, ScanBarcode, Sparkles, X } from "lucide-react";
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
import { Drawer } from "@/components/ui/ModalDrawer";
import { Badge, Button, FieldLabel, Input } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/Toast";
import { formatMoney, formatRating, safeHttpUrl } from "@/format";

export function StoreScanDrawer({
  open,
  onOpenChange,
  onRegisterPrefill,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRegisterPrefill: (prefill: {
    name?: string | null;
    barcode?: string | null;
    volume_ml?: number | null;
    abv?: string | null;
    country?: string | null;
  }) => void;
}) {
  const toast = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stopCameraRef = useRef<(() => void) | null>(null);
  const openRef = useRef(open);
  openRef.current = open;

  const [scanning, setScanning] = useState(false);
  const [code, setCode] = useState("");
  const [storePrice, setStorePrice] = useState("");
  const [lookup, setLookup] = useState<BarcodeLookup | null>(null);
  const [localProduct, setLocalProduct] = useState<ProductItem | null>(null);
  const [aiInfo, setAiInfo] = useState<ProductLookupResult | null>(null);

  const stopCamera = () => {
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
      stopCameraRef.current?.();
      stopCameraRef.current = null;
    };
  }, [open]);

  const lookupMutation = useMutation({
    mutationFn: async (rawCode: string) => {
      const res = await api.lookupBarcode(rawCode.trim());
      let prod: ProductItem | null = null;
      if (res.source === "local" && res.local_match) {
        prod = await api.getProduct(res.local_match.product_id);
      }
      return { res, prod };
    },
    onSuccess: ({ res, prod }) => {
      setLookup(res);
      setLocalProduct(prod);
      setAiInfo(null);
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "바코드 조회에 실패했습니다");
    },
  });

  const aiLookupMutation = useMutation({
    mutationFn: (query: string) => api.aiLookupProduct({ query, use_web_search: true }),
    onSuccess: (res) => setAiInfo(res),
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.detail : "AI 시세 조회에 실패했습니다");
    },
  });

  const wishMutation = useMutation({
    mutationFn: (name: string) => api.createWishlist({ name, currency: "KRW" }),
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
    setScanning(true);
    try {
      const controller = await startScanning(videoRef.current, (detected) => {
        setCode(detected);
        stopCameraRef.current?.();
        stopCameraRef.current = null;
        setScanning(false);
        lookupMutation.mutate(detected);
      });
      if (!openRef.current) {
        controller.stop();
        setScanning(false);
        return;
      }
      stopCameraRef.current = () => controller.stop();
    } catch {
      toast.error("카메라를 시작할 수 없습니다. 바코드 번호를 직접 입력해 주세요.");
      setScanning(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim() || lookupMutation.isPending) return;
    lookupMutation.mutate(code);
  };

  const suggestedName =
    localProduct?.name ?? lookup?.external_suggestion?.name ?? aiInfo?.name_ko ?? code;

  const storePriceNum = useMemo(() => {
    const n = Number(storePrice);
    return storePrice.trim() && Number.isFinite(n) && n > 0 ? n : null;
  }, [storePrice]);

  const buyVerdict = useMemo(() => {
    if (storePriceNum === null) return null;
    const avgPaid = localProduct?.metrics?.avg_paid_price
      ? Number(localProduct.metrics.avg_paid_price)
      : null;
    const inStock = localProduct?.metrics?.in_stock_count ?? 0;

    if (avgPaid && Number.isFinite(avgPaid) && avgPaid > 0) {
      const diffPct = Math.round(((storePriceNum - avgPaid) / avgPaid) * 100);
      const diffKrw = storePriceNum - avgPaid;
      if (diffPct <= -10) {
        return {
          tone: "success" as const,
          badge: `내 평단가보다 ${Math.abs(diffPct)}% 저렴`,
          detail: `내 실평단가(${formatMoney(avgPaid, { short: true })}) 대비 ${formatMoney(Math.abs(diffKrw), { short: true })} 절약 · 현재 ${inStock}병 보유`,
        };
      }
      if (diffPct <= 5) {
        return {
          tone: "accent" as const,
          badge: diffPct < 0 ? `${Math.abs(diffPct)}% 저렴` : `평단가 수준 (+${diffPct}%)`,
          detail: `내 실평단가(${formatMoney(avgPaid, { short: true })})와 비슷합니다 · 현재 ${inStock}병 보유`,
        };
      }
      return {
        tone: "warn" as const,
        badge: `내 평단가보다 ${diffPct}% 비쌈`,
        detail: `내 실평단가(${formatMoney(avgPaid, { short: true })}) 대비 +${formatMoney(diffKrw, { short: true })} · 현재 ${inStock}병 보유`,
      };
    }

    const minP = aiInfo?.market_price_min_krw ? Number(aiInfo.market_price_min_krw) : null;
    const maxP = aiInfo?.market_price_max_krw ? Number(aiInfo.market_price_max_krw) : null;
    if (minP && storePriceNum < minP) {
      return {
        tone: "success" as const,
        badge: "AI 시세 하단 이하 · 매수 추천",
        detail: `예상 시세(${formatMoney(minP, { short: true })} ~ ${formatMoney(maxP, { short: true })})보다 저렴합니다`,
      };
    }
    if (maxP && storePriceNum > maxP) {
      return {
        tone: "warn" as const,
        badge: "AI 시세 상단 초과",
        detail: `예상 시세 상단(${formatMoney(maxP, { short: true })})보다 높습니다`,
      };
    }
    if (minP || maxP) {
      return {
        tone: "accent" as const,
        badge: "적정 시세 범위",
        detail: `예상 시세(${formatMoney(minP, { short: true })} ~ ${formatMoney(maxP, { short: true })}) 안에 있습니다`,
      };
    }
    return null;
  }, [storePriceNum, localProduct, aiInfo]);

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
              onChange={(e) => setCode(e.target.value)}
              placeholder="예: 8801007051234"
            />
          </div>
          <Button
            type="submit"
            variant="primary"
            loading={lookupMutation.isPending}
            className="self-end"
          >
            조회
          </Button>
        </form>

        {lookup && (
          <div className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)]/60 p-4">
            {lookup.source === "local" && localProduct ? (
              <>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <Badge tone="success">내 술장 보유/기록 있음</Badge>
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
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-xl bg-[var(--surface)] p-2.5">
                    <p className="text-[11px] text-[var(--ink-muted)]">현재 보유</p>
                    <p className="tabular-nums text-sm font-bold">
                      {localProduct.metrics?.in_stock_count ?? 0}병
                    </p>
                  </div>
                  <div className="rounded-xl bg-[var(--surface)] p-2.5">
                    <p className="text-[11px] text-[var(--ink-muted)]">내 실평단가</p>
                    <p className="tabular-nums text-sm font-bold text-[var(--accent)]">
                      {formatMoney(localProduct.metrics?.avg_paid_price, { short: true })}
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
                  내 술장과 Open Food Facts 에 없는 바코드입니다.
                </p>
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
                  비교할 과거 구매가가 없습니다. 아래 &ldquo;AI 시세·정보 조회&rdquo;를 누르면
                  시세와 비교해 드립니다.
                </p>
              )}
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <Button
                size="sm"
                variant="secondary"
                loading={aiLookupMutation.isPending}
                onClick={() => aiLookupMutation.mutate(suggestedName)}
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
                    volume_ml: aiInfo?.volume_ml ?? null,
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
              {aiInfo.used_web_search && <Badge tone="accent">웹 검색 근거 포함</Badge>}
            </div>
            <p className="leading-relaxed text-[var(--ink)]">{aiInfo.summary}</p>
            {(aiInfo.market_price_min_krw || aiInfo.market_price_max_krw) && (
              <p className="tabular-nums font-medium">
                예상 시세: {formatMoney(aiInfo.market_price_min_krw, { short: true })} ~{" "}
                {formatMoney(aiInfo.market_price_max_krw, { short: true })}
              </p>
            )}
            {aiInfo.sources && aiInfo.sources.length > 0 && (
              <div className="space-y-1 border-t border-[var(--border)] pt-2">
                <p className="text-[11px] font-medium text-[var(--ink-muted)]">참고 출처</p>
                <ul className="space-y-1">
                  {aiInfo.sources.slice(0, 4).map((src) => {
                    const href = safeHttpUrl(src.url);
                    if (!href) return null;
                    return (
                      <li key={href}>
                        <a
                          href={href}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] text-[var(--accent)] hover:underline"
                        >
                          <ExternalLink className="h-3 w-3 shrink-0" />
                          <span className="truncate">{src.title || href}</span>
                        </a>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </Drawer>
  );
}
