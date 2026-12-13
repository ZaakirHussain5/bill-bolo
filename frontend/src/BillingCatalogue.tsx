import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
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
  const [searchOpen, setSearchOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const stripRef = useRef<HTMLUListElement>(null);
  const panRef = useRef<{ x: number; left: number; moved: boolean } | null>(null);
  const suppressClick = useRef(false);
  const [edges, setEdges] = useState({ left: false, right: false });
  const searchExpanded = searchOpen || query.trim().length > 0;

  function updateEdges() {
    const el = stripRef.current;
    if (!el) return;
    const left = el.scrollLeft > 4;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
    setEdges((current) => (current.left === left && current.right === right ? current : { left, right }));
  }


  function openSearch() {
    setSearchOpen(true);
    window.setTimeout(() => searchRef.current?.focus(), 60);
  }

  function closeSearch() {
    setQuery("");
    setSearchOpen(false);
  }

  function scrollByCards(direction: 1 | -1) {
    const el = stripRef.current;
    if (!el) return;
    el.scrollBy({ left: direction * Math.max(160, el.clientWidth * 0.8), behavior: "smooth" });
  }

  function panDown(event: ReactPointerEvent<HTMLUListElement>) {
    if (event.pointerType !== "mouse" || event.button !== 0) return;
    const el = stripRef.current;
    if (!el || el.scrollWidth <= el.clientWidth) return;
    panRef.current = { x: event.clientX, left: el.scrollLeft, moved: false };
  }

  function panMove(event: ReactPointerEvent<HTMLUListElement>) {
    const pan = panRef.current;
    const el = stripRef.current;
    if (!pan || !el) return;
    const dx = event.clientX - pan.x;
    if (!pan.moved && Math.abs(dx) < 6) return;
    if (!pan.moved) {
      pan.moved = true;
      el.setPointerCapture?.(event.pointerId);
      el.classList.add("cursor-grabbing");
    }
    el.scrollLeft = pan.left - dx;
  }

  function panUp() {
    const pan = panRef.current;
    const el = stripRef.current;
    if (pan?.moved) {
      suppressClick.current = true;
      window.setTimeout(() => (suppressClick.current = false), 0);
    }
    panRef.current = null;
    el?.classList.remove("cursor-grabbing");
  }

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((item) => {
      if (filter !== "all" && item.category !== filter) return false;
      if (!q) return true;
      return [item.name, item.name_hi, item.category, ...item.aliases].join(" ").toLowerCase().includes(q);
    });
  }, [items, query, filter]);

  useEffect(() => {
    const el = stripRef.current;
    if (!el) return;
    el.scrollLeft = 0;
    updateEdges();
    const onWheel = (event: WheelEvent) => {
      if (el.scrollWidth <= el.clientWidth) return;
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
      event.preventDefault();
      el.scrollLeft += event.deltaY;
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    const observer = new ResizeObserver(updateEdges);
    observer.observe(el);
    return () => {
      el.removeEventListener("wheel", onWheel);
      observer.disconnect();
    };
  }, [shown.length]);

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
    <section className="group/cat min-w-0 max-w-full rounded-[28px] bg-white p-4 shadow-paper md:flex md:min-h-0 md:flex-1 md:flex-col md:p-5" data-testid="billing-catalogue">
      <div className="flex h-10 min-w-0 items-center gap-2">
        <h2
          className={`shrink-0 pl-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-ink-soft transition-opacity ${searchExpanded ? "hidden sm:block" : ""}`}
          data-testid="catalogue-title"
        >
          {t.catalogueTitle}
        </h2>
        <div className="ml-auto flex min-w-0 flex-1 items-center justify-end">
          <div
            className={`relative flex h-10 items-center overflow-hidden rounded-full border transition-[width,background-color,border-color] duration-300 ease-out motion-reduce:transition-none ${
              searchExpanded ? "w-full border-ink/10 bg-[#FBF8F2]" : "w-10 border-transparent bg-[#F6F1E8] hover:bg-[#EFE7D8]"
            }`}
            data-testid="catalogue-search"
            data-expanded={searchExpanded ? "1" : "0"}
          >
            <button
              type="button"
              onClick={openSearch}
              aria-label={t.searchItems}
              aria-expanded={searchExpanded}
              tabIndex={searchExpanded ? -1 : 0}
              className={`absolute left-0 top-0 grid h-10 w-10 place-items-center rounded-full text-ink-soft transition-colors ${searchExpanded ? "pointer-events-none" : ""}`}
              data-testid="catalogue-search-toggle"
            >
              <SearchIcon />
            </button>
            <input
              ref={searchRef}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onBlur={() => {
                if (!query.trim()) setSearchOpen(false);
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  closeSearch();
                  searchRef.current?.blur();
                }
              }}
              placeholder={t.searchItems}
              aria-label={t.searchItems}
              tabIndex={searchExpanded ? 0 : -1}
              className={`h-10 w-full min-w-0 bg-transparent pl-10 pr-10 text-[15px] outline-none transition-opacity duration-200 ${searchExpanded ? "opacity-100" : "pointer-events-none opacity-0"}`}
              data-testid="billing-search"
            />
            {searchExpanded ? (
              <button
                type="button"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  closeSearch();
                }}
                aria-label={t.close}
                className="absolute right-1 top-1 grid h-8 w-8 place-items-center rounded-full text-[18px] text-ink-soft hover:bg-ink/5"
                data-testid="catalogue-search-clear"
              >
                ×
              </button>
            ) : null}
          </div>
        </div>
      </div>

      <div className="bb-scroll mt-2 flex min-w-0 max-w-full gap-1.5 overflow-x-auto pb-0.5">
        {FILTERS.map((id) => (
          <button
            key={id}
            type="button"
            onClick={() => setFilter(id)}
            className={`h-8 shrink-0 rounded-full px-3 text-[12px] font-semibold transition-colors ${
              filter === id ? "bg-ink text-white" : "bg-[#F6F1E8] text-ink-soft hover:bg-[#EFE7D8]"
            }`}
          >
            {t.filters[id] || id}
          </button>
        ))}
      </div>

      <div className="relative mt-3 min-w-0 md:flex md:min-h-0 md:flex-1 md:flex-col md:justify-center">
        <ul
          ref={stripRef}
          onScroll={updateEdges}
          onPointerDown={panDown}
          onPointerMove={panMove}
          onPointerUp={panUp}
          onPointerCancel={panUp}
          onClickCapture={(event) => {
            if (suppressClick.current) {
              event.preventDefault();
              event.stopPropagation();
            }
          }}
          className="bb-scroll grid min-w-0 max-w-full snap-x snap-mandatory auto-cols-[148px] grid-flow-col grid-rows-1 gap-2 overflow-x-auto overscroll-x-contain pb-1 md:auto-cols-[168px] md:cursor-grab md:grid-rows-1"
          data-hscroll
          data-testid="catalogue-strip"
        >
          {shown.map((item) => {
            const open = openId === item.id;
            return (
              <li
                key={item.id}
                onPointerDown={(event) => beginDrag(event, item)}
                className={`flex snap-start flex-col rounded-2xl border border-ink/5 p-3 transition-colors md:select-none ${
                  flashId === item.id ? "bb-cat-flash bg-[#FFF6E8]" : "bg-[#FBF8F2] hover:border-ink/10 hover:bg-[#F8F3EA]"
                }`}
                data-testid="catalogue-card"
              >
                <p className="line-clamp-2 min-h-10 text-[14px] font-semibold leading-tight md:min-h-0">{item.name}</p>
                <p className="mt-0.5 truncate text-[12px] text-ink-soft">{unitLabel(item.unit)}</p>
                <p className="mt-1 text-[15px] font-semibold text-marigold tabular">{rupee(item.price)}</p>
                <div className={`mt-2 md:hidden ${open ? "" : ""}`}>
                  {open ? (
                    <div>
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
                      className="grid h-9 w-9 place-items-center rounded-full bg-marigold text-[18px] font-semibold text-white"
                    >
                      +
                    </button>
                  )}
                </div>
                <div className="mt-auto hidden items-center gap-1.5 pt-2 md:flex">
                  <Stepper value={count(item.id)} onChange={(next) => setCount(item.id, next)} label={item.name} compact />
                  <button
                    type="button"
                    onClick={() => onAdd(item, count(item.id))}
                    className="h-9 min-w-0 flex-1 rounded-full bg-marigold px-2 text-[13px] font-semibold text-white"
                    data-testid="add-item"
                  >
                    {t.addItem}
                  </button>
                </div>
              </li>
            );
          })}
          {shown.length === 0 ? (
            <li className="col-span-full row-span-full grid min-h-[120px] w-full place-items-center rounded-2xl border border-dashed border-ink/15 px-4 text-center text-[13px] text-ink-soft" data-testid="catalogue-empty">
              {t.searchItems}
            </li>
          ) : null}
        </ul>
        <button
          type="button"
          onClick={() => scrollByCards(-1)}
          disabled={!edges.left}
          aria-label="Scroll left"
          className={`absolute left-1 top-1/2 hidden h-9 w-9 -translate-y-1/2 place-items-center rounded-full bg-white/95 text-ink shadow-paper ring-1 ring-ink/10 backdrop-blur transition md:group-hover/cat:opacity-100 ${
            edges.left ? "md:grid md:opacity-0" : "md:grid md:opacity-0 md:group-hover/cat:opacity-40"
          } ${edges.left || edges.right ? "" : "md:hidden"}`}
          data-testid="catalogue-prev"
        >
          <ChevronIcon dir="left" />
        </button>
        <button
          type="button"
          onClick={() => scrollByCards(1)}
          disabled={!edges.right}
          aria-label="Scroll right"
          className={`absolute right-1 top-1/2 hidden h-9 w-9 -translate-y-1/2 place-items-center rounded-full bg-white/95 text-ink shadow-paper ring-1 ring-ink/10 backdrop-blur transition md:group-hover/cat:opacity-100 ${
            edges.right ? "md:grid md:opacity-0" : "md:grid md:opacity-0 md:group-hover/cat:opacity-40"
          } ${edges.left || edges.right ? "" : "md:hidden"}`}
          data-testid="catalogue-next"
        >
          <ChevronIcon dir="right" />
        </button>
        {edges.left ? <div className="pointer-events-none absolute inset-y-0 left-0 hidden w-10 bg-gradient-to-r from-white to-transparent md:block" aria-hidden /> : null}
        {edges.right ? <div className="pointer-events-none absolute inset-y-0 right-0 hidden w-10 bg-gradient-to-l from-white to-transparent md:block" aria-hidden /> : null}
      </div>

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

function Stepper({ value, onChange, label, compact = false }: { value: number; onChange: (next: number) => void; label: string; compact?: boolean }) {
  const { t } = useLang();
  return (
    <div className={`flex items-center rounded-full border border-ink/10 bg-white ${compact ? "h-9" : "h-10"}`}>
      <button type="button" className={`${compact ? "h-9 w-6" : "h-10 w-8"} text-[16px]`} aria-label={`${t.decrease} ${label}`} onClick={() => onChange(value - 1)}>
        −
      </button>
      <span className="min-w-4 text-center text-[14px] font-semibold tabular">{value}</span>
      <button type="button" className={`${compact ? "h-9 w-6" : "h-10 w-8"} text-[16px]`} aria-label={`${t.increase} ${label}`} onClick={() => onChange(value + 1)}>
        +
      </button>
    </div>
  );
}
function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M20 20l-4.2-4.2" />
    </svg>
  );
}

function ChevronIcon({ dir }: { dir: "left" | "right" }) {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={dir === "left" ? "M15 6l-6 6 6 6" : "M9 6l6 6-6 6"} />
    </svg>
  );
}
