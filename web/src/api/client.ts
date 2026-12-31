/**
 * v2.0 타입 안전 REST API 클라이언트.
 *
 * - 서버 단일 진실 원천 (쿠키 세션 + X-CSRF-Token double-submit)
 * - RFC 9457 Problem Details 오류 파싱 (`ApiError`)
 * - 멀티파트 이미지 업로드 + ETag 캐시 썸네일 URL 도우미
 */

import type { components } from "./schema";

export type Schemas = components["schemas"];

export type User = Schemas["UserOut"];
export type LoginResponse = Schemas["LoginResponse"];
export type SetupStatus = Schemas["SetupStatus"];
export type HealthResponse = Schemas["HealthResponse"];

export type CategoryNode = Schemas["CategoryNodeOut"];
export type CategoryTree = Schemas["CategoryTreeOut"];
export type TagItem = Schemas["TagOut"];
export type StorageLocationItem = Schemas["StorageLocationOut"];
export type ProducerItem = Schemas["ProducerOut"];
export type VendorItem = Schemas["VendorOut"];

export type ProductItem = Schemas["ProductOut"];
export type ProductPage = Schemas["ProductPage"];
export type PurchaseBasis = Schemas["PurchaseBasisOut"];
export type SimilarProductItem = Schemas["SimilarProductOut"];
export type ProductMetrics = Schemas["ProductMetricsOut"];
export type SkuItem = Schemas["SkuOut"];
export type PurchaseItem = Schemas["PurchaseOut"];
export type BottleItem = Schemas["sooljang__api__schemas__tasting__BottleOut"];
export type DrinkableBottleItem = Schemas["DrinkableBottleOut"];
export type TastingItem = Schemas["TastingOut"];
export type HistoryKind = "purchases" | "bottles" | "tastings";
export type HistoryItem = Schemas["HistoryEventOut"];
export type TastingPage = Schemas["TastingPageOut"];
export type TastingSummary = Schemas["TastingSummaryOut"];
export type TastingCalendarDay = Schemas["TastingCalendarDay"];
export type TaxonomyOut = Schemas["TaxonomyOut"];
export type AttachmentItem = Schemas["AttachmentOut"];
export type ProductGalleryData = Schemas["ProductGalleryOut"];
/** 대표 이미지 또는 내 사진. 대표 이미지에는 출처가, 시음 사진에는 마신 날이 있다. */
export type GalleryItem = AttachmentItem & Partial<Pick<Schemas["GalleryPhotoOut"], "tasted_on">>;
export type CoverSearch = Schemas["CoverSearchOut"];
export type CoverCandidate = Schemas["CoverCandidateOut"];
export type WishlistItem = Schemas["WishlistOut"];
export type WishlistConvertResult = Schemas["WishlistConvertResult"];
export type QualityReport = Schemas["QualityReportOut"];
export type BarcodeLookup = Schemas["BarcodeLookupOut"];

export type StatsSummary = Schemas["StatsSummaryOut"];
export type CategoryStat = Schemas["CategoryStatOut"];
export type RankingsOut = Schemas["RankingsOut"];
export type TimeSeriesPoint = Schemas["TimeSeriesPointOut"];
export type PivotCell = Schemas["PivotCellOut"];
export type FlavorProfile = Schemas["FlavorProfileOut"];
export type PeriodInsights = Schemas["PeriodInsightsOut"];
export type RebuyCandidateItem = Schemas["RebuyCandidateOut"];
export type SavedView = Schemas["SavedViewOut"];
export type ImportAnalysis = Schemas["ImportAnalysis"];
export type ImportCommitResult = Schemas["ImportCommitResult"];

export type ProviderKind = Schemas["ProviderKind"];
export type ProviderStatus = Schemas["ProviderStatusOut"];
export type AiSettingsOverview = Schemas["AiSettingsOverviewOut"];
export type ProviderTestResult = Schemas["ProviderTestOut"];
export type ProviderModels = Schemas["ProviderModelsOut"];
export type DuplicateProductCandidateOut = Schemas["DuplicateProductCandidateOut"];
export type IntakeExtractResult = Schemas["IntakeExtractOut"];
export type SommelierResponse = Schemas["SommelierResponseOut"];
export type ProductLookupResult = Schemas["ProductLookupOut"];
export type FlavorSuggestResult = Schemas["FlavorSuggestOut"];

