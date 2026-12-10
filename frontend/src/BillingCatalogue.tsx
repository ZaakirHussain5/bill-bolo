import { useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { useLang } from "./i18n";
import { rupee, unitLabel } from "./speech";
import type { CatalogueItem } from "./types";

const FILTERS = ["all", "staples", "dairy", "snacks", "household", "drinks", "spices", "fresh", "other"];

export function BillingCatalogue({
  items,
  flashId,
  onAdd,
  onDragChange,
}: {
  items: CatalogueItem[];
  flashId: number | null;
  onAdd: (item: CatalogueItem, qty: number) => void;
  onDragChange: (over: boolean) => void;
}) {
  const { t } = useLang();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [qty, setQty] = useState<Record<number, number>>({});
  const [openId, setOpenId] = useState<number | null>(null);
  const [ghost, setGhost] = useState<{ name: string; x: number; y: number } | null>(null);
  const dragRef = useRef(false);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((item) => {
      if (filter !== "all" && item.category !== filter) return false;
      if (!q) return true;
      return [item.name, item.name_hi, item.category, ...item.aliases].join(" ").toLowerCase().includes(q);
    });
  }, [items, query, filter]);

  function count(id: number) {
    return qty[id] ?? 1;
  }

  function setCount(id: number, next: number) {
    setQty((current) => ({ ...current, [id]: Math.max(1, next) }));
  }

  function beginDrag(event: ReactPointerEvent, item: CatalogueItem) {
    if (event.button !== 0) return;
    const target = event.target as HTMLElement;
    if (target.closest("button, input")) return;
    const startX = event.clientX;
    const startY = event.clientY;
    let dragging = false;
    let decided = false;
    const end = () => {
      dragging = false;
      dragRef.current = false;
      document.body.classList.remove("bb-dragging");
      onDragChange(false);
      setGhost(null);
    };
    const move = (ev: PointerEvent) => {
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      if (!decided) {
        if (Math.hypot(dx, dy) < 8) return;
        decided = true;
        const scroller = target.closest("[data-hscroll]");
        if (scroller && Math.abs(dx) > Math.abs(dy)) {
          end();
          window.removeEventListener("pointermove", move);
          window.removeEventListener("pointerup", up);
          return;
        }
        dragging = true;
        dragRef.current = true;
        window.getSelection()?.removeAllRanges();
        document.body.classList.add("bb-dragging");
      }
      if (!dragging) return;
      ev.preventDefault();
      const over = Boolean(document.elementFromPoint(ev.clientX, ev.clientY)?.closest("[data-drop]"));
      onDragChange(over);
      setGhost({ name: item.name, x: ev.clientX, y: ev.clientY });
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (dragging) {
        const over = Boolean(document.elementFromPoint(ev.clientX, ev.clientY)?.closest("[data-drop]"));
        if (over) onAdd(item, count(item.id));
      }
      end();
    };
    if (!target.closest("[data-hscroll]")) event.preventDefault();
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  return (
    <section className="min-w-0 max-w-full rounded-[28px] bg-white p-4 shadow-paper md:flex md:min-h-0 md:flex-col md:overflow-hidden md:p-5" data-testid="billing-catalogue">
      <h2 className="hidden text-[18px] font-semibold md:block">{t.catalogueTitle}</h2>
      <label className="mt-0 block md:mt-3">
        <span className="sr-only">{t.searchItems}</span>
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={t.searchItems}
          className="h-11 w-full rounded-2xl border border-ink/10 bg-[#FBF8F2] px-3 text-[16px] outline-none focus:border-marigold md:bg-white"
          data-testid="billing-search"
        />
      </label>
      <div className="bb-scroll mt-3 flex min-w-0 max-w-full gap-2 overflow-x-auto pb-1">
        {FILTERS.map((id) => (
          <button
            key={id}
            type="button"
            onClick={() => setFilter(id)}
            className={`h-9 shrink-0 rounded-full px-3 text-[13px] font-semibold ${
              filter === id ? "bg-ink text-white" : "bg-[#F6F1E8] text-ink-soft"
            }`}
          >
            {t.filters[id] || id}
          </button>
        ))}
      </div>

      <ul className="bb-scroll mt-3 hidden space-y-1 md:block md:min-h-0 md:flex-1 md:overflow-y-auto" data-testid="catalogue-picker">
        {shown.map((item) => (
          <li
            key={item.id}
            onPointerDown={(event) => beginDrag(event, item)}
            className={`flex items-center gap-2 rounded-2xl px-2 py-2 ${flashId === item.id ? "bb-cat-flash bg-[#FFF6E8]" : "hover:bg-[#FBF8F2]"}`}
          >
            <span className="grid h-8 w-6 shrink-0 cursor-grab place-items-center text-ink-soft" aria-hidden>
              <Grip />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-[15px] font-semibold">{item.name}</span>
              <span className="block truncate text-[12px] text-ink-soft">{unitLabel(item.unit)}</span>
            </span>
            <span className="w-16 shrink-0 text-right text-[14px] font-semibold tabular">{rupee(item.price)}</span>
            <Stepper value={count(item.id)} onChange={(next) => setCount(item.id, next)} label={item.name} />
            <button
              type="button"
              onClick={() => onAdd(item, count(item.id))}
              className="h-10 shrink-0 rounded-full bg-marigold px-4 text-[14px] font-semibold text-white"
              data-testid="add-item"
            >
              {t.addItem}
            </button>
          </li>
        ))}
      </ul>

      <ul className="mt-3 flex min-w-0 max-w-full gap-2 overflow-x-auto pb-1 md:hidden" data-hscroll data-testid="catalogue-strip">
        {shown.map((item) => {
          const open = openId === item.id;
          return (
            <li
              key={item.id}
              onPointerDown={(event) => beginDrag(event, item)}
              className={`w-[148px] shrink-0 rounded-2xl border border-ink/5 p-3 ${flashId === item.id ? "bb-cat-flash bg-[#FFF6E8]" : "bg-white"}`}
            >
              <p className="line-clamp-2 min-h-10 text-[14px] font-semibold leading-tight">{item.name}</p>
              <p className="mt-1 text-[15px] font-semibold text-marigold tabular">{rupee(item.price)}</p>
              {open ? (
                <div className="mt-2">
                  <Stepper value={count(item.id)} onChange={(next) => setCount(item.id, next)} label={item.name} />
                  <button
                    type="button"
                    onClick={() => onAdd(item, count(item.id))}
                    className="mt-2 h-10 w-full rounded-full bg-marigold text-[13px] font-semibold text-white"
                    data-testid="add-to-bill"
                  >
                    {t.addToBill}
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  aria-label={`${t.addToBill} ${item.name}`}
                  onClick={() => setOpenId(item.id)}
                  className="mt-2 grid h-9 w-9 place-items-center rounded-full bg-marigold text-[18px] font-semibold text-white"
                >
                  +
                </button>
              )}
            </li>
          );
        })}
      </ul>

      {ghost ? (
        <div
          className="pointer-events-none fixed z-50 rounded-full bg-ink px-3 py-1.5 text-[13px] font-semibold text-white shadow-paper"
          style={{ left: ghost.x + 12, top: ghost.y + 12 }}
        >
          {ghost.name}
        </div>
      ) : null}
    </section>
  );
}

function Stepper({ value, onChange, label }: { value: number; onChange: (next: number) => void; label: string }) {
  const { t } = useLang();
  return (
    <div className="flex h-10 items-center rounded-full border border-ink/10 bg-white">
      <button type="button" className="h-10 w-8 text-[16px]" aria-label={`${t.decrease} ${label}`} onClick={() => onChange(value - 1)}>
        −
      </button>
      <span className="min-w-4 text-center text-[14px] font-semibold tabular">{value}</span>
      <button type="button" className="h-10 w-8 text-[16px]" aria-label={`${t.increase} ${label}`} onClick={() => onChange(value + 1)}>
        +
      </button>
    </div>
  );
}

function Grip() {
  return (
    <svg viewBox="0 0 12 16" className="h-4 w-3" fill="currentColor" aria-hidden>
      <circle cx="3" cy="3" r="1.2" />
      <circle cx="9" cy="3" r="1.2" />
      <circle cx="3" cy="8" r="1.2" />
      <circle cx="9" cy="8" r="1.2" />
      <circle cx="3" cy="13" r="1.2" />
      <circle cx="9" cy="13" r="1.2" />
    </svg>
  );
}
