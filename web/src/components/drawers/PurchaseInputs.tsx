import { useQuery } from "@tanstack/react-query";
import { Globe } from "lucide-react";
import { api } from "@/api/client";
import { Badge, FieldLabel, Input, SelectField } from "@/components/ui/primitives";
import { FOREIGN_CURRENCIES } from "@/domain/purchaseFx";
import { formatMoney } from "@/format";
import { foreignAmount, type PurchaseFields } from "./purchaseForm";

export function PurchaseInputs({
  values,
  update,
  intake = false,
  edit = false,
  converting = false,
}: {
  values: PurchaseFields;
  update: (values: Partial<PurchaseFields>) => void;
  intake?: boolean;
  edit?: boolean;
  converting?: boolean;
}) {
  const vendors = useQuery({ queryKey: ["vendors"], queryFn: () => api.listVendors() });
  const prefix = intake ? "intake" : "pu";
  const { converted, error } = foreignAmount(values);
  const currencies = Array.from(new Set([...FOREIGN_CURRENCIES, values.currency]));
  return (
    <>
      <div className={intake ? "grid grid-cols-2 gap-2" : ""}>
        <div>
          <FieldLabel htmlFor={`${prefix}-vendor`}>{intake ? "구매처 선택" : "구매처"}</FieldLabel>
          <SelectField
            id={`${prefix}-vendor`}
            value={values.vendorId}
            onChange={(e) => update({ vendorId: e.target.value, newVendorName: "" })}
          >
            <option value="">구매처 미지정</option>
            {vendors.data?.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </SelectField>
        </div>
        {intake && (
          <div>
            <FieldLabel htmlFor="intake-new-vendor">새 구매처명</FieldLabel>
            <Input
              id="intake-new-vendor"
              value={values.newVendorName}
              onChange={(e) => update({ newVendorName: e.target.value })}
              placeholder="목록에 없으면 입력"
              maxLength={200}
              disabled={Boolean(values.vendorId)}
            />
          </div>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2">
        <div>
          <FieldLabel htmlFor={`${prefix}-date`}>구매일</FieldLabel>
          <Input
            id={`${prefix}-date`}
            type="date"
            required={converting}
            value={values.purchasedOn}
            onChange={(e) => update({ purchasedOn: e.target.value })}
          />
        </div>
        <div>
          <FieldLabel htmlFor={`${prefix}-qty`}>병수</FieldLabel>
          <Input
            id={`${prefix}-qty`}
            type="number"
            min={1}
            max={converting ? 100 : 1000}
            required
            value={values.quantity}
            onChange={(e) => update({ quantity: e.target.value })}
          />
        </div>
      </div>
      {!values.isGift ? (
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <button
              type="button"
              onClick={() => update({ useForeign: !values.useForeign })}
              className="inline-flex min-h-11 items-center gap-1.5 text-xs font-medium text-[var(--accent)] hover:underline"
            >
              <Globe className="h-3.5 w-3.5" />
              {values.useForeign ? "원화(KRW)로 입력하기" : "외화 구매 (면세·해외직구) 입력"}
            </button>
            {converted && (
              <span className="tabular-nums text-xs font-semibold text-[var(--accent)]">
                환산 {formatMoney(converted)}
              </span>
            )}
          </div>
          {values.useForeign && (
            <div className="grid grid-cols-3 gap-2 rounded-xl border border-[var(--accent)]/30 bg-[var(--accent-soft)]/50 p-2.5">
              <div>
                <FieldLabel htmlFor={`${prefix}-currency`}>통화</FieldLabel>
                <SelectField
                  id={`${prefix}-currency`}
                  value={values.currency}
                  onChange={(e) => update({ currency: e.target.value, fxRate: "" })}
                >
                  {currencies.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </SelectField>
              </div>
              <div>
                <FieldLabel htmlFor={`${prefix}-fx-price`}>외화 단가</FieldLabel>
                <Input
                  id={`${prefix}-fx-price`}
                  type="number"
                  step="0.01"
                  min={0}
                  value={values.foreignUnitPrice}
                  onChange={(e) => update({ foreignUnitPrice: e.target.value })}
                  placeholder="12000"
                />
              </div>
              <div>
                <FieldLabel htmlFor={`${prefix}-fx-rate`}>환율 (원)</FieldLabel>
                <Input
                  id={`${prefix}-fx-rate`}
                  type="number"
                  step="0.000001"
                  min="0.000001"
                  value={values.fxRate}
                  onChange={(e) => update({ fxRate: e.target.value })}
                  placeholder="9.2"
                />
              </div>
            </div>
          )}
          {error && <p className="text-xs text-[var(--danger)]">{error}</p>}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <FieldLabel htmlFor={`${prefix}-paid`}>병당 실구매가 (원)</FieldLabel>
              <Input
                id={`${prefix}-paid`}
                aria-describedby={`${prefix}-price-hint`}
                type="number"
                min={0}
                step="0.01"
                value={values.unitPaidPrice}
                onChange={(e) => update({ unitPaidPrice: e.target.value })}
                placeholder={converted ?? "135000"}
              />
            </div>
            <div>
              <FieldLabel htmlFor={`${prefix}-list`}>병당 정가 (원)</FieldLabel>
              <Input
                id={`${prefix}-list`}
                aria-describedby={`${prefix}-price-hint`}
                type="number"
                min={0}
                step="0.01"
                value={values.unitListPrice}
                onChange={(e) => update({ unitListPrice: e.target.value })}
                placeholder="150000"
              />
            </div>
          </div>
          <p
            id={`${prefix}-price-hint`}
            className="text-xs leading-relaxed text-[var(--ink-muted)]"
          >
            {converted
              ? "실구매가를 비우면 환산가를 적용합니다."
              : "실구매가를 비우면 미기록, 0원은 무료입니다."}{" "}
            정가는 선택입니다.
          </p>
        </div>
      ) : (
        <Badge tone="accent">선물/무료로 실구매가 0원을 기록합니다</Badge>
      )}
      {edit && (
        <div>
          <FieldLabel htmlFor="pu-discount">할인 메모</FieldLabel>
          <Input
            id="pu-discount"
            value={values.discountNote}
            onChange={(e) => update({ discountNote: e.target.value })}
          />
        </div>
      )}
    </>
  );
}