export interface FieldError {
  field: string;
  code: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly type: string;
  readonly title: string;
  readonly detail: string;
  readonly errors: FieldError[];

  constructor(params: {
    status: number;
    type?: string;
    title?: string;
    detail?: string;
    errors?: FieldError[];
  }) {
    const detail = params.detail || params.title || `요청 실패 (HTTP ${params.status})`;
    super(detail);
    this.name = "ApiError";
    this.status = params.status;
    this.type = params.type ?? "about:blank";
    this.title = params.title ?? "요청 오류";
    this.detail = detail;
    this.errors = params.errors ?? [];
  }
}

const API_BASE = "/api/v1";
const CSRF_COOKIE_NAME = "sooljang_csrf";

let readingSnapshot = false;

export function setReadOnlySnapshot(locked: boolean) {
  readingSnapshot = locked;
}

let memoryCsrfToken: string | null = null;
let unauthorizedListener: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  memoryCsrfToken = token;
}

export function setUnauthorizedListener(listener: (() => void) | null): void {
  unauthorizedListener = listener;
}

export function readCsrfToken(): string | null {
  if (typeof document !== "undefined") {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (const part of cookies) {
      const [rawKey, ...rest] = part.trim().split("=");
      if (rawKey === CSRF_COOKIE_NAME) {
        const val = decodeURIComponent(rest.join("="));
        if (val) return val;
      }
    }
  }
  return memoryCsrfToken;
}

export function attachmentUrl(
  attachmentId: string | null | undefined,
  size: "thumb" | "medium" | "original" = "medium",
): string | null {
  if (!attachmentId) return null;
  return `${API_BASE}/attachments/${attachmentId}/content?size=${size}`;
}

export function buildQuery(params?: Record<string, unknown>): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    sp.set(key, String(value));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

async function request<T>(
  method: string,
  path: string,
  options?: {
    body?: unknown;
    formData?: FormData;
    params?: Record<string, unknown>;
    signal?: AbortSignal;
    suppressUnauthorized?: boolean;
    idempotencyKey?: string | undefined;
  },
): Promise<T> {
  const url = `${API_BASE}${path}${buildQuery(options?.params)}`;
  const headers = new Headers();
  headers.set("Accept", "application/json");

  let body: BodyInit | undefined;
  if (options?.formData) {
    body = options.formData;
  } else if (options?.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    if (readingSnapshot || (typeof navigator !== "undefined" && navigator.onLine === false)) {
      throw new ApiError({
        status: 0,
        detail: "오프라인입니다. 연결을 복구한 뒤 직접 다시 저장해 주세요.",
      });
    }
    if (options?.idempotencyKey) headers.set("Idempotency-Key", options.idempotencyKey);
    const csrf = readCsrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }

  const init: RequestInit = {
    method,
    headers,
    credentials: "same-origin",
  };
  if (body !== undefined) init.body = body;
  if (options?.signal !== undefined) init.signal = options.signal;

  const res = await fetch(url, init);
  if (res.status === 204) {
    return undefined as T;
  }

  const contentType = res.headers.get("content-type") ?? "";
  const isJson = contentType.includes("json");
  const payload = isJson ? await res.json().catch(() => null) : await res.text().catch(() => "");

  if (res.ok && (!isJson || payload === null)) {
    // 프록시의 200 HTML 또는 본문 중단을 쓰기 완료로 처리하면 재시도 키가 사라진다.
    throw new ApiError({
      status: 0,
      detail: "응답 내용을 확인하지 못했습니다. 같은 요청으로 다시 확인하세요.",
    });
  }

  if (!res.ok) {
    if (res.status === 401 && !options?.suppressUnauthorized && unauthorizedListener) {
      unauthorizedListener();
    }
    if (payload && typeof payload === "object") {
      const obj = payload as Record<string, unknown>;
      throw new ApiError({
        status: res.status,
        type: typeof obj.type === "string" ? obj.type : "about:blank",
        title: typeof obj.title === "string" ? obj.title : "요청 오류",
        detail: typeof obj.detail === "string" ? obj.detail : `요청 실패 (HTTP ${res.status})`,
        errors: Array.isArray(obj.errors) ? (obj.errors as FieldError[]) : [],
      });
    }
    throw new ApiError({ status: res.status, detail: String(payload || res.statusText) });
  }

  return payload as T;
}

