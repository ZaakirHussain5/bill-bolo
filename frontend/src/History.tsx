import { useEffect, useState } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { rupee } from "./speech";
import type { Bill, BillSummary } from "./types";

export function History({
  onOpen,
  onShare,
  onError,
}: {
  onOpen: (bill: Bill) => void;
  onShare: (bill: Bill) => void;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const [rows, setRows] = useState<BillSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setFailed(false);
    void api
      .history()
      .then((next) => {
        if (live) setRows(next);
      })
      .catch((error: unknown) => {
        if (!live) return;
        setFailed(true);
        onError(error instanceof Error ? error.message : t.historyFailed);
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onError, attempt]);

  const groups = new Map<string, BillSummary[]>();
  for (const row of rows ?? []) {
    const list = groups.get(row.day_label) ?? [];
    list.push(row);
    groups.set(row.day_label, list);
  }

  if (rows === null) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-8 text-center" data-testid="history-state">
        <p className="text-[13px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.tabHistory}</p>
        {failed ? (
          <>
            <p className="mt-2 text-[20px] font-medium">{t.historyFailed}</p>
            <p className="mt-2 text-[14px] text-ink-soft">{t.loadFailedHint}</p>
            <button
              type="button"
              onClick={() => setAttempt((n) => n + 1)}
              className="mt-4 h-11 rounded-full bg-ink px-5 text-[14px] font-semibold text-cream"
              data-testid="history-retry"
            >
              {t.retry}
            </button>
          </>
        ) : (
          <p className="mt-2 text-[16px] text-ink-soft" role="status">{t.listLoading}</p>
        )}
      </div>
    );
  }

  if (rows.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-8 text-center">
        <p className="text-[13px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.tabHistory}</p>
        <p className="mt-2 text-[20px] font-medium">{t.noBills}</p>
        <p className="mt-2 text-[14px] text-ink-soft">{t.noBillsHint}</p>
      </div>
    );
  }

  return (
    <div className="min-h-0 w-full min-w-0 flex-1 overflow-y-auto px-4 pb-28 md:px-6 lg:px-8" data-testid="history-list">
      {[...groups.entries()].map(([day, bills]) => (
        <section key={day} className="mb-4">
          <h2 className="mb-2 text-[12px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{day}</h2>
          <ul className="grid gap-2 md:grid-cols-2 md:gap-3 xl:grid-cols-3">
            {bills.map((bill) => (
              <li key={bill.id} className="rounded-[22px] bg-white p-3 shadow-paper md:p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-semibold">
                      Bill #{bill.id}
                      {bill.is_active ? <span className="ml-2 text-[12px] font-medium text-[#C47E12]">{t.current}</span> : null}
                    </p>
                    <p className="truncate text-[13px] text-ink-soft">
                      {bill.customer_name ? `${bill.customer_name} · ` : ""}
                      {bill.time_label} · {bill.names.slice(0, 3).join(", ")}
                      {bill.names.length > 3 ? "…" : ""}
                    </p>
                  </div>
                  <p className="tabular text-[18px] font-semibold">{rupee(bill.payable_rupees)}</p>
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    type="button"
                    className="h-11 flex-1 rounded-full bg-ink text-[14px] font-semibold text-cream"
                    onClick={() => {
                      void api
                        .reopen(bill.id)
                        .then(onOpen)
                        .catch((error: unknown) => onError(error instanceof Error ? error.message : t.openFailed));
                    }}
                  >
                    {t.open}
                  </button>
                  <button
                    type="button"
                    className="h-11 flex-1 rounded-full bg-cream text-[14px] font-semibold"
                    onClick={() => {
                      void api
                        .billById(bill.id)
                        .then(onShare)
                        .catch((error: unknown) => onError(error instanceof Error ? error.message : t.shareFailed));
                    }}
                  >
                    {t.share}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
