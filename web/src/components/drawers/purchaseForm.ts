import { ApiError, api, type PurchaseItem, type Schemas } from "@/api/client";
import {
  convertedPaidPrice,
  FOREIGN_PRICE_MESSAGES,
  foreignPriceProblem,
} from "@/domain/purchaseFx";
import { todayLocal } from "@/format";

export function purchaseFields(purchase?: PurchaseItem) {
  return {
    vendorId: purchase?.vendor_id ?? "",
    newVendorName: "",
    purchasedOn: purchase ? (purchase.purchased_on ?? "") : todayLocal(),
    quantity: String(purchase?.quantity ?? 1),
    unitListPrice: purchase?.unit_list_price ?? "",
    unitPaidPrice: purchase?.unit_paid_price ?? "",
    isGift: false,
    useForeign: Boolean(purchase && purchase.currency !== "KRW"),
    currency: purchase?.currency && purchase.currency !== "KRW" ? purchase.currency : "JPY",
    fxRate: purchase?.fx_rate ?? "",
    foreignUnitPrice: purchase?.foreign_unit_price ?? "",
    discountNote: purchase?.discount_note ?? "",
  };
}
export type PurchaseFields = ReturnType<typeof purchaseFields>;

export function foreignAmount(fields: PurchaseFields) {
  const { isGift, useForeign, foreignUnitPrice, fxRate, currency, unitPaidPrice } = fields;
  if (!useForeign || isGift) return { converted: null, error: null };
  const converted = convertedPaidPrice(foreignUnitPrice, fxRate);
  const problem = foreignPriceProblem({
    currency,
    fxRate: fxRate || null,
    foreignUnitPrice: foreignUnitPrice || null,
    unitPaidPrice: unitPaidPrice || converted || null,
  });
  const error = problem
    ? FOREIGN_PRICE_MESSAGES[problem]
    : !foreignUnitPrice.trim()
      ? "외화 단가를 입력해 주세요."
      : !converted
        ? "0보다 큰 환율을 입력해 주세요."
        : null;
  return { converted, error };
}

export function purchaseValues(fields: PurchaseFields) {
  const { isGift, useForeign } = fields;
  const foreign = useForeign && !isGift;
  return {
    vendor_id: fields.vendorId || null,
    purchased_on: fields.purchasedOn || null,
    quantity: Number(fields.quantity),
    unit_list_price: fields.unitListPrice || null,
    unit_paid_price: isGift ? "0" : fields.unitPaidPrice || foreignAmount(fields).converted || null,
    currency: foreign ? fields.currency : "KRW",
    fx_rate: foreign ? fields.fxRate.trim() || null : null,
    foreign_unit_price: foreign ? fields.foreignUnitPrice.trim() || null : null,
    discount_note: fields.discountNote.trim() || null,
  };
}

export interface PurchaseProgress {
  product?: { id: string; name: string };
  sku?: { id: string; productId: string; volumeMl: number; barcode: string };
  vendor?: { id: string; name: string };
  request?: { key: string; body: Schemas["PurchaseCreate"] };
}

export interface PurchaseSteps {
  progress: PurchaseProgress;
  remember: (step: PurchaseProgress) => void;
  checkOwner: () => void;
}

export async function existingOrNewSku(
  steps: PurchaseSteps,
  productId: string,
  volumeMl: number,
  barcode: string,
  expectedId?: string,
) {
  steps.checkOwner();
  const previous = steps.progress.sku;
  if (
    previous &&
    previous.productId === productId &&
    previous.volumeMl === volumeMl &&
    previous.barcode === barcode &&
    (!expectedId || previous.id === expectedId)
  )
    return previous.id;
  const product = await api.getProduct(productId);
  const found = product.skus?.find((s) => s.volume_ml === volumeMl);
  if (expectedId && found?.id !== expectedId) {
    throw new ApiError({
      status: 409,
      detail: "스캔한 규격이 변경됐습니다. 바코드를 다시 확인해 주세요.",
    });
  }
  if (found && barcode && found.barcode && found.barcode !== barcode) {
    throw new ApiError({
      status: 409,
      detail: "같은 용량의 규격에 다른 바코드가 있습니다. 규격 정보를 확인해 주세요.",
    });
  }
  steps.checkOwner();
  const sku =
    found ?? (await api.addSku(productId, { volume_ml: volumeMl, barcode: barcode || null }));
  steps.remember({ sku: { id: sku.id, productId, volumeMl, barcode } });
  return sku.id;
}

export async function submitPurchase(
  steps: PurchaseSteps,
  key: string,
  skuId: string,
  fields: PurchaseFields,
) {
  const previous = steps.progress.request;
  steps.checkOwner();
  if (previous?.key === key) return api.createPurchase(previous.body, key);
  const name = fields.newVendorName.trim();
  const body = { ...purchaseValues(fields), sku_id: skuId, create_bottles: true };
  if (!body.vendor_id && name) {
    const vendor = steps.progress.vendor;
    if (vendor && vendor.name === name) body.vendor_id = vendor.id;
    else {
      const existing = (await api.listVendors()).find((v) => v.name === name);
      steps.checkOwner();
      const resolved =
        existing ?? (await api.createVendor({ name, kind: fields.isGift ? "gift" : "other" }));
      body.vendor_id = resolved.id;
      steps.remember({ vendor: { id: resolved.id, name } });
    }
  }
  steps.checkOwner();
  steps.remember({ request: { key, body } });
  return api.createPurchase(body, key);
}

export function dirtyFields<T extends object>(before: T, after: T): Partial<T> {
  const changes: Partial<T> = {};
  for (const key of Object.keys(after) as (keyof T)[]) {
    if (JSON.stringify(before[key]) !== JSON.stringify(after[key])) changes[key] = after[key];
  }
  return changes;
}
