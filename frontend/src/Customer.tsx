import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { INDIAN_STATES } from "./states";
import type { Bill, Customer, CustomerRecord } from "./types";

const empty: Customer = { name: "", phone: "", gstin: "", state: "" };

export function formatPhone(phone: string): string {
  const digits = phone.replace(/\D/g, "");
  if (digits.length === 10) return `${digits.slice(0, 5)} ${digits.slice(5)}`;
  return phone;
}

export function CustomerBar({
  bill,
  onSave,
  onError,
}: {
  bill: Bill;
  onSave: (next: Customer) => Promise<void>;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const saved = bill.customer ?? empty;
  const signature = [saved.name, saved.phone, saved.gstin, saved.state].join("|");
  const [draft, setDraft] = useState<Customer>(saved);
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const [query, setQuery] = useState(formatPhone(saved.phone));
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<CustomerRecord[]>([]);
  const [saving, setSaving] = useState(false);
  const queued = useRef<Customer | null>(null);
  const running = useRef(false);
  const nameRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (running.current) return;
    draftRef.current = saved;
    setDraft(saved);
    setQuery(formatPhone(saved.phone));
  }, [signature]);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void api
        .customers(query)
        .then(setRows)
        .catch(() => undefined);
    }, 160);
    return () => window.clearTimeout(handle);
  }, [query]);

  useEffect(() => {
    function onDoc(event: PointerEvent) {
      if (!boxRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", onDoc);
    return () => document.removeEventListener("pointerdown", onDoc);
  }, []);

  async function commit(next: Customer) {
    queued.current = next;
    if (running.current) return;
    running.current = true;
    setSaving(true);
    try {
      while (queued.current) {
        const snapshot = queued.current;
        queued.current = null;
        const phone = snapshot.phone.replace(/\D/g, "");
        const cleaned = { ...snapshot, phone };
        if (phone && !/^[6-9]\d{9}$/.test(phone)) {
          onError(t.saveFailed);
          continue;
        }
        try {
          await onSave(cleaned);
        } catch (error) {
          onError(error instanceof Error ? error.message : t.saveFailed);
          draftRef.current = saved;
          setDraft(saved);
          setQuery(formatPhone(saved.phone));
          queued.current = null;
        }
      }
    } finally {
      running.current = false;
      setSaving(false);
    }
  }

  function pick(row: CustomerRecord) {
    const next = { name: row.name, phone: row.phone, gstin: row.gstin, state: row.state };
    setDraft(next);
    setQuery(formatPhone(row.phone));
    setOpen(false);
    void commit(next);
  }

  function addNew() {
    const next = { ...empty, phone: draftRef.current.phone.replace(/\D/g, "") };
    setDraft(next);
    setOpen(false);
    window.setTimeout(() => nameRef.current?.focus(), 0);
  }

  return (
    <section className="rounded-[28px] bg-white p-4 shadow-paper md:p-5" data-testid="customer-section">
      <div className="mb-3 hidden items-center gap-2 md:flex">
        <h2 className="text-[18px] font-semibold">{t.customer}</h2>
        <span className="rounded-full bg-[#FFF6E8] px-2 py-0.5 text-[12px] font-semibold text-[#C47E12]">{t.customerOptional}</span>
      </div>
      <div className="grid gap-3 md:grid-cols-4">
        <div className="relative" ref={boxRef}>
          <Field label={t.customerPhone}>
            <input
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setDraft((current) => {
                  const next = { ...current, phone: event.target.value };
                  draftRef.current = next;
                  return next;
                });
                setOpen(true);
              }}
              onFocus={() => setOpen(true)}
              onBlur={() => {
                const phone = query.replace(/\D/g, "");
                if (phone && !/^[6-9]\d{9}$/.test(phone)) return;
                const next = { ...draftRef.current, phone };
                if (
                  next.phone === saved.phone &&
                  next.name === saved.name &&
                  next.gstin === saved.gstin &&
                  next.state === saved.state
                ) {
                  return;
                }
                void commit(next);
              }}
              inputMode="tel"
              autoComplete="off"
              role="combobox"
              aria-expanded={open}
              aria-controls="customer-suggest"
              aria-autocomplete="list"
              placeholder="98450 12345"
              className={inputClass}
              data-testid="customer-phone"
            />
          </Field>
          {open ? (
            <ul
              id="customer-suggest"
              role="listbox"
              data-testid="customer-suggest"
              className="absolute left-0 right-0 z-30 mt-1 overflow-hidden rounded-2xl border border-ink/10 bg-white py-1 shadow-paper"
            >
              {rows.slice(0, 6).map((row) => (
                <li key={`${row.phone}-${row.name}`}>
                  <button
                    type="button"
                    role="option"
                    data-testid="customer-option"
                    className="flex min-h-11 w-full items-center px-3 text-left text-[15px] hover:bg-[#FFF8EC]"
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => pick(row)}
                  >
                    <span className="font-semibold">{row.name || t.customer}</span>
                    <span className="mx-1.5 text-ink-soft">·</span>
                    <span className="text-ink-soft">{formatPhone(row.phone) || row.phone}</span>
                  </button>
                </li>
              ))}
              <li>
                <button
                  type="button"
                  className="flex min-h-11 w-full items-center px-3 text-left text-[15px] font-semibold text-ink hover:bg-[#FFF8EC]"
                  data-testid="add-customer"
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={addNew}
                >
                  + {t.addNewCustomer}
                </button>
              </li>
            </ul>
          ) : null}
        </div>
        <Field label={t.customerName}>
          <input
            ref={nameRef}
            value={draft.name}
            onChange={(event) =>
              setDraft((current) => {
                const next = { ...current, name: event.target.value };
                draftRef.current = next;
                return next;
              })
            }
            onBlur={() => {
              const next = draftRef.current;
              if (next.name === saved.name) return;
              void commit(next);
            }}
            autoComplete="name"
            placeholder={t.customerName}
            className={inputClass}
            data-testid="customer-name"
          />
        </Field>
        <Field label={t.gstinOptional}>
          <input
            value={draft.gstin}
            onChange={(event) =>
              setDraft((current) => {
                const next = { ...current, gstin: event.target.value.toUpperCase() };
                draftRef.current = next;
                return next;
              })
            }
            onBlur={() => {
              const next = draftRef.current;
              if (next.gstin === saved.gstin) return;
              void commit(next);
            }}
            autoCapitalize="characters"
            spellCheck={false}
            placeholder={t.gstinOptional}
            className={inputClass}
            data-testid="customer-gstin"
          />
        </Field>
        <Field label={t.customerState}>
          <select
            value={draft.state}
            onChange={(event) => {
              const next = { ...draftRef.current, state: event.target.value };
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
      </div>
      <p className="mt-2 text-[12px] text-ink-soft">{saving ? t.customerSaving : t.customerHint}</p>
    </section>
  );
}

const inputClass =
  "h-12 w-full rounded-xl border border-ink/10 bg-white px-3 text-[16px] outline-none focus:border-marigold focus:ring-4 focus:ring-marigold/20";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[12px] font-medium text-ink-soft">{label}</span>
      {children}
    </label>
  );
}
