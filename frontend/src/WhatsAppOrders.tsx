import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { BillIcon, ChatIcon, SendIcon, TrashIcon } from "./icons";
import { rupee } from "./speech";
import type {
  CatalogueItem,
  WhatsAppChoice,
  WhatsAppDelivery,
  WhatsAppDraftLine,
  WhatsAppOrder,
  WhatsAppOrdersResponse,
} from "./types";

const POLL_MS = 3000;
const FRESH_MS = 6000;
const ZONE = "Asia/Kolkata";

const UNIT: Record<string, string> = {
  kg: "kg",
  g: "g",
  l: "L",
  ml: "ml",
  packet: "pkt",
  piece: "pc",
  dozen: "dozen",
};

function dayKey(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-CA", { timeZone: ZONE });
}

function clock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", timeZone: ZONE });
}

const OPEN_STATUSES = new Set(["needs_info", "pending", "billing"]);

function isOpen(order: WhatsAppOrder): boolean {
  return OPEN_STATUSES.has(order.status ?? "billed");
}

/** Orders view: WhatsApp orders, polled every few seconds. Open ones can be edited and billed here. */
export function WhatsAppOrders() {
  const { t, lang } = useLang();
  const [data, setData] = useState<WhatsAppOrdersResponse | null>(null);
  const [online, setOnline] = useState(true);
  const [lastOk, setLastOk] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [fresh, setFresh] = useState<Record<string, number>>({});
  const seen = useRef<Set<string> | null>(null);
  const [catalogue, setCatalogue] = useState<CatalogueItem[] | null>(null);
  const [notice, setNotice] = useState<{ text: string; tone: "ok" | "warn" | "error" } | null>(null);
  // Orders with an edit in flight keep their local copy; a poll must not undo the edit on screen.
  const busy = useRef<Map<string, number>>(new Map());
  const queues = useRef<Map<string, Promise<unknown>>>(new Map());
  const local = useRef<Map<string, WhatsAppOrder | null>>(new Map());

  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;

    function schedule() {
      if (stopped) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => void tick(), POLL_MS);
    }

    async function tick() {
      if (document.hidden) {
        schedule();
        return;
      }
      try {
        const next = await api.whatsappOrders();
        if (stopped) return;
        const ids = next.orders.map((order) => order.id);
        if (seen.current === null) {
          seen.current = new Set(ids);
        } else {
          const known = seen.current;
          const added = ids.filter((id) => !known.has(id));
          if (added.length) {
            const stamp = Date.now();
            setFresh((current) => {
              const out = { ...current };
              for (const id of added) out[id] = stamp;
              return out;
            });
            for (const id of added) known.add(id);
          }
        }
        for (const order of next.orders) rememberRev(order);
        setData(mergeLocal(next));
        setOnline(true);
        setLastOk(Date.now());
      } catch {
        if (!stopped) setOnline(false);
      }
      schedule();
    }

    void tick();
    const onVisible = () => {
      if (!document.hidden) void tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const ids = Object.keys(fresh);
    if (!ids.length) return;
    const oldest = Math.min(...ids.map((id) => fresh[id]));
    const wait = Math.max(0, oldest + FRESH_MS - Date.now());
    const id = window.setTimeout(() => {
      setFresh((current) => {
        const out: Record<string, number> = {};
        for (const [key, stamp] of Object.entries(current)) {
          if (Date.now() - stamp < FRESH_MS) out[key] = stamp;
        }
        return out;
      });
    }, wait + 50);
    return () => window.clearTimeout(id);
  }, [fresh]);

  function mergeLocal(next: WhatsAppOrdersResponse): WhatsAppOrdersResponse {
    if (!busy.current.size) return next;
    let orders = next.orders;
    for (const [id] of busy.current) {
      const mine = local.current.get(id);
      if (mine === undefined) continue;
      orders = mine === null ? orders.filter((o) => o.id !== id) : orders.map((o) => (o.id === id ? mine : o));
    }
    return { ...next, orders };
  }

  function put(order: WhatsAppOrder) {
    rememberRev(order);
    local.current.set(order.id, order);
    setData((current) => {
      if (!current) return current;
      const exists = current.orders.some((o) => o.id === order.id);
      return { ...current, orders: exists ? current.orders.map((o) => (o.id === order.id ? order : o)) : [order, ...current.orders] };
    });
  }

  function drop(id: string) {
    local.current.set(id, null);
    setData((current) => (current ? { ...current, orders: current.orders.filter((o) => o.id !== id) } : current));
  }

  function hold(id: string, delta: number) {
    const count = (busy.current.get(id) ?? 0) + delta;
    if (count <= 0) {
      busy.current.delete(id);
      window.setTimeout(() => {
        if (!busy.current.has(id)) local.current.delete(id);
      }, POLL_MS + 500);
    } else busy.current.set(id, count);
  }

  /** Edits to one order run one after another, in tap order. */
  const mutate: Mutate = (id, call) => {
    hold(id, 1);
    const previous = queues.current.get(id) ?? Promise.resolve();
    const run = previous.then(async () => {
      try {
        const result = await call();
        put(result.order);
        return true;
      } catch (error) {
        setNotice({ text: error instanceof Error ? error.message : String(error), tone: "error" });
        try {
          const fresh = await api.whatsappOrders();
          for (const order of fresh.orders) rememberRev(order);
          const mine = fresh.orders.find((o) => o.id === id);
          if (mine) put(mine);
        } catch {
          /* the next poll will catch up */
        }
        return false;
      } finally {
        hold(id, -1);
      }
    });
    queues.current.set(id, run);
    return run;
  };

  async function finishOrder(id: string) {
    const ok = await mutate(id, () => api.waFinish(id, revOf(id)));
    if (!ok) return;
    const billed = local.current.get(id);
    if (billed && billed.delivery.status === "failed") setNotice({ text: t.waReplyNotSent, tone: "warn" });
    else if (billed) setNotice({ text: t.waBill(billed.bill_number) + " ✓", tone: "ok" });
  }

  async function discardOrder(id: string) {
    hold(id, 1);
    try {
      await api.waDiscard(id);
      drop(id);
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : String(error), tone: "error" });
    } finally {
      hold(id, -1);
    }
  }

  useEffect(() => {
    if (!notice) return;
    const id = window.setTimeout(() => setNotice(null), notice.tone === "error" ? 6000 : 4000);
    return () => window.clearTimeout(id);
  }, [notice]);

  const orders = useMemo(
    () => [...(data?.orders ?? [])].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)),
    [data],
  );
  const open = useMemo(() => orders.filter(isOpen), [orders]);
  const bills = useMemo(() => orders.filter((order) => !isOpen(order)), [orders]);

  useEffect(() => {
    if (!open.length || catalogue !== null) return;
    let stopped = false;
    api
      .catalogue()
      .then((items) => {
        if (!stopped) setCatalogue(items);
      })
      .catch(() => {
        if (!stopped) setCatalogue([]);
      });
    return () => {
      stopped = true;
    };
  }, [open.length, catalogue]);

  const minute = Math.floor(now / 60000);
  const stats = useMemo(() => {
    const today = dayKey(new Date(minute * 60000).toISOString());
    const todays = bills.filter((order) => dayKey(order.created_at) === today);
    const value = todays.reduce((sum, order) => sum + Number(order.total || 0), 0);
    return { count: todays.length, value, last: bills[0]?.created_at ?? "" };
  }, [bills, orders, minute]);

  function ago(iso: string | number): string {
    const then = typeof iso === "number" ? iso : Date.parse(iso);
    if (!Number.isFinite(then)) return "";
    const seconds = Math.max(0, Math.round((now - then) / 1000));
    if (seconds < 5) return t.waJustNow;
    if (seconds < 60) return t.waSecondsAgo(seconds);
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) return t.waMinutesAgo(minutes);
    const hours = Math.round(minutes / 60);
    if (hours < 24) return t.waHoursAgo(hours);
    return new Date(then).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: ZONE });
  }

  const loading = data === null;
  const paused = data ? !data.replies_live : true;

  return (
    <div className="min-h-0 w-full min-w-0 flex-1 overflow-y-auto px-4 pb-32 md:px-6 lg:px-8" data-testid="whatsapp-orders">
      <section className="flex flex-wrap items-end justify-between gap-3 pb-4 pt-1 md:pt-2">
        <div className="min-w-0">
          <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.waEyebrow}</p>
          <h2 className="mt-1 text-[26px] font-semibold leading-tight tracking-tight md:text-[30px]">{t.waTitle}</h2>
          <p className="mt-1 max-w-xl text-[14px] leading-relaxed text-ink-soft">{t.waSubtitle}</p>
        </div>
        <LivePill online={online} label={online ? t.waLive : t.waReconnecting} updated={lastOk ? t.waUpdated(ago(lastOk)) : ""} />
      </section>

      {paused ? <PausedNote title={t.waPausedTitle} body={t.waPausedBody} foot={t.waPausedFoot} /> : null}

      {loading ? (
        <Skeleton />
      ) : orders.length === 0 ? (
        <EmptyState number={data?.number ?? ""} />
      ) : (
        <>
          {open.length ? (
            <section className="mb-6" data-testid="wa-open">
              <div className="mb-3 flex items-baseline gap-2">
                <h3 className="text-[18px] font-semibold tracking-tight">{t.waAttention}</h3>
                <span className="tabular rounded-full bg-marigold px-2 py-0.5 text-[12px] font-bold text-white">{open.length}</span>
              </div>
              <p className="-mt-2 mb-3 max-w-xl text-[13px] text-ink-soft">{t.waAttentionHint}</p>
              <ul className="grid items-start gap-3 lg:grid-cols-2" data-testid="wa-draft-list">
                {open.map((order) => (
                  <DraftCard
                    key={order.id}
                    order={order}
                    fresh={Boolean(fresh[order.id])}
                    lang={lang}
                    time={clock(order.created_at)}
                    ago={ago(order.created_at)}
                    catalogue={catalogue}
                    mutate={mutate}
                    onDiscard={discardOrder}
                    onFinish={finishOrder}
                  />
                ))}
              </ul>
            </section>
          ) : null}
          {open.length && bills.length ? <h3 className="mb-3 text-[18px] font-semibold tracking-tight">{t.waBillsHeading}</h3> : null}
          {bills.length ? (
            <>
            <section className="mb-4 grid grid-cols-3 gap-2 md:gap-3" data-testid="wa-stats">
              <Stat label={t.waOrdersToday} value={String(stats.count)} />
              <Stat label={t.waValueToday} value={rupee(stats.value)} />
              <Stat label={t.waLastOrder} value={stats.last ? clock(stats.last) : t.waNone} hint={stats.last ? ago(stats.last) : ""} />
            </section>
            <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="wa-order-list">
              {bills.map((order) => (
                <OrderCard
                  key={order.id}
                  order={order}
                  fresh={Boolean(fresh[order.id])}
                  lang={lang}
                  time={clock(order.created_at)}
                  ago={ago(order.created_at)}
                />
              ))}
            </ul>
            </>
          ) : null}
        </>
      )}
      {notice ? (
        <div
          className={
            "fixed bottom-24 left-1/2 z-50 flex max-w-[92vw] -translate-x-1/2 items-center gap-2 rounded-full px-4 py-2.5 text-[14px] font-medium shadow-paper md:bottom-8 " +
            (notice.tone === "error" ? "bg-[#8C2F28] text-white" : notice.tone === "warn" ? "bg-ink text-cream" : "bg-[#128C4B] text-white")
          }
          role="status"
          data-testid="wa-notice"
        >
          {notice.text}
        </div>
      ) : null}
    </div>
  );
}

