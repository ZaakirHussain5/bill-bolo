import { useEffect, useState } from "react";
import { useLang } from "./i18n";
import { INDIAN_STATES } from "./states";
import type { Bill } from "./types";
import { DiscountConfirm, clampDiscount, isBigDiscount } from "./DiscountConfirm";

export function Adjustments({
  bill,
  onSave,
}: {
  bill: Bill;
  onSave: (patch: {
    discount_kind?: string;
    discount_value?: string;
    gst_mode?: string;
    tax_split?: string;
    shop_state?: string;
  }) => Promise<void>;
}) {
  const { t } = useLang();
  const [kind, setKind] = useState(bill.discount_kind || "percent");
  const [value, setValue] = useState(bill.discount_kind ? bill.discount_value : "");
  const [shop, setShop] = useState(bill.shop_state || "");
  // A big discount waits here until the shopkeeper taps Apply.
  const [pending, setPending] = useState<{ kind: string; value: string } | null>(null);

  useEffect(() => {
    setKind(bill.discount_kind || "percent");
    setValue(bill.discount_kind ? bill.discount_value : "");
    setShop(bill.shop_state || "");
    setPending(null);
  }, [bill.id, bill.discount_kind, bill.discount_value, bill.shop_state]);

  const subtotal = Number(bill.subtotal) || 0;

  async function saveDiscount(nextKind: string, nextValue: string, confirmed = false) {
    const trimmed = clampDiscount(nextKind, nextValue, subtotal);
    if (trimmed !== nextValue.trim()) setValue(trimmed);
    if (!trimmed || Number(trimmed) === 0) {
      setPending(null);
      await onSave({ discount_kind: "", discount_value: "0" });
      return;
    }
    const current = bill.discount_kind === nextKind ? String(Number(bill.discount_value)) : "";
    if (!confirmed && String(Number(trimmed)) !== current && isBigDiscount(nextKind, trimmed, subtotal)) {
      setPending({ kind: nextKind, value: trimmed });
      return;
    }
    setPending(null);
    await onSave({ discount_kind: nextKind, discount_value: trimmed });
  }

  function cancelPending() {
    setPending(null);
    setKind(bill.discount_kind || "percent");
    setValue(bill.discount_kind ? bill.discount_value : "");
  }

  return (
    <div className="mt-3 space-y-3 border-t border-dashed border-ink/15 pt-3" data-testid="adjustments">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{t.discount}</p>
        <div className="mt-1 flex gap-2">
          <div className="grid flex-1 grid-cols-2 gap-1 rounded-full bg-cream p-1">
            {(
              [
                ["percent", t.percent],
                ["flat", t.flatRupee],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setKind(id);
                  if (value.trim()) void saveDiscount(id, value);
                }}
                className={`h-9 rounded-full text-[13px] font-semibold ${kind === id ? "bg-ink text-cream" : "text-ink-soft"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <input
            inputMode="decimal"
            value={value}
            placeholder={kind === "flat" ? "₹" : "%"}
            aria-label={t.discount}
            data-testid="discount-value"
            onChange={(event) => {
              setValue(event.target.value);
              setPending(null);
            }}
            onBlur={() => {
              if (!pending) void saveDiscount(kind, value);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") void saveDiscount(kind, value);
            }}
            className="h-11 w-24 rounded-xl border border-ink/15 bg-white px-3 text-[16px] tabular outline-none focus:border-marigold"
          />
        </div>
        {pending ? (
          <DiscountConfirm
            kind={pending.kind}
            value={pending.value}
            onApply={() => void saveDiscount(pending.kind, pending.value, true)}
            onCancel={cancelPending}
          />
        ) : null}
      </div>
      <div className="grid grid-cols-2 gap-1 rounded-full bg-cream p-1" role="group" aria-label={t.gstMode}>
        {(
          [
            ["inclusive", t.gstInclusive],
            ["exclusive", t.gstExclusive],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => void onSave({ gst_mode: id })}
            className={`h-9 rounded-full px-2 text-[13px] font-semibold ${bill.gst_mode === id ? "bg-ink text-cream" : "text-ink-soft"}`}
            data-testid={`gst-${id}`}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="grid grid-cols-3 gap-1 rounded-full bg-cream p-1" role="group" aria-label={t.taxSplit}>
        {(
          [
            ["auto", t.taxAuto],
            ["cgst_sgst", t.cgstSgst],
            ["igst", "IGST"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => void onSave({ tax_split: id })}
            className={`h-9 rounded-full px-1 text-[12px] font-semibold ${bill.tax_split === id ? "bg-ink text-cream" : "text-ink-soft"}`}
          >
            {label}
          </button>
        ))}
      </div>
      <label className="block">
        <span className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{t.shopState}</span>
        <select
          value={shop}
          onChange={(event) => {
            setShop(event.target.value);
            void onSave({ shop_state: event.target.value });
          }}
          className="h-11 w-full rounded-xl border border-ink/15 bg-white px-3 text-[16px] outline-none"
          data-testid="shop-state"
        >
          <option value="">{t.customerStateNone}</option>
          {INDIAN_STATES.map((state) => (
            <option key={state} value={state}>
              {state}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