export const api = {
  // --- Auth & Health ---
  health: () => request<HealthResponse>("GET", "/health", { suppressUnauthorized: true }),
  setupStatus: () => request<SetupStatus>("GET", "/auth/setup", { suppressUnauthorized: true }),
  setup: async (body: Schemas["SetupRequest"]) => {
    const res = await request<LoginResponse>("POST", "/auth/setup", {
      body,
      suppressUnauthorized: true,
    });
    setCsrfToken(res.csrf_token);
    return res;
  },
  login: async (body: Schemas["LoginRequest"]) => {
    const res = await request<LoginResponse>("POST", "/auth/login", {
      body,
      suppressUnauthorized: true,
    });
    setCsrfToken(res.csrf_token);
    return res;
  },
  logout: async () => {
    await request<void>("POST", "/auth/logout", { suppressUnauthorized: true });
    setCsrfToken(null);
  },
  me: () => request<User>("GET", "/auth/me", { suppressUnauthorized: true }),
  updateProfile: (display_name: string) =>
    request<User>("PATCH", "/auth/me", { body: { display_name } }),
  changePassword: (current_password: string, new_password: string) =>
    request<void>("POST", "/auth/password", { body: { current_password, new_password } }),

  // --- Products & SKUs ---
  listProducts: (params?: Record<string, unknown>) =>
    request<ProductPage>("GET", "/products", params ? { params } : undefined),
  getProduct: (id: string) => request<ProductItem>("GET", `/products/${id}`),
  createProduct: (body: Schemas["ProductCreate"], idempotencyKey?: string) =>
    request<ProductItem>("POST", "/products", { body, idempotencyKey }),
  updateProduct: (id: string, body: Schemas["ProductUpdate"]) =>
    request<ProductItem>("PATCH", `/products/${id}`, { body }),
  deleteProduct: (id: string, if_unmodified_since?: string) =>
    request<void>("DELETE", `/products/${id}`, { params: { if_unmodified_since } }),
  productPhotos: (id: string) => request<ProductGalleryData>("GET", `/products/${id}/photos`),
  findCover: (id: string) => request<CoverSearch>("POST", `/products/${id}/cover-search`),
  chooseCover: (id: string, body: Schemas["CoverChoice"]) =>
    request<AttachmentItem>("PUT", `/products/${id}/cover`, { body }),
  bulkUpdateProducts: (body: Schemas["ProductBulkUpdate"]) =>
    request<{ updated: number }>("POST", "/products/bulk-update", { body }),
  purchaseBasis: (id: string) => request<PurchaseBasis[]>("GET", `/products/${id}/purchase-basis`),
  rateRecommendation: (
    id: string,
    candidateId: string,
    feedback: Schemas["RecommendationVote"]["feedback"],
  ) =>
    request<Schemas["RecommendationFeedbackOut"]>(
      "PUT",
      `/products/${id}/similar/${candidateId}/feedback`,
      { body: { feedback } },
    ),
  similarProducts: (id: string, limit = 5) =>
    request<SimilarProductItem[]>("GET", `/products/${id}/similar`, { params: { limit } }),
  addSku: (productId: string, body: Schemas["SkuCreate"]) =>
    request<SkuItem>("POST", `/products/${productId}/skus`, { body }),
  updateSku: (skuId: string, body: Schemas["SkuUpdate"]) =>
    request<SkuItem>("PATCH", `/skus/${skuId}`, { body }),
  deleteSku: (skuId: string, if_unmodified_since?: string) =>
    request<void>("DELETE", `/skus/${skuId}`, { params: { if_unmodified_since } }),

  // --- Purchases & Vendors ---
  getPurchase: (id: string) => request<PurchaseItem>("GET", `/purchases/${id}`),
  listPurchases: (params?: Record<string, unknown>) =>
    request<PurchaseItem[]>("GET", "/purchases", params ? { params } : undefined),
  createPurchase: (body: Schemas["PurchaseCreate"], idempotencyKey?: string) =>
    request<PurchaseItem>("POST", "/purchases", { body, idempotencyKey }),
  updatePurchase: (id: string, body: Schemas["PurchaseUpdate"]) =>
    request<PurchaseItem>("PATCH", `/purchases/${id}`, { body }),
  deletePurchase: (id: string, if_unmodified_since?: string) =>
    request<void>("DELETE", `/purchases/${id}`, { params: { if_unmodified_since } }),
  splitPurchase: (id: string, body: Schemas["PurchaseSplit"]) =>
    request<PurchaseItem[]>("POST", `/purchases/${id}:split`, { body }),
  listPurchaseBottles: (id: string) => request<BottleItem[]>("GET", `/purchases/${id}/bottles`),

  listVendors: () => request<VendorItem[]>("GET", "/vendors"),
  createVendor: (body: Schemas["VendorCreate"]) =>
    request<VendorItem>("POST", "/vendors", { body }),
  updateVendor: (id: string, body: Schemas["VendorUpdate"]) =>
    request<VendorItem>("PATCH", `/vendors/${id}`, { body }),
  deleteVendor: (id: string) => request<void>("DELETE", `/vendors/${id}`),
  mergeVendor: (id: string, target_id: string) =>
    request<{ moved_purchases: number }>("POST", `/vendors/${id}/merge`, { body: { target_id } }),

  // --- Bottles & Tastings ---
  listDrinkableBottles: (params?: Record<string, unknown>) =>
    request<DrinkableBottleItem[]>("GET", "/bottles/drinkable", params ? { params } : undefined),
  listDrinkSoonBottles: (limit = 10) =>
    request<DrinkableBottleItem[]>("GET", "/bottles/drink-soon", { params: { limit } }),
  getBottle: (id: string) => request<BottleItem>("GET", `/bottles/${id}`),
  listBottles: (params?: Record<string, unknown>) =>
    request<BottleItem[]>("GET", "/bottles", params ? { params } : undefined),
  openBottle: (id: string, body: Schemas["OpenBottleRequest"] = {}) =>
    request<BottleItem>("POST", `/bottles/${id}:open`, { body }),
  finishBottle: (id: string, body: Schemas["FinishBottleRequest"] = {}) =>
    request<BottleItem>("POST", `/bottles/${id}:finish`, { body }),
  giftBottle: (id: string, body: Schemas["HandOverRequest"] = {}) =>
    request<BottleItem>("POST", `/bottles/${id}:gift`, { body }),
  sellBottle: (id: string, body: Schemas["HandOverRequest"] = {}) =>
    request<BottleItem>("POST", `/bottles/${id}:sell`, { body }),
  reopenBottle: (id: string, if_unmodified_since?: string) =>
    request<BottleItem>("POST", `/bottles/${id}:reopen`, { params: { if_unmodified_since } }),
  unopenBottle: (id: string, if_unmodified_since?: string) =>
    request<BottleItem>("POST", `/bottles/${id}:unopen`, { params: { if_unmodified_since } }),
  setRemaining: (id: string, body: Schemas["SetRemainingRequest"]) =>
    request<BottleItem>("POST", `/bottles/${id}:remaining`, { body }),
  moveBottleLocation: (
    id: string,
    storage_location_id: string | null,
    if_unmodified_since?: string,
  ) =>
    request<BottleItem>("PATCH", `/bottles/${id}/location`, {
      body: { storage_location_id, if_unmodified_since },
    }),

  listTastings: (params?: Record<string, unknown>) =>
    request<TastingPage>("GET", "/tastings", params ? { params } : undefined),
  createTasting: (body: Schemas["TastingCreate"], idempotencyKey?: string) =>
    request<TastingItem>("POST", "/tastings", { body, idempotencyKey }),
  updateTasting: (id: string, body: Schemas["TastingUpdate"]) =>
    request<TastingItem>("PATCH", `/tastings/${id}`, { body }),
  deleteTasting: (id: string, if_unmodified_since?: string) =>
    request<void>("DELETE", `/tastings/${id}`, { params: { if_unmodified_since } }),
  listDeletedTastings: (offset = 0, limit = 100) =>
    request<TastingItem[]>("GET", "/tastings/deleted", { params: { offset, limit } }),
  restoreTasting: (id: string, if_unmodified_since?: string) =>
    request<TastingItem>("POST", `/tastings/${id}/restore`, { params: { if_unmodified_since } }),
  recordHistory: (kind: HistoryKind, id: string) =>
    request<HistoryItem[]>("GET", `/${kind}/${id}/history`, { params: { detailed: true } }),
  revertTasting: (id: string, eventId: string, body: Schemas["RevertTastingRequest"]) =>
    request<TastingItem>("POST", `/tastings/${id}/history/${eventId}/revert`, { body }),
  tastingSummary: (params?: Record<string, unknown>) =>
    request<TastingSummary>("GET", "/tastings/summary", params ? { params } : undefined),
  tastingCalendar: (month: string) =>
    request<TastingCalendarDay[]>("GET", "/tastings/calendar", { params: { month } }),
  tastingTaxonomy: () => request<TaxonomyOut>("GET", "/tastings/taxonomy"),

  // --- Taxonomy & Reference ---
  listCategories: () => request<CategoryTree>("GET", "/categories"),
  createCategory: (body: Schemas["CategoryCreate"]) =>
    request<CategoryNode>("POST", "/categories", { body }),
  updateCategory: (id: string, body: Schemas["CategoryUpdate"]) =>
    request<CategoryNode>("PATCH", `/categories/${id}`, { body }),
  deleteCategory: (id: string, params?: Record<string, unknown>) =>
    request<CategoryTree>("DELETE", `/categories/${id}`, params ? { params } : undefined),
  resetCategorySeed: () => request<CategoryTree>("POST", "/categories:reset-seed"),

  listTags: () => request<TagItem[]>("GET", "/tags"),
  createTag: (body: Schemas["TagCreate"]) => request<TagItem>("POST", "/tags", { body }),
  updateTag: (id: string, body: Schemas["TagUpdate"]) =>
    request<TagItem>("PATCH", `/tags/${id}`, { body }),
  deleteTag: (id: string) => request<void>("DELETE", `/tags/${id}`),

  listStorageLocations: () => request<StorageLocationItem[]>("GET", "/storage-locations"),
  createStorageLocation: (body: Schemas["StorageLocationCreate"]) =>
    request<StorageLocationItem>("POST", "/storage-locations", { body }),
  updateStorageLocation: (id: string, body: Schemas["StorageLocationUpdate"]) =>
    request<StorageLocationItem>("PATCH", `/storage-locations/${id}`, { body }),
  deleteStorageLocation: (id: string) => request<void>("DELETE", `/storage-locations/${id}`),

  listProducers: () => request<ProducerItem[]>("GET", "/producers"),
  createProducer: (body: Schemas["ProducerCreate"]) =>
    request<ProducerItem>("POST", "/producers", { body }),
  deleteProducer: (id: string) => request<void>("DELETE", `/producers/${id}`),
  mergeProducer: (id: string, target_id: string) =>
    request<{ moved_products: number }>("POST", `/producers/${id}/merge`, {
      body: { target_id },
    }),

  // --- Wishlist, Barcode, Attachments, Quality, Import ---
  listWishlist: (params?: Record<string, unknown>) =>
    request<WishlistItem[]>("GET", "/wishlist", params ? { params } : undefined),
  createWishlist: (body: Schemas["WishlistCreate"]) =>
    request<WishlistItem>("POST", "/wishlist", { body }),
  updateWishlist: (id: string, body: Schemas["WishlistUpdate"]) =>
    request<WishlistItem>("PATCH", `/wishlist/${id}`, { body }),
  deleteWishlist: (id: string) => request<void>("DELETE", `/wishlist/${id}`),
  convertWishlist: (id: string, body: Schemas["WishlistConvertRequest"]) =>
    request<WishlistConvertResult>("POST", `/wishlist/${id}/convert`, { body }),

  lookupBarcode: (code: string) =>
    request<BarcodeLookup>("GET", `/barcodes/${encodeURIComponent(code)}`),

  listAttachments: (params: Record<string, unknown>) =>
    request<AttachmentItem[]>("GET", "/attachments", { params }),
  uploadAttachment: (formData: FormData) =>
    request<AttachmentItem>("POST", "/attachments", { formData }),
  deleteAttachment: (id: string) => request<void>("DELETE", `/attachments/${id}`),

  backupStatus: () => request<Schemas["BackupStatusOut"]>("GET", "/backup/status"),
  qualityReport: (params?: Record<string, unknown>) =>
    request<QualityReport>("GET", "/quality", params ? { params } : undefined),
  exportCellar: async (params: Record<string, unknown>) => {
    if (readingSnapshot || !navigator.onLine)
      throw new ApiError({ status: 0, detail: "전체 CSV는 온라인에서 내려받을 수 있습니다." });
    const res = await fetch(`${API_BASE}/exports/cellar.csv${buildQuery(params)}`, {
      credentials: "same-origin",
      headers: { Accept: "text/csv" },
    });
    if (res.status === 401) unauthorizedListener?.();
    if (!res.ok || !res.headers.get("content-type")?.startsWith("text/csv")) {
      throw new ApiError({ status: res.status, detail: "셀러 전체 내보내기에 실패했습니다." });
    }
    return { blob: await res.blob(), rows: Number(res.headers.get("X-Row-Count")) };
  },

  analyzeLegacyCsv: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ImportAnalysis>("POST", "/imports/legacy:analyze", { formData: fd });
  },
  commitLegacyCsv: (file: File, digest?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    if (digest) fd.append("file_sha256", digest);
    return request<ImportCommitResult>("POST", "/imports/legacy:commit", { formData: fd });
  },

  // --- Stats & Insights ---
  statsSummary: () => request<StatsSummary>("GET", "/stats/summary"),
  statsByCategory: (include_children = false, params?: Record<string, unknown>) =>
    request<CategoryStat[]>("GET", "/stats/by-category", {
      params: { ...params, include_children },
    }),
  statsRankings: (limit = 10) =>
    request<RankingsOut>("GET", "/stats/rankings", { params: { limit } }),
  statsTimeseries: (params?: Record<string, unknown>) =>
    request<TimeSeriesPoint[]>("GET", "/stats/timeseries", params ? { params } : undefined),
  statsFlavors: () => request<FlavorProfile>("GET", "/stats/flavors"),
  statsInsights: (params?: Record<string, unknown>) =>
    request<PeriodInsights>("GET", "/stats/insights", params ? { params } : undefined),
  statsPivot: (body: Schemas["PivotRequest"]) =>
    request<PivotCell[]>("POST", "/stats/pivot", { body }),
  statsRebuyCandidates: (limit = 8) =>
    request<RebuyCandidateItem[]>("GET", "/stats/rebuy-candidates", { params: { limit } }),
  exportCollectionUrl: (format: "json" | "csv") =>
    `${API_BASE}/exports/collection?format=${format}`,

  // --- AI & Search Settings + 4 AI Assistants ---
  aiSettings: () => request<AiSettingsOverview>("GET", "/ai/settings"),
  upsertAiSetting: (provider: ProviderKind, body: Schemas["ProviderSettingUpsert"]) =>
    request<ProviderStatus>("PUT", `/ai/settings/${provider}`, { body }),
  deleteAiSetting: (provider: ProviderKind) => request<void>("DELETE", `/ai/settings/${provider}`),
  listAiModels: (provider: ProviderKind) =>
    request<ProviderModels>("GET", `/ai/settings/${provider}/models`),
  testAiSetting: (provider: ProviderKind, model?: string | null) =>
    request<ProviderTestResult>(
      "POST",
      `/ai/settings/${provider}/test`,
      model ? { body: { model } } : undefined,
    ),
  aiExtractIntake: (formData: FormData) =>
    request<IntakeExtractResult>("POST", "/ai/extract-intake", { formData }),
  aiSommelier: (body: Schemas["SommelierRequest"]) =>
    request<SommelierResponse>("POST", "/ai/sommelier", { body }),
  aiLookupProduct: (body: Schemas["ProductLookupRequest"]) =>
    request<ProductLookupResult>("POST", "/ai/lookup-product", { body }),
  aiSuggestFlavors: (body: Schemas["FlavorSuggestRequest"]) =>
    request<FlavorSuggestResult>("POST", "/ai/suggest-flavors", { body }),
};
