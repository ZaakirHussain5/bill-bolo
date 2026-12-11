import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { ChatIcon } from "./icons";
import { rupee } from "./speech";
import type { WhatsAppDelivery, WhatsAppOrder, WhatsAppOrdersResponse } from "./types";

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

/** Orders view: bills made from WhatsApp voice notes, polled every few seconds. */
export function WhatsAppOrders() {
  const { t, lang } = useLang();
  const [data, setData] = useState<WhatsAppOrdersResponse | null>(null);
  const [online, setOnline] = useState(true);
  const [lastOk, setLastOk] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [fresh, setFresh] = useState<Record<string, number>>({});
  const seen = useRef<Set<string> | null>(null);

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
        setData(next);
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

  const orders = useMemo(
    () => [...(data?.orders ?? [])].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)),
    [data],
  );

  const minute = Math.floor(now / 60000);
  const stats = useMemo(() => {
    const today = dayKey(new Date(minute * 60000).toISOString());
    const todays = orders.filter((order) => dayKey(order.created_at) === today);
    const value = todays.reduce((sum, order) => sum + Number(order.total || 0), 0);
    return { count: todays.length, value, last: orders[0]?.created_at ?? "" };
  }, [orders, minute]);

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
          <section className="mb-4 grid grid-cols-3 gap-2 md:gap-3" data-testid="wa-stats">
            <Stat label={t.waOrdersToday} value={String(stats.count)} />
            <Stat label={t.waValueToday} value={rupee(stats.value)} />
            <Stat label={t.waLastOrder} value={stats.last ? clock(stats.last) : t.waNone} hint={stats.last ? ago(stats.last) : ""} />
          </section>
          <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="wa-order-list">
            {orders.map((order) => (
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
      )}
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
        </div>
        <div className="shrink-0 text-right">
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-soft">{t.waTotal}</p>
          <p className="tabular text-[22px] font-semibold leading-none">{rupee(order.total)}</p>
        </div>
      </div>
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