function LivePill({ online, label, updated }: { online: boolean; label: string; updated: string }) {
  return (
    <div
      className="flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-[13px] shadow-paper"
      data-testid="wa-live"
      aria-live="polite"
    >
      <span className="relative flex h-2.5 w-2.5">
        {online ? <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#25D366] opacity-60" /> : null}
        <span className={"relative inline-flex h-2.5 w-2.5 rounded-full " + (online ? "bg-[#25D366]" : "bg-marigold")} />
      </span>
      <span className="font-semibold">{label}</span>
      {updated ? <span className="hidden text-ink-soft sm:inline">· {updated}</span> : null}
    </div>
  );
}

function PausedNote({ title, body, foot }: { title: string; body: string; foot: string }) {
  return (
    <aside
      className="mb-4 flex items-start gap-3 rounded-[20px] border border-marigold/30 bg-[#FFF7EA] px-4 py-3"
      data-testid="wa-paused-note"
    >
      <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-marigold/15 text-[#B86E0A]" aria-hidden>
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="8.5" />
          <path d="M12 7.8v5M12 16.2v.1" strokeLinecap="round" />
        </svg>
      </span>
      <div className="min-w-0">
        <p className="text-[12px] font-semibold uppercase tracking-[0.12em] text-[#B86E0A]">{title}</p>
        <p className="mt-0.5 text-[14px] leading-relaxed text-ink">{body}</p>
        <p className="mt-1 text-[13px] text-ink-soft">{foot}</p>
      </div>
    </aside>
  );
}

function Stat({ label, value, hint = "" }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0 rounded-[18px] bg-white px-3 py-3 shadow-paper md:px-4">
      <p className="min-h-[2.4em] text-[10.5px] font-semibold uppercase leading-[1.2] tracking-[0.1em] text-ink-soft sm:min-h-0 md:text-[12px] md:tracking-[0.12em]">{label}</p>
      <p className="tabular mt-1 truncate text-[20px] font-semibold leading-none md:text-[24px]">{value}</p>
      {hint ? <p className="mt-1 truncate text-[12px] text-ink-soft">{hint}</p> : null}
    </div>
  );
}

const STATUS_STYLE: Record<WhatsAppDelivery, string> = {
  sending: "bg-ink/5 text-ink-soft",
  accepted: "bg-[#EBF0FA] text-[#2C4482]",
  sent: "bg-[#EBF0FA] text-[#2C4482]",
  delivered: "bg-[#EBF0FA] text-[#2C4482]",
  read: "bg-[#E3F5EA] text-[#17663A]",
  failed: "bg-[#F8E6E3] text-[#8C2F28]",
};

function StatusChip({ status, error }: { status: WhatsAppDelivery; error: string }) {
  const { t } = useLang();
  const label: Record<WhatsAppDelivery, string> = {
    sending: t.waStatusSending,
    accepted: t.waStatusAccepted,
    sent: t.waStatusSent,
    delivered: t.waStatusDelivered,
    read: t.waStatusRead,
    failed: t.waStatusFailed,
  };
  const known = (status in STATUS_STYLE ? status : "sending") as WhatsAppDelivery;
  return (
    <span
      className={"inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-semibold " + STATUS_STYLE[known]}
      title={error || undefined}
      data-testid="wa-status"
      data-status={known}
    >
      <StatusGlyph status={known} />
      <span className="truncate">{label[known]}</span>
    </span>
  );
}

function StatusGlyph({ status }: { status: WhatsAppDelivery }) {
  if (status === "sending") {
    return (
      <span className="flex gap-0.5" aria-hidden>
        {[0, 1, 2].map((dot) => (
          <span key={dot} className="bb-dot h-1 w-1 rounded-full bg-current" style={{ animationDelay: dot * 0.15 + "s" }} />
        ))}
      </span>
    );
  }
  if (status === "failed") {
    return (
      <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
        <circle cx="8" cy="8" r="6" />
        <path d="M8 4.8v3.6M8 10.9v.1" strokeLinecap="round" />
      </svg>
    );
  }
  const double = status === "delivered" || status === "read";
  return (
    <svg viewBox="0 0 20 16" className="h-3.5 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
      <path d="M2.5 8.5l3 3 6-7" strokeLinecap="round" strokeLinejoin="round" />
      {double ? <path d="M9.5 11.5l6-7" strokeLinecap="round" /> : null}
    </svg>
  );
}

function OrderCard({
  order,
  fresh,
  lang,
  time,
  ago,
}: {
  order: WhatsAppOrder;
  fresh: boolean;
  lang: string;
  time: string;
  ago: string;
}) {
  const { t } = useLang();
  const items = order.items;
  const shown = items.slice(0, 5);
  const more = items.length - shown.length;
  return (
    <li
      className={
        "relative flex flex-col rounded-[22px] bg-white p-4 shadow-paper transition-shadow " +
        (fresh ? "bb-wa-new ring-2 ring-marigold/70" : "ring-0")
      }
      data-testid="wa-order"
      data-fresh={fresh ? "1" : undefined}
    >
      <div className="flex items-start gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[#E7F8EE] text-[#128C4B]" aria-hidden>
          <ChatIcon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="tabular truncate text-[16px] font-semibold">{order.sender}</p>
          <p className="truncate text-[12.5px] text-ink-soft">
            {order.kind === "text" ? t.waTextMessage : t.waVoiceNote} · {time} · {ago}
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {fresh ? (
            <span className="rounded-full bg-marigold px-2 py-0.5 text-[11px] font-bold uppercase tracking-[0.08em] text-white">{t.waNew}</span>
          ) : null}
          <span className="rounded-full bg-cream px-2 py-0.5 text-[12px] font-semibold text-ink-soft">{t.waBill(order.bill_number)}</span>
          {order.edited ? <span className="text-[11px] font-medium text-[#128C4B]">{t.waEditedHere}</span> : null}
        </div>
      </div>

      {order.customer_name ? <p className="mt-2 text-[13px] text-ink-soft">{t.waFor(order.customer_name)}</p> : null}

      <ul className="mt-3 divide-y divide-ink/5 rounded-2xl bg-cream/70 px-3">
        {shown.map((item, index) => (
          <li key={index} className="flex items-baseline justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="truncate text-[14px] font-medium">{lang === "hi" && item.name_hi ? item.name_hi : item.name}</p>
              <p className="tabular text-[12px] text-ink-soft">
                {item.qty} {UNIT[item.unit] ?? item.unit} × {rupee(item.unit_price, true)}
              </p>
            </div>
            <p className="tabular shrink-0 text-[14px] font-semibold">{rupee(item.amount, true)}</p>
          </li>
        ))}
        {more > 0 ? <li className="py-2 text-[12.5px] text-ink-soft">+ {t.waItems(more)}</li> : null}
      </ul>

      {order.unpriced.length ? <p className="mt-2 text-[12.5px] text-[#8C5A12]">{t.waNotPriced(order.unpriced.join(", "))}</p> : null}

      <div className="mt-auto flex items-end justify-between gap-3 pt-3">
        <div className="min-w-0">
          <StatusChip status={order.delivery.status} error={order.delivery.error} />
          {order.delivery.status === "failed" && order.delivery.error ? (
            <p className="mt-1 line-clamp-2 text-[11.5px] leading-snug text-[#8C2F28]/80">{order.delivery.error}</p>
          ) : null}
          {order.status === "billed" && order.delivery.status === "failed" ? (
            <button
              type="button"
              className="mt-2 h-11 rounded-full bg-ink px-4 text-[13px] font-semibold text-white"
              onClick={() => void api.waResend(order.id)}
            >
              Send bill again
            </button>
          ) : null}
        </div>
        <div className="shrink-0 text-right">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-soft">{t.waTotal}</p>
          <p className="tabular text-[22px] font-semibold leading-none">{rupee(order.total)}</p>
        </div>
      </div>
      <BillActions order={order} />
    </li>
  );
}

function Skeleton() {
  return (
    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" aria-hidden>
      {[0, 1, 2].map((key) => (
        <li key={key} className="h-[220px] animate-pulse rounded-[22px] bg-white/70 shadow-paper" />
      ))}
    </ul>
  );
}

function EmptyState({ number }: { number: string }) {
  const { t } = useLang();
  const steps = [t.waEmptyStep1(number), t.waEmptyStep2, t.waEmptyStep3];
  return (
    <section
      className="mx-auto mt-2 grid max-w-3xl items-center gap-6 rounded-[32px] bg-white p-6 shadow-paper md:grid-cols-[minmax(0,1fr)_240px] md:p-8"
      data-testid="wa-empty"
    >
      <div className="min-w-0">
        <h3 className="text-[24px] font-semibold leading-tight tracking-tight">{t.waEmptyTitle}</h3>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">{t.waEmptyBody}</p>
        <ol className="mt-5 grid gap-3">
          {steps.map((step, index) => (
            <li key={index} className="flex items-start gap-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-ink text-[13px] font-semibold text-cream">{index + 1}</span>
              <div className="min-w-0 pt-0.5">
                <p className="text-[15px] font-medium">{step}</p>
                {index === 1 ? <p className="mt-1 text-[14px] text-[#B86E0A]">{t.waEmptyExample}</p> : null}
              </div>
            </li>
          ))}
        </ol>
        <p className="mt-6 flex items-center gap-2 text-[13px] text-ink-soft">
          <span className="flex gap-1" aria-hidden>
            {[0, 1, 2].map((dot) => (
              <span key={dot} className="bb-dot h-1.5 w-1.5 rounded-full bg-[#25D366]" style={{ animationDelay: dot * 0.18 + "s" }} />
            ))}
          </span>
          {t.waWaiting}
        </p>
      </div>
      <PhoneArt />
    </section>
  );
}

/** A small drawing: a voice note in a chat, turning into a bill. Decorative. */
function PhoneArt() {
  return (
    <div className="relative mx-auto w-[210px]" aria-hidden>
      <div className="rounded-[34px] bg-ink p-2.5 shadow-paper">
        <div className="overflow-hidden rounded-[26px] bg-[#EFE7DC]">
          <div className="flex items-center gap-2 bg-[#128C4B] px-3 py-2.5 text-white">
            <span className="grid h-6 w-6 place-items-center rounded-full bg-white/20">
              <ChatIcon className="h-3.5 w-3.5" />
            </span>
            <span className="text-[12px] font-semibold">Your shop</span>
          </div>
          <div className="space-y-2 px-3 pb-4 pt-6">
            <div className="ml-auto flex w-[88%] items-center gap-2 rounded-2xl rounded-tr-sm bg-[#DCF8C6] px-2.5 py-2 shadow-sm">
              <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[#128C4B] text-white">
                <svg viewBox="0 0 12 12" className="ml-0.5 h-2.5 w-2.5" fill="currentColor">
                  <path d="M3 2l7 4-7 4z" />
                </svg>
              </span>
              <span className="flex h-5 flex-1 items-center gap-[2px]">
                {[6, 12, 18, 10, 16, 8, 14, 20, 9, 13, 7, 15, 11].map((h, i) => (
                  <span key={i} className="w-[2.5px] rounded-full bg-[#128C4B]/60" style={{ height: h }} />
                ))}
              </span>
              <span className="text-[9px] text-ink-soft">0:04</span>
            </div>
            <div className="mx-auto mt-4 w-[80%] rounded-2xl bg-white px-3 py-2.5 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="h-2 w-12 rounded-full bg-ink/15" />
                <span className="h-2 w-6 rounded-full bg-marigold/60" />
              </div>
              <div className="mt-2 space-y-1.5">
                <span className="block h-1.5 w-full rounded-full bg-ink/10" />
                <span className="block h-1.5 w-4/5 rounded-full bg-ink/10" />
                <span className="block h-1.5 w-3/5 rounded-full bg-ink/10" />
              </div>
              <div className="mt-2.5 flex justify-end">
                <span className="h-3 w-10 rounded-full bg-ink/80" />
              </div>
            </div>
          </div>
        </div>
      </div>
      <span className="absolute -right-3 top-16 grid h-9 w-9 place-items-center rounded-full bg-marigold text-white shadow-mic">
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="9" y="3.5" width="6" height="10" rx="3" />
          <path d="M6.5 11a5.5 5.5 0 0 0 11 0" strokeLinecap="round" />
        </svg>
      </span>
    </div>
  );
}

// ---- editable orders ---------------------------------------------------------------

const GST_SLABS = ["0", "5", "12", "18"];

const UNITS = ["kg", "g", "l", "ml", "packet", "piece", "dozen"];

function stepFor(unit: string): number {
  if (unit === "kg" || unit === "l") return 0.5;
  if (unit === "g" || unit === "ml") return 50;
  return 1;
}

function trimQty(value: number): string {
  const fixed = Math.round(value * 1000) / 1000;
  return String(fixed);
}

function itemName(lang: string, name: string, nameHi: string): string {
  return lang === "hi" && nameHi ? nameHi : name;
}

type Mutate = (id: string, call: () => Promise<{ order: WhatsAppOrder }>) => Promise<boolean>;

/** Latest revision seen for each open order, read when a queued edit actually runs. */
const revs = new Map<string, number>();

function revOf(id: string): number | undefined {
  return revs.get(id);
}

function rememberRev(order: WhatsAppOrder) {
  if (typeof order.rev === "number") revs.set(order.id, order.rev);
}

function DraftCard({
  order,
  fresh,
  lang,
  time,
  ago,
  catalogue,
  mutate,
  onDiscard,
  onFinish,
}: {
  order: WhatsAppOrder;
  fresh: boolean;
  lang: string;
  time: string;
  ago: string;
  catalogue: CatalogueItem[] | null;
  mutate: Mutate;
  onDiscard: (id: string) => Promise<void>;
  onFinish: (id: string) => Promise<void>;
}) {
  const { t } = useLang();
  const [confirming, setConfirming] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const lines = order.lines ?? [];
  const choices = order.choices ?? [];
  const blockers = order.blockers ?? [];
  const ready = blockers.length === 0 && order.status !== "billing";
  const needsInfo = order.status === "needs_info";
  const totals = order.totals;

  async function finish() {
    if (!ready || finishing) return;
    setFinishing(true);
    try {
      await onFinish(order.id);
    } finally {
      setFinishing(false);
    }
  }

  return (
    <li
      className={
        "relative flex flex-col rounded-[24px] bg-white shadow-paper " +
        (fresh ? "bb-wa-new ring-2 ring-marigold/70" : needsInfo ? "ring-1 ring-marigold/40" : "ring-1 ring-[#25D366]/30")
      }
      data-testid="wa-draft"
      data-status={order.status}
    >
      <div className="flex items-start gap-3 px-4 pt-4">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[#E7F8EE] text-[#128C4B]" aria-hidden>
          <ChatIcon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="tabular truncate text-[16px] font-semibold">{order.sender}</p>
          <p className="truncate text-[12.5px] text-ink-soft">
            {order.kind === "text" ? t.waTextMessage : t.waVoiceNote} · {time} · {ago}
          </p>
        </div>
        <span
          className={
            "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-semibold " +
            (needsInfo ? "bg-[#FFF1DC] text-[#9A5A07]" : "bg-[#E3F5EA] text-[#17663A]")
          }
          data-testid="wa-draft-status"
        >
          <span className={"h-1.5 w-1.5 rounded-full " + (needsInfo ? "bg-marigold" : "bg-[#25D366]")} aria-hidden />
          {order.status === "billing" ? t.waBilling : needsInfo ? t.waNeedsInfo : t.waReady}
        </span>
      </div>

      {order.customer_reply ? <CustomerReplied reply={order.customer_reply} edited={Boolean(order.shop_edited)} /> : null}

      {order.question ? <QuestionBubble order={order} /> : null}

      {order.heard ? (
        <details className="group mx-4 mt-2" data-testid="wa-heard">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[12.5px] font-medium text-ink-soft">
            <svg viewBox="0 0 12 12" className="h-3 w-3 transition-transform group-open:rotate-90" fill="currentColor" aria-hidden>
              <path d="M4 2.5l4 3.5-4 3.5z" />
            </svg>
            {t.waHeard}
          </summary>
          <p className="mt-1.5 whitespace-pre-line rounded-xl bg-cream/80 px-3 py-2 text-[13px] italic leading-relaxed text-ink">{order.heard}</p>
        </details>
      ) : null}

      <div className="mt-3 grid gap-2 px-4">
        {choices.map((choice) => (
          <ChoiceBlock key={"c" + choice.index + choice.heard} order={order} choice={choice} lang={lang} mutate={mutate} />
        ))}
      </div>

      <ul className="mx-4 mt-2 divide-y divide-ink/5 rounded-2xl bg-cream/70 px-3" data-testid="wa-lines">
        {lines.length === 0 ? <li className="py-3 text-[13px] text-ink-soft">{t.waNoItems}</li> : null}
        {lines.map((line) => (
          <LineRow key={line.index + ":" + line.name} order={order} line={line} lang={lang} mutate={mutate} />
        ))}
      </ul>

      <div className="px-4">
        <AddItem order={order} catalogue={catalogue} lang={lang} mutate={mutate} />
      </div>

      <DetailsRow order={order} mutate={mutate} />

      <div className="mt-auto border-t border-ink/5 px-4 pb-4 pt-3">
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0">
            {blockers.length ? (
              <p className="flex items-center gap-1.5 text-[12.5px] font-medium text-[#9A5A07]" data-testid="wa-blockers">
                <span className="h-1.5 w-1.5 rounded-full bg-marigold" aria-hidden />
                {t.waToFix(blockers.length)}
              </p>
            ) : (
              <p className="text-[12.5px] text-ink-soft">{totals ? t.waInclGst(rupee(totals.gst, true)) : ""}</p>
            )}
          </div>
          <div className="shrink-0 text-right">
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-soft">{t.waTotal}</p>
            <p className="tabular text-[24px] font-semibold leading-none" data-testid="wa-draft-total">
              {rupee(order.total, true)}
            </p>
          </div>
        </div>

        {confirming ? (
          <div className="mt-3 flex items-center gap-2 rounded-2xl bg-[#F8E6E3] px-3 py-2">
            <p className="min-w-0 flex-1 text-[13.5px] font-medium text-[#8C2F28]">{t.waDiscardAsk}</p>
            <button type="button" className="h-9 rounded-full px-3 text-[13px] font-semibold text-ink-soft" onClick={() => setConfirming(false)}>
              {t.waKeep}
            </button>
            <button
              type="button"
              className="h-9 rounded-full bg-[#8C2F28] px-4 text-[13px] font-semibold text-white"
              data-testid="wa-discard-confirm"
              onClick={() => void onDiscard(order.id)}
            >
              {t.waDiscard}
            </button>
          </div>
        ) : (
          <div className="mt-3 flex items-center gap-2">
            <button
              type="button"
              className="h-12 rounded-full border border-ink/10 px-4 text-[14px] font-semibold text-ink-soft transition-colors hover:border-[#8C2F28]/30 hover:text-[#8C2F28]"
              data-testid="wa-discard"
              onClick={() => setConfirming(true)}
            >
              {t.waDiscard}
            </button>
            <button
              type="button"
              className="flex h-12 flex-1 items-center justify-center gap-2 rounded-full bg-ink text-[15px] font-semibold text-cream shadow-paper transition-opacity disabled:cursor-not-allowed disabled:opacity-40"
              disabled={!ready || finishing}
              data-testid="wa-create-bill"
              onClick={() => void finish()}
            >
              {finishing ? (
                <span className="flex gap-1" aria-hidden>
                  {[0, 1, 2].map((dot) => (
                    <span key={dot} className="bb-dot h-1.5 w-1.5 rounded-full bg-current" style={{ animationDelay: dot * 0.15 + "s" }} />
                  ))}
                </span>
              ) : (
                <BillIcon className="h-[18px] w-[18px]" />
              )}
              {finishing ? t.waBilling : t.waCreateBill}
            </button>
          </div>
        )}
      </div>
    </li>
  );
}

function QuestionBubble({ order }: { order: WhatsAppOrder }) {
  const { t } = useLang();
  const failed = order.delivery.status === "failed";
  return (
    <div className="mx-4 mt-3" data-testid="wa-question">
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-soft">{t.waAsked}</p>
      <div className="relative max-w-[92%] rounded-2xl rounded-tl-sm bg-[#E7F8EE] px-3 py-2 text-[13.5px] leading-relaxed text-ink">
        <p className="whitespace-pre-line">{order.question}</p>
      </div>
      <div className="mt-1.5">
        <StatusChip status={order.delivery.status} error={order.delivery.error} />
        {failed && order.delivery.error ? (
          <p className="mt-1 line-clamp-2 text-[11.5px] leading-snug text-[#8C2F28]/80">{order.delivery.error}</p>
        ) : null}
      </div>
    </div>
  );
}

function ChoiceBlock({ order, choice, lang, mutate }: { order: WhatsAppOrder; choice: WhatsAppChoice; lang: string; mutate: Mutate }) {
  const { t } = useLang();
  const [picked, setPicked] = useState<number | null>(null);
  const qty = Number(choice.qty || "1");
  async function pick(itemId: number) {
    setPicked(itemId);
    const ok = await mutate(order.id, () => api.waChoose(order.id, choice.index, itemId, revOf(order.id)));
    if (!ok) setPicked(null);
  }
  return (
    <div className="rounded-2xl border border-marigold/40 bg-[#FFF7EA] px-3 py-2.5" data-testid="wa-choice">
      <div className="flex items-baseline justify-between gap-2">
        <p className="min-w-0 text-[14px] font-semibold">{t.waPickWhich(choice.heard)}</p>
        <span className="tabular shrink-0 text-[12px] text-ink-soft">
          {trimQty(qty)} {choice.unit ? UNIT[choice.unit] ?? choice.unit : ""}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        {choice.candidates.map((candidate) => {
          const on = picked === candidate.item_id;
          return (
            <button
              key={candidate.item_id}
              type="button"
              disabled={picked !== null}
              onClick={() => void pick(candidate.item_id)}
              className={
                "flex min-h-[40px] items-center gap-2 rounded-full border px-3 text-[13.5px] font-medium transition-colors " +
                (on ? "border-ink bg-ink text-cream" : "border-ink/10 bg-white text-ink hover:border-ink/30")
              }
              data-testid="wa-choice-option"
            >
              <span>{itemName(lang, candidate.name, candidate.name_hi)}</span>
              <span className={"tabular text-[12px] " + (on ? "text-cream/70" : "text-ink-soft")}>{rupee(candidate.price)}</span>
            </button>
          );
        })}
      </div>
      <button
        type="button"
        className="mt-2 text-[12.5px] font-medium text-ink-soft underline decoration-ink/20 underline-offset-2"
        onClick={() => void mutate(order.id, () => api.waDropChoice(order.id, choice.index, revOf(order.id)))}
      >
        {t.waLeaveOff}
      </button>
    </div>
  );
}

function LineRow({ order, line, lang, mutate }: { order: WhatsAppOrder; line: WhatsAppDraftLine; lang: string; mutate: Mutate }) {
  const { t } = useLang();
  const [qty, setQty] = useState(line.qty);
  const [rate, setRate] = useState(line.unit_price ? String(Number(line.unit_price)) : "");
  useEffect(() => setQty(line.qty), [line.qty]);
  useEffect(() => setRate(line.unit_price ? String(Number(line.unit_price)) : ""), [line.unit_price]);
  const step = stepFor(line.unit);
  const unpriced = !line.unit_price;
  const name = itemName(lang, line.name, line.name_hi);

  function sendQty(next: string) {
    const value = Number(next);
    if (!Number.isFinite(value) || value <= 0) {
      setQty(line.qty);
      return;
    }
    const text = trimQty(value);
    setQty(text);
    if (text !== line.qty) void mutate(order.id, () => api.waEditLine(order.id, line.index, { qty: text }, revOf(order.id)));
  }

  function sendRate() {
    const value = Number(rate);
    if (!rate.trim()) return;
    if (!Number.isFinite(value) || value <= 0) {
      setRate(line.unit_price ? String(Number(line.unit_price)) : "");
      return;
    }
    if (line.unit_price && Number(line.unit_price) === value) return;
    void mutate(order.id, () => api.waEditLine(order.id, line.index, { unit_price: String(value) }, revOf(order.id)));
  }

  return (
    <li className="py-2.5" data-testid="wa-line" data-unpriced={unpriced ? "1" : undefined}>
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 flex-1 text-[14.5px] font-medium leading-snug">{name}</p>
        <p className={"tabular shrink-0 text-[14.5px] font-semibold " + (unpriced ? "text-[#9A5A07]" : "")}>
          {line.amount !== null ? rupee(line.amount, true) : <span className="text-[12.5px] font-semibold">{t.waRateNeeded}</span>}
        </p>
        <button
          type="button"
          className="-mr-1 grid h-7 w-7 shrink-0 place-items-center rounded-full text-ink-soft transition-colors hover:bg-[#F8E6E3] hover:text-[#8C2F28]"
          aria-label={t.waRemove + " " + name}
          data-testid="wa-line-remove"
          onClick={() => void mutate(order.id, () => api.waRemoveLine(order.id, line.index, revOf(order.id)))}
        >
          <TrashIcon className="h-4 w-4" />
        </button>
      </div>
      <div className="mt-2 flex items-center gap-1.5 sm:gap-2">
        <div className="flex h-10 shrink-0 items-center rounded-full border border-ink/10 bg-white">
          <button
            type="button"
            className="grid h-10 w-8 place-items-center text-[18px] text-ink disabled:opacity-30 sm:w-9"
            aria-label={t.decrease + " " + name}
            disabled={Number(qty) - step <= 0}
            data-testid="wa-qty-dec"
            onClick={() => sendQty(trimQty(Number(qty) - step))}
          >
            −
          </button>
          <input
            value={qty}
            inputMode="decimal"
            aria-label={name}
            className="tabular w-10 bg-transparent text-center text-[14px] font-semibold outline-none sm:w-11"
            data-testid="wa-qty"
            onChange={(event) => setQty(event.target.value.replace(/[^0-9.]/g, ""))}
            onBlur={() => sendQty(qty)}
            onKeyDown={(event) => {
              if (event.key === "Enter") (event.target as HTMLInputElement).blur();
            }}
          />
          <button
            type="button"
            className="grid h-10 w-8 place-items-center text-[18px] text-ink sm:w-9"
            aria-label={t.increase + " " + name}
            data-testid="wa-qty-inc"
            onClick={() => sendQty(trimQty(Number(qty) + step))}
          >
            +
          </button>
        </div>
        <select
          value={line.unit}
          aria-label={t.waUnit + " " + name}
          className="h-10 shrink-0 rounded-full border border-ink/10 bg-white px-1.5 text-[12.5px] font-medium text-ink-soft outline-none"
          data-testid="wa-unit"
          onChange={(event) => void mutate(order.id, () => api.waEditLine(order.id, line.index, { unit: event.target.value }, revOf(order.id)))}
        >
          {UNITS.includes(line.unit) ? null : <option value={line.unit}>{line.unit}</option>}
          {UNITS.map((unit) => (
            <option key={unit} value={unit}>
              {UNIT[unit] ?? unit}
            </option>
          ))}
        </select>
        <label
          className={
            "ml-auto flex h-10 min-w-0 items-center gap-1 rounded-full border bg-white pl-3 pr-1 " +
            (unpriced ? "border-marigold ring-2 ring-marigold/25" : "border-ink/10")
          }
        >
          <span className="text-[13px] text-ink-soft">₹</span>
          <input
            value={rate}
            inputMode="decimal"
            placeholder={t.waRate}
            aria-label={t.waRate + " " + name}
            className="tabular w-[58px] min-w-0 bg-transparent text-[14px] font-semibold outline-none placeholder:text-[12.5px] placeholder:font-medium placeholder:text-[#B86E0A]/80 sm:w-[76px]"
            data-testid="wa-rate"
            onChange={(event) => setRate(event.target.value.replace(/[^0-9.]/g, ""))}
            onBlur={sendRate}
            onKeyDown={(event) => {
              if (event.key === "Enter") (event.target as HTMLInputElement).blur();
            }}
          />
          <span className="hidden text-[11px] font-semibold uppercase tracking-[0.08em] text-ink-soft sm:inline">{t.waGst}</span>
          <select
            value={String(Number(line.gst_rate || "0"))}
            aria-label={t.waGst + " " + name}
            className="h-8 shrink-0 rounded-full bg-cream px-1.5 text-[12px] font-semibold text-ink-soft outline-none"
            data-testid="wa-gst"
            onChange={(event) => void mutate(order.id, () => api.waEditLine(order.id, line.index, { gst_rate: event.target.value }, revOf(order.id)))}
          >
            {GST_SLABS.map((slab) => (
              <option key={slab} value={slab}>
                {slab}%
              </option>
            ))}
          </select>
        </label>
      </div>
    </li>
  );
}

function AddItem({ order, catalogue, lang, mutate }: { order: WhatsAppOrder; catalogue: CatalogueItem[] | null; lang: string; mutate: Mutate }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const items = catalogue ?? [];
    if (!needle) return items.slice(0, 6);
    return items
      .filter((item) =>
        [item.name, item.name_hi, ...(item.aliases ?? [])].some((text) => (text || "").toLowerCase().includes(needle)),
      )
      .slice(0, 6);
  }, [catalogue, query]);

  if (!open) {
    return (
      <button
        type="button"
        className="mt-2 flex h-10 items-center gap-1.5 rounded-full px-1 text-[14px] font-semibold text-[#128C4B]"
        data-testid="wa-add-item"
        onClick={() => setOpen(true)}
      >
        <span className="grid h-6 w-6 place-items-center rounded-full bg-[#E7F8EE] text-[16px] leading-none" aria-hidden>
          +
        </span>
        {t.waAddItem}
      </button>
    );
  }

  return (
    <div className="mt-2 rounded-2xl border border-ink/10 bg-white p-2">
      <div className="flex items-center gap-2">
        <input
          ref={input}
          value={query}
          placeholder={t.waSearchItems}
          className="h-10 min-w-0 flex-1 rounded-full bg-cream px-4 text-[14px] outline-none"
          data-testid="wa-add-search"
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Escape") setOpen(false);
          }}
        />
        <button type="button" className="h-10 rounded-full px-3 text-[13px] font-semibold text-ink-soft" onClick={() => setOpen(false)}>
          {t.waCancel}
        </button>
      </div>
      <ul className="mt-1 max-h-60 overflow-y-auto">
        {catalogue === null ? <li className="h-10 animate-pulse rounded-xl bg-cream/80" /> : null}
        {catalogue !== null && matches.length === 0 ? <li className="px-3 py-2 text-[13px] text-ink-soft">{t.waNoMatches}</li> : null}
        {matches.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className="flex min-h-[44px] w-full items-center justify-between gap-3 rounded-xl px-3 text-left hover:bg-cream"
              data-testid="wa-add-option"
              onClick={() => {
                setOpen(false);
                setQuery("");
                void mutate(order.id, () => api.waAddLine(order.id, item.id, undefined, revOf(order.id)));
              }}
            >
              <span className="min-w-0 truncate text-[14px] font-medium">{itemName(lang, item.name, item.name_hi)}</span>
              <span className="tabular shrink-0 text-[12.5px] text-ink-soft">
                {rupee(item.price)} / {UNIT[item.unit] ?? item.unit}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function BillActions({ order }: { order: WhatsAppOrder }) {
  const { t } = useLang();
  if (!order.has_pdf && !order.share_text) return null;
  async function share() {
    const text = order.share_text || "";
    const nav = navigator as Navigator & { share?: (data: { text?: string; title?: string }) => Promise<void> };
    if (nav.share) {
      try {
        await nav.share({ text, title: t.waBill(order.bill_number) });
        return;
      } catch {
        /* cancelled: fall through to WhatsApp */
      }
    }
    window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener");
  }
  return (
    <div className="mt-3 flex gap-2">
      {order.has_pdf ? (
        <a
          href={api.waPdfUrl(order.id)}
          target="_blank"
          rel="noopener"
          className="flex h-10 flex-1 items-center justify-center gap-1.5 rounded-full border border-ink/10 text-[13.5px] font-semibold text-ink hover:border-ink/30"
          data-testid="wa-pdf"
        >
          <BillIcon className="h-4 w-4" />
          {t.waPdf}
        </a>
      ) : null}
      {order.share_text ? (
        <button
          type="button"
          className="flex h-10 flex-1 items-center justify-center gap-1.5 rounded-full bg-[#25D366]/10 text-[13.5px] font-semibold text-[#128C4B] hover:bg-[#25D366]/20"
          data-testid="wa-share"
          onClick={() => void share()}
        >
          <SendIcon className="h-4 w-4" />
          {t.waShare}
        </button>
      ) : null}
    </div>
  );
}

function CustomerReplied({ reply, edited }: { reply: { count: number; text: string; at: string }; edited: boolean }) {
  const { t } = useLang();
  return (
    <div className="mx-4 mt-3 flex items-start gap-2 rounded-2xl bg-[#EBF0FA] px-3 py-2" data-testid="wa-customer-replied">
      <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-[#2C4482]/10 text-[#2C4482]" aria-hidden>
        <ChatIcon className="h-3 w-3" />
      </span>
      <div className="min-w-0">
        <p className="text-[12.5px] font-semibold text-[#2C4482]">
          {t.waCustomerReplied}
          {reply.count > 1 ? <span className="font-medium"> · {reply.count}</span> : null}
        </p>
        {reply.text ? <p className="mt-0.5 line-clamp-2 text-[13px] italic text-ink">“{reply.text}”</p> : null}
        {edited ? <p className="mt-0.5 text-[12px] text-ink-soft">{t.waEditsKept}</p> : null}
      </div>
    </div>
  );
}

function DetailsRow({ order, mutate }: { order: WhatsAppOrder; mutate: Mutate }) {
  const { t } = useLang();
  const savedName = order.customer_name ?? "";
  const savedKind = order.discount_kind || "";
  const savedValue = savedKind ? String(Number(order.discount_value || "0")) : "";
  const [name, setName] = useState(savedName);
  const [kind, setKind] = useState(savedKind || "percent");
  const [value, setValue] = useState(savedValue);
  useEffect(() => setName(savedName), [savedName]);
  useEffect(() => {
    if (savedKind) setKind(savedKind);
    setValue(savedValue);
  }, [savedKind, savedValue]);
  const discount = order.totals?.discount;

  function sendName() {
    const next = name.trim();
    if (next === savedName) return;
    void mutate(order.id, () => api.waDetails(order.id, { customer_name: next }, revOf(order.id)));
  }

  function sendDiscount(nextKind = kind, nextValue = value) {
    const clean = nextValue.trim();
    if (!clean || Number(clean) === 0) {
      if (!savedKind) return;
      void mutate(order.id, () => api.waDetails(order.id, { discount_kind: "", discount_value: "0" }, revOf(order.id)));
      return;
    }
    const amount = Number(clean);
    if (!Number.isFinite(amount) || amount < 0 || (nextKind === "percent" && amount > 100)) {
      setValue(savedValue);
      return;
    }
    if (nextKind === savedKind && amount === Number(savedValue || "0")) return;
    void mutate(order.id, () => api.waDetails(order.id, { discount_kind: nextKind, discount_value: String(amount) }, revOf(order.id)));
  }

  return (
    <div className="mx-4 mt-3 grid gap-2 rounded-2xl border border-ink/5 bg-white px-3 py-2.5 sm:grid-cols-2" data-testid="wa-details">
      <label className="flex min-w-0 items-center gap-2">
        <span className="w-[68px] shrink-0 text-[12px] font-semibold uppercase tracking-[0.08em] text-ink-soft">{t.waCustomer}</span>
        <input
          value={name}
          placeholder={t.waCustomerPlaceholder}
          aria-label={t.waCustomer}
          maxLength={80}
          className="h-10 min-w-0 flex-1 rounded-full bg-cream px-3 text-[14px] outline-none placeholder:text-ink-soft/70"
          data-testid="wa-customer"
          onChange={(event) => setName(event.target.value)}
          onBlur={sendName}
          onKeyDown={(event) => {
            if (event.key === "Enter") (event.target as HTMLInputElement).blur();
          }}
        />
      </label>
      <div className="flex min-w-0 items-center gap-2">
        <span className="w-[68px] shrink-0 text-[12px] font-semibold uppercase tracking-[0.08em] text-ink-soft">{t.waDiscount}</span>
        <div className="flex h-10 min-w-0 flex-1 items-center rounded-full bg-cream pl-3 pr-1">
          <input
            value={value}
            inputMode="decimal"
            placeholder="0"
            aria-label={t.waDiscount}
            className="tabular w-full min-w-0 bg-transparent text-[14px] font-semibold outline-none"
            data-testid="wa-discount"
            onChange={(event) => setValue(event.target.value.replace(/[^0-9.]/g, ""))}
            onBlur={() => sendDiscount()}
            onKeyDown={(event) => {
              if (event.key === "Enter") (event.target as HTMLInputElement).blur();
            }}
          />
          <div className="flex shrink-0 rounded-full bg-white p-0.5" role="group" aria-label={t.waDiscount}>
            {(["percent", "flat"] as const).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={kind === option}
                className={
                  "h-8 min-w-[34px] rounded-full px-2 text-[12.5px] font-semibold transition-colors " +
                  (kind === option ? "bg-ink text-cream" : "text-ink-soft")
                }
                data-testid={"wa-discount-" + option}
                onClick={() => {
                  setKind(option);
                  sendDiscount(option, value);
                }}
              >
                {option === "percent" ? "%" : "₹"}
              </button>
            ))}
          </div>
        </div>
        {discount && Number(discount) > 0 ? (
          <span className="tabular shrink-0 text-[12px] font-medium text-[#128C4B]">−{rupee(discount, true)}</span>
        ) : null}
      </div>
    </div>
  );
}
