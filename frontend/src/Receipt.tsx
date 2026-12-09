import type { ReactNode } from "react";
import type { Bill } from "./types";
import { useLang } from "./i18n";
import { defaultLayout, type LayoutField, type LayoutSettings } from "./layout";
import { rupee, unitLabel } from "./speech";

function ReceiptRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between text-ink-soft">
      <dt>{label}</dt>
      <dd className="tabular">{value}</dd>
    </div>
  );
}

export function Receipt({
  bill,
  layout,
  onEdit,
}: {
  bill: Bill;
  layout?: LayoutSettings;
  onEdit?: (field: LayoutField) => void;
}) {
  const { t } = useLang();
  const shop = layout ?? defaultLayout();
  const name = shop.businessName.trim() || "Bill Bolo";
  return (
    <article className="text-ink">
      <header className="border-b border-dashed border-ink/20 pb-3 text-center">
        {shop.showLogo && shop.logoDataUrl ? (
          <img src={shop.logoDataUrl} alt="" className="mx-auto mb-2 h-12 w-12 object-contain" />
        ) : null}
        <p className="text-[11px] font-semibold tracking-[0.22em] text-marigold">{t.receiptKicker}</p>
        <EditText field="businessName" onEdit={onEdit}>
          <h2 className="text-[22px] font-semibold tracking-tight">{name}</h2>
        </EditText>
        {shop.showAddress && shop.address ? (
          <EditText field="address" onEdit={onEdit}>
            <p className="text-[13px] text-ink-soft">{shop.address}</p>
          </EditText>
        ) : null}
        {shop.showPhone && shop.phone ? (
          <EditText field="phone" onEdit={onEdit}>
            <p className="text-[13px] text-ink-soft">{shop.phone}</p>
          </EditText>
        ) : null}
        {shop.showGstin && shop.gstin ? (
          <EditText field="gstin" onEdit={onEdit}>
            <p className="text-[13px] text-ink-soft">GSTIN {shop.gstin}</p>
          </EditText>
        ) : null}
        <p className="text-[13px] text-ink-soft">
          Bill #{bill.id} · {bill.day_label} · {bill.time_label}
        </p>
        {bill.customer?.name || bill.customer?.phone || bill.customer?.gstin || bill.customer?.state ? (
          <div className="mt-2 text-[13px] text-ink-soft" data-testid="receipt-customer">
            {bill.customer.name ? <p className="font-semibold text-ink">{bill.customer.name}</p> : null}
            {bill.customer.phone ? <p>{bill.customer.phone}</p> : null}
            {bill.customer.gstin ? <p>GSTIN {bill.customer.gstin}</p> : null}
            {bill.customer.state ? <p>{bill.customer.state}</p> : null}
          </div>
        ) : null}
      </header>
      <ul className="mt-3 space-y-3">
        {bill.lines.map((line) => (
          <li key={line.id} className="border-b border-dashed border-ink/10 pb-2">
            <div className="flex items-baseline justify-between gap-3">
              <p className="font-semibold leading-tight">
                {line.name}
                {line.name_hi ? <span className="ml-2 text-[13px] font-normal text-ink-soft">{line.name_hi}</span> : null}
              </p>
              <p className="tabular font-medium">{line.gross ? rupee(line.gross, true) : t.notPriced}</p>
            </div>
            <p className="text-[13px] text-ink-soft">
              {line.qty} {unitLabel(line.unit)} × {line.unit_price ? rupee(line.unit_price, true) : "—"} · GST {line.gst_rate}%
            </p>
          </li>
        ))}
      </ul>
      <dl className="mt-3 space-y-1 text-[13px]">
        <ReceiptRow label={t.subtotal} value={rupee(bill.subtotal, true)} />
        <ReceiptRow label={t.discount} value={rupee(bill.discount_total, true)} />
        <ReceiptRow label={t.taxableValue} value={rupee(bill.taxable_total, true)} />
        {bill.tax_split_applied === "igst" ? (
          <ReceiptRow label={t.igst} value={rupee(bill.igst_total, true)} />
        ) : (
          <>
            <ReceiptRow label={t.cgst} value={rupee(bill.cgst_total, true)} />
            <ReceiptRow label={t.sgst} value={rupee(bill.sgst_total, true)} />
          </>
        )}
        <ReceiptRow label={t.roundOff} value={rupee(bill.round_off, true)} />
        <div className="flex items-baseline justify-between border-t border-ink/15 pt-2 text-[18px] font-semibold">
          <dt>{t.grandTotal}</dt>
          <dd className="tabular">{rupee(bill.payable_rupees)}</dd>
        </div>
      </dl>
      <p className="mt-3 text-center text-[11px] text-ink-soft">
        {bill.gst_mode === "exclusive" ? t.gstNoteExclusive : bill.tax_split_applied === "igst" ? t.gstNoteIgst : t.gstNote}
      </p>
      {shop.showFooter && shop.footer ? (
        <EditText field="footer" onEdit={onEdit}>
          <p className="mt-2 text-center text-[13px]">{shop.footer}</p>
        </EditText>
      ) : null}
    </article>
  );
}

function EditText({
  field,
  onEdit,
  children,
}: {
  field: LayoutField;
  onEdit?: (field: LayoutField) => void;
  children: ReactNode;
}) {
  if (!onEdit) return <>{children}</>;
  return (
    <button type="button" onClick={() => onEdit(field)} className="w-full rounded-lg text-center hover:bg-[#FFF4E2]" data-edit={field}>
      {children}
    </button>
  );
}
