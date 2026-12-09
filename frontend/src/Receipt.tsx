import type { Bill } from "./types";
import { useLang } from "./i18n";
import { rupee, unitLabel } from "./speech";

export function Receipt({ bill }: { bill: Bill }) {
  const { t } = useLang();
  return (
    <article className="text-ink">
      <header className="border-b border-dashed border-ink/20 pb-3 text-center">
        <p className="text-[11px] font-semibold tracking-[0.22em] text-marigold">{t.receiptKicker}</p>
        <h2 className="text-[22px] font-semibold tracking-tight">Bill Bolo</h2>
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
        <div className="flex justify-between text-ink-soft">
          <dt>Taxable</dt>
          <dd className="tabular">{rupee(bill.taxable_total, true)}</dd>
        </div>
        {bill.breakup.map((row) => (
          <div key={row.rate} className="flex justify-between text-ink-soft">
            <dt>GST {row.rate}% · CGST / SGST</dt>
            <dd className="tabular">
              {rupee(row.cgst, true)} / {rupee(row.sgst, true)}
            </dd>
          </div>
        ))}
        <div className="flex justify-between text-ink-soft">
          <dt>Round off</dt>
          <dd className="tabular">{rupee(bill.round_off, true)}</dd>
        </div>
        <div className="flex items-baseline justify-between border-t border-ink/15 pt-2 text-[18px] font-semibold">
          <dt>{t.totalWord}</dt>
          <dd className="tabular">{rupee(bill.payable_rupees)}</dd>
        </div>
      </dl>
      <p className="mt-3 text-center text-[11px] text-ink-soft">{t.gstNote}</p>
    </article>
  );
}
