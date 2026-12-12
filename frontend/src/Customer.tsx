import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { customerPanelOpen, customerSummary, formatPhone } from "./customerSummary";
import { useLang } from "./i18n";
import { PersonIcon } from "./icons";
import { INDIAN_STATES } from "./states";
import type { Bill, Customer, CustomerRecord } from "./types";

const empty: Customer = { name: "", phone: "", gstin: "", state: "" };

export { formatPhone };

export type CustomerControl = { focusPhone: () => void };

export function CustomerBar({
  bill,
  onSave,
  onError,
  bindFocus,
}: {
  bill: Bill;
  onSave: (next: Customer) => Promise<void>;
  onError: (message: string) => void;
  bindFocus?: (control: CustomerControl) => void;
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
  const phoneRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const formRef = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const billId = useRef(bill.id);

  useEffect(() => {
    if (bill.id === billId.current) return;
    billId.current = bill.id;
    setExpanded((open) => customerPanelOpen(open, "new-bill"));
  }, [bill.id]);

  function focusPhone() {
    setExpanded((open) => customerPanelOpen(open, "need-phone"));
    window.setTimeout(() => phoneRef.current?.focus(), 40);
  }

  useEffect(() => {
    bindFocus?.({ focusPhone });
  });

  useEffect(() => {
    formRef.current?.toggleAttribute("inert", !expanded);
  }, [expanded]);

  useEffect(() => {
    if (running.current) return;
    draftRef.current = saved;
    setDraft(saved);
    setQuery(formatPhone(saved.phone));
  }, [signature]);

  useEffect(() => {
    // Suggestions are only needed once the customer panel is open. Opening the
    // billing screen must never wait on (or fire) the customer lookup.
    if (!expanded) return;
    let live = true;
    const handle = window.setTimeout(() => {
      void api
        .customers(query)
        .then((next) => {
          if (live) setRows(next);
        })
        .catch(() => undefined);
    }, 160);
    return () => {
      live = false;
      window.clearTimeout(handle);
    };
  }, [query, expanded]);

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
    setExpanded((open) => customerPanelOpen(open, "pick"));
    void commit(next);
  }

  function addNew() {
    const next = { ...empty, phone: draftRef.current.phone.replace(/\D/g, "") };
    setDraft(next);
    setOpen(false);
    window.setTimeout(() => nameRef.current?.focus(), 0);
  }

  const summary = customerSummary(saved);

  return (
    <section className="min-w-0 max-w-full shrink-0 overflow-hidden rounded-[28px] bg-white shadow-paper" data-testid="customer-section">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls="customer-form"
        onClick={() => setExpanded((open) => customerPanelOpen(open, "toggle"))}
        className="flex h-14 w-full items-center gap-3 px-4 text-left"
        data-testid="customer-toggle"
      >
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#FFF6E8] text-ink">
          <PersonIcon className="h-4 w-4" />
        </span>
        <span className="min-w-0 flex-1 truncate text-[15px] font-medium" data-testid="customer-summary">
          {summary || (saved.gstin ? t.customer : t.addCustomerOptional)}
        </span>
        {saved.gstin ? (
          <span className="max-w-[7.5rem] shrink-0 truncate rounded-full bg-[#F6F1E8] px-2 py-0.5 text-[11px] font-semibold text-ink-soft">
            {saved.gstin}
          </span>
        ) : null}
        <Chevron open={expanded} />
      </button>
      <div
        id="customer-form"
        ref={formRef}
        className={`grid transition-[grid-template-rows] duration-300 ease-out motion-reduce:transition-none ${expanded ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
      >
        <div className="overflow-hidden">
      <div className="grid gap-3 px-4 pb-4 md:grid-cols-4">
        <div className="relative" ref={boxRef}>
          <Field label={t.customerPhone}>
            <input
              ref={phoneRef}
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
      <p className="mt-2 px-4 pb-4 text-[12px] text-ink-soft">{saving ? t.customerSaving : t.customerHint}</p>
        </div>
      </div>
    </section>
  );
}

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={`h-5 w-5 shrink-0 text-ink-soft transition-transform duration-300 motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      aria-hidden
    >
      <path d="M6 9l6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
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
