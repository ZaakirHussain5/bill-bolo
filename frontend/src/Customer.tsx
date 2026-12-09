import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { INDIAN_STATES } from "./states";
import type { Bill, Customer } from "./types";

const empty: Customer = { name: "", phone: "", gstin: "", state: "" };

export function CustomerSection({
  bill,
  onBill,
  onError,
  persist,
}: {
  bill: Bill;
  onBill: (bill: Bill) => void;
  onError: (message: string) => void;
  persist?: (next: Customer) => Promise<void>;
}) {
  const { t } = useLang();
  const saved = bill.customer ?? empty;
  const filled = Boolean(saved.name || saved.phone || saved.gstin || saved.state);
  const [open, setOpen] = useState(filled);
  const [draft, setDraft] = useState<Customer>(saved);
  const [saving, setSaving] = useState(false);
  const signature = [saved.name, saved.phone, saved.gstin, saved.state].join("|");
  const seen = useRef(signature);

  useEffect(() => {
    setDraft(bill.customer ?? empty);
    if (signature !== seen.current && signature.replace(/\|/g, "")) setOpen(true);
    seen.current = signature;
  }, [bill.customer, signature]);

  async function commit(next: Customer) {
    setSaving(true);
    try {
      if (persist) await persist(next);
      else onBill(await api.setCustomer(next));
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
      setDraft(bill.customer ?? empty);
    } finally {
      setSaving(false);
    }
  }

  function update(patch: Partial<Customer>) {
    setDraft((current) => ({ ...current, ...patch }));
  }

  const summary = [saved.name, saved.phone, saved.state].filter(Boolean).join(" · ");

  return (
    <section className="mb-3 rounded-[24px] bg-white shadow-paper" data-testid="customer-section">
      <button
        type="button"
        className="flex min-h-11 w-full items-center gap-3 px-4 py-3 text-left"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-2xl bg-[#FFF4E2] text-[13px] font-semibold text-ink">
          {saved.name ? saved.name.slice(0, 1).toUpperCase() : "?"}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className="text-[14px] font-semibold">{t.customer}</span>
            <span className="text-[12px] text-ink-soft">{t.customerOptional}</span>
          </span>
          <span className="block truncate text-[13px] text-ink-soft">{summary || t.addCustomer}</span>
        </span>
        <span className="text-[18px] text-ink-soft" aria-hidden>
          {open ? "–" : "+"}
        </span>
      </button>
      {open ? (
        <form
          className="space-y-3 border-t border-dashed border-ink/10 px-4 pb-4 pt-3"
          onSubmit={(event) => {
            event.preventDefault();
            void commit(draft);
          }}
        >
          <Field label={t.customerName}>
            <input
              value={draft.name}
              onChange={(event) => update({ name: event.target.value })}
              onBlur={(event) => void commit({ ...draft, name: event.target.value })}
              autoComplete="name"
              className={inputClass}
              data-testid="customer-name"
            />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label={t.customerPhone}>
              <input
                value={draft.phone}
                onChange={(event) => update({ phone: event.target.value })}
                onBlur={(event) => void commit({ ...draft, phone: event.target.value })}
                inputMode="tel"
                autoComplete="tel"
                className={inputClass}
                data-testid="customer-phone"
              />
            </Field>
            <Field label={t.customerGstin}>
              <input
                value={draft.gstin}
                onChange={(event) => update({ gstin: event.target.value.toUpperCase() })}
                onBlur={(event) => void commit({ ...draft, gstin: event.target.value })}
                autoCapitalize="characters"
                spellCheck={false}
                className={inputClass}
                data-testid="customer-gstin"
              />
            </Field>
          </div>
          <Field label={t.customerState}>
            <select
              value={draft.state}
              onChange={(event) => {
                const next = { ...draft, state: event.target.value };
                setDraft(next);
                void commit(next);
              }}
              className={inputClass}
              data-testid="customer-state"
            >
              <option value="">{t.customerStateNone}</option>
              {INDIAN_STATES.map((state) => (
                <option key={state} value={state}>
                  {state}
                </option>
              ))}
            </select>
          </Field>
          <p className="text-[12px] text-ink-soft">
            {saving ? t.customerSaving : t.customerHint} {t.customerVoiceHint}
          </p>
        </form>
      ) : null}
    </section>
  );
}

const inputClass =
  "h-11 w-full rounded-xl border border-ink/15 bg-cream px-3 text-[16px] outline-none focus:border-marigold focus:ring-4 focus:ring-marigold/20";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{label}</span>
      {children}
    </label>
  );
}
