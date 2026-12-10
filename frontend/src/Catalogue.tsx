import { useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { rupee, unitLabel } from "./speech";
import type { CatalogueItem } from "./types";

const FILTERS: [string, string][] = [
  ["all", "Sab"],
  ["staples", "Ration"],
  ["dairy", "Dairy"],
  ["snacks", "Snacks"],
  ["spices", "Masale"],
  ["fresh", "Sabzi"],
  ["household", "Ghar"],
  ["drinks", "Drinks"],
  ["other", "Aur"],
];

const EMPTY: Omit<CatalogueItem, "id" | "slug"> = {
  name: "",
  name_hi: "",
  aliases: [],
  unit: "piece",
  price: "",
  gst_rate: "5",
  category: "staples",
};

export function Catalogue({ onError }: { onError: (message: string) => void }) {
  const { t } = useLang();
  const [items, setItems] = useState<CatalogueItem[]>([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [editing, setEditing] = useState<CatalogueItem | null>(null);
  const [creating, setCreating] = useState(false);

  async function load() {
    try {
      setItems(await api.catalogue());
    } catch (error) {
      onError(error instanceof Error ? error.message : t.catalogueFailed);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((item) => {
      if (filter !== "all" && item.category !== filter) return false;
      if (!q) return true;
      const hay = `${item.name} ${item.name_hi} ${item.aliases.join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
  }, [items, query, filter]);

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col">
      <div className="px-4 pb-2 md:flex md:items-center md:gap-4 md:px-6 lg:px-8">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t.searchPlaceholder}
          aria-label="Catalogue search"
          className="h-12 w-full rounded-full bg-white px-4 text-[16px] shadow-paper outline-none md:max-w-[360px]"
        />
        <div className="mt-3 flex min-w-0 max-w-full gap-2 overflow-x-auto pb-1 md:mt-0 md:flex-wrap md:overflow-visible">
          {FILTERS.map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setFilter(id)}
              className={`h-10 shrink-0 rounded-full px-3 text-[14px] font-medium ${
                filter === id ? "bg-ink text-cream" : "bg-white text-ink"
              }`}
            >
              {t.filters[id] ?? label}
            </button>
          ))}
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-28 md:px-6 lg:px-8">
        <button
          type="button"
          onClick={() => setCreating(true)}
          className="mb-3 h-12 w-full rounded-full bg-marigold font-semibold text-ink md:w-auto md:px-6"
        >
          {t.newItem}
        </button>
        <ul className="grid gap-2 md:grid-cols-2 md:gap-3 xl:grid-cols-3" data-testid="catalogue-list">
          {shown.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => setEditing(item)}
                className="flex h-full w-full items-center gap-3 rounded-[22px] bg-white px-3 py-3 text-left shadow-paper transition hover:ring-2 hover:ring-marigold/50 md:px-4 md:py-4"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">
                    {item.name}
                    {item.name_hi ? <span className="ml-2 font-normal text-ink-soft">{item.name_hi}</span> : null}
                  </p>
                  <p className="truncate text-[13px] text-ink-soft">
                    {unitLabel(item.unit)} · GST {item.gst_rate}% · {item.aliases.slice(0, 3).join(", ")}
                  </p>
                </div>
                <p className="tabular shrink-0 font-semibold">{rupee(item.price, true)}</p>
              </button>
            </li>
          ))}
        </ul>
      </div>
      {creating || editing ? (
        <Editor
          initial={editing ?? { id: 0, slug: "", ...EMPTY }}
          isNew={!editing}
          onClose={() => {
            setEditing(null);
            setCreating(false);
          }}
          onSaved={() => {
            setEditing(null);
            setCreating(false);
            void load();
          }}
          onError={onError}
        />
      ) : null}
    </div>
  );
}

function Editor({
  initial,
  isNew,
  onClose,
  onSaved,
  onError,
}: {
  initial: CatalogueItem;
  isNew: boolean;
  onClose: () => void;
  onSaved: () => void;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const [name, setName] = useState(initial.name);
  const [nameHi, setNameHi] = useState(initial.name_hi);
  const [aliases, setAliases] = useState(initial.aliases.join(", "));
  const [unit, setUnit] = useState(initial.unit || "piece");
  const [price, setPrice] = useState(initial.price);
  const [gst, setGst] = useState(initial.gst_rate || "5");
  const [category, setCategory] = useState(initial.category || "staples");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await api.saveItem(
        {
          name,
          name_hi: nameHi,
          aliases: aliases
            .split(",")
            .map((part) => part.trim())
            .filter(Boolean),
          unit,
          price,
          gst_rate: gst,
          category,
        },
        isNew ? undefined : initial.id,
      );
      onSaved();
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    } finally {
      setBusy(false);
    }
  }

  async function archive() {
    if (isNew) return;
    setBusy(true);
    try {
      await api.archiveItem(initial.id);
      onSaved();
    } catch (error) {
      onError(error instanceof Error ? error.message : t.removeFailed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-30 flex items-end justify-center bg-ink/40 md:items-center md:p-6">
      <div className="max-h-[92dvh] w-full max-w-[440px] overflow-y-auto rounded-t-[28px] bg-cream p-4 pb-[max(16px,env(safe-area-inset-bottom))] md:max-w-[520px] md:rounded-[28px] md:p-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-[20px] font-semibold">{isNew ? t.newItem : t.edit}</h2>
          <button type="button" onClick={onClose} className="h-11 rounded-full px-3 text-ink-soft">
            {t.close}
          </button>
        </div>
        <Field label={t.name} value={name} onChange={setName} />
        <Field label={t.hindiName} value={nameHi} onChange={setNameHi} />
        <Field label={t.aliases} value={aliases} onChange={setAliases} />
        <Field label={t.priceLabel} value={price} onChange={setPrice} numeric />
        <p className="mt-3 text-[13px] text-ink-soft">{t.unit}</p>
        <div className="mt-1 flex flex-wrap gap-2">
          {[
            ["kg", "kg"],
            ["l", "litre"],
            ["packet", "packet"],
            ["piece", "piece"],
          ].map(([value, label]) => (
            <Toggle key={value} active={unit === value} onClick={() => setUnit(value)}>
              {label}
            </Toggle>
          ))}
        </div>
        <p className="mt-3 text-[13px] text-ink-soft">GST</p>
        <div className="mt-1 flex flex-wrap gap-2">
          {["0", "5", "12", "18"].map((rate) => (
            <Toggle key={rate} active={gst === rate} onClick={() => setGst(rate)}>
              {rate}%
            </Toggle>
          ))}
        </div>
        <p className="mt-3 text-[13px] text-ink-soft">{t.category}</p>
        <div className="mt-1 flex flex-wrap gap-2">
          {FILTERS.filter(([id]) => id !== "all").map(([id, label]) => (
            <Toggle key={id} active={category === id} onClick={() => setCategory(id)}>
              {t.filters[id] ?? label}
            </Toggle>
          ))}
        </div>
        <button
          type="button"
          disabled={busy || !name || !price}
          onClick={() => void save()}
          className="mt-4 h-12 w-full rounded-full bg-marigold font-semibold text-ink disabled:opacity-50"
        >
          {t.save}
        </button>
        {!isNew ? (
          <button type="button" disabled={busy} onClick={() => void archive()} className="mt-2 h-12 w-full rounded-full text-[#A33B32]">
            {t.archive}
          </button>
        ) : null}
      </div>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  numeric,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  numeric?: boolean;
}) {
  return (
    <label className="mt-3 block text-[13px] text-ink-soft">
      {label}
      <input
        value={value}
        inputMode={numeric ? "decimal" : "text"}
        onChange={(event) => onChange(event.target.value)}
        className="mt-1 h-12 w-full rounded-2xl bg-white px-3 text-[16px] text-ink outline-none"
      />
    </label>
  );
}

function Toggle({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`h-10 rounded-full px-3 text-[14px] font-medium ${active ? "bg-ink text-cream" : "bg-white text-ink"}`}
    >
      {children}
    </button>
  );
}
