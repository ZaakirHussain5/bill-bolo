import { useEffect, useState } from "react";
import { api } from "./api";
import { formatPhone } from "./customerSummary";
import { useLang } from "./i18n";
import { rupee } from "./speech";
import type { CustomerRecord } from "./types";

export function CustomersPage({
  onError,
  onUse,
}: {
  onError: (message: string) => void;
  onUse: (customer: CustomerRecord) => void;
}) {
  const { t } = useLang();
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<CustomerRecord[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    const handle = window.setTimeout(() => {
      void api
        .customers(query)
        .then((next) => {
          if (!live) return;
          setFailed(false);
          setRows(next);
        })
        .catch((error: unknown) => {
          if (!live) return;
          setFailed(true);
          onError(error instanceof Error ? error.message : t.customersFailed);
        });
    }, 160);
    return () => {
      live = false;
      window.clearTimeout(handle);
    };
  }, [query, onError, t.customersFailed, attempt]);

  return (
    <div className="min-h-0 w-full min-w-0 flex-1 overflow-y-auto px-4 pb-28 pt-2 md:px-6 lg:px-8" data-testid="customers-page">
      <div className="mx-auto max-w-3xl">
        <h2 className="text-[28px] font-semibold tracking-tight">{t.customersTitle}</h2>
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t.searchCustomers}
          aria-label={t.searchCustomers}
          className="mt-4 h-12 w-full rounded-2xl border border-ink/10 bg-white px-4 text-[16px] outline-none focus:border-marigold"
          data-testid="customer-search"
        />
        {failed && rows === null ? (
          <div className="mt-6 rounded-[28px] bg-white px-6 py-12 text-center shadow-paper" data-testid="customers-failed">
            <p className="text-[18px] font-semibold">{t.customersFailed}</p>
            <p className="mt-2 text-[14px] text-ink-soft">{t.loadFailedHint}</p>
            <button
              type="button"
              onClick={() => setAttempt((n) => n + 1)}
              className="mt-4 h-11 rounded-full bg-ink px-5 text-[14px] font-semibold text-cream"
            >
              {t.retry}
            </button>
          </div>
        ) : rows === null ? (
          <p className="mt-8 text-center text-[14px] text-ink-soft" role="status">{t.listLoading}</p>
        ) : rows.length === 0 ? (
          <div className="mt-6 rounded-[28px] bg-white px-6 py-12 text-center shadow-paper">
            <p className="text-[18px] font-semibold">{query.trim() ? t.noCustomerMatch : t.noCustomers}</p>
            <p className="mt-2 text-[14px] text-ink-soft">{t.noCustomersHint}</p>
          </div>
        ) : (
          <ul className="mt-4 space-y-2">
            {(rows ?? []).map((row) => (
              <li key={`${row.phone}-${row.name}`}>
                <button
                  type="button"
                  onClick={() => onUse(row)}
                  className="flex w-full items-center gap-3 rounded-[24px] bg-white px-4 py-3 text-left shadow-paper transition hover:ring-1 hover:ring-marigold/60"
                  data-testid="customer-row"
                >
                  <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-[#FFF6E8] text-[16px] font-semibold text-ink">
                    {(row.name || "?").slice(0, 1).toUpperCase()}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[16px] font-semibold">{row.name || t.customer}</span>
                    <span className="block truncate text-[13px] text-ink-soft">
                      {formatPhone(row.phone)}
                      {row.state ? ` · ${row.state}` : ""}
                    </span>
                  </span>
                  <span className="text-right">
                    <span className="block text-[13px] font-semibold">{t.billCount(row.bill_count)}</span>
                    <span className="block text-[12px] text-ink-soft">
                      {row.last_payable ? `${t.lastBill} ${rupee(row.last_payable, true)}` : row.last_day_label}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
