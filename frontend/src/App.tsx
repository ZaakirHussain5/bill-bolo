import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, setApiLang } from "./api";
import { Billing, type MicControl } from "./Billing";
import { Catalogue } from "./Catalogue";
import { CustomersPage } from "./CustomersPage";
import { History } from "./History";
import { LayoutEditor } from "./LayoutEditor";
import { Receipt } from "./Receipt";
import { Reports } from "./Reports";
import { WhatsAppOrders } from "./WhatsAppOrders";
import { BillIcon, ChartIcon, ChatIcon, ClockIcon, LayoutIcon, MicIcon, MoreIcon, PersonIcon, ShelfIcon, Waveform } from "./icons";
import { LAYOUT_KEY, layoutFrom, paperClass, readLayout, writeLayout, type LayoutSettings } from "./layout";
import { LANGS, LangContext, STRINGS, isLang, storeLang, storedLang, useLang, type Lang } from "./i18n";
import { BOOT_OFFLINE_KEY, readDraft } from "./offline";
import { rupee } from "./speech";
import type { AppConfig, Bill, CustomerRecord, Effect, Screen } from "./types";

const offlineConfig: AppConfig = {
  stt_provider: "browser",
  llm_provider: "rules",
  upi_vpa: "",
  upi_payee: "Bill Bolo",
  language: "en",
  languages: ["en", "hinglish", "hi"],
};

const initialLang = storedLang();
setApiLang(initialLang ?? "");

const MORE: Screen[] = ["customers", "whatsapp", "reports", "layout"];

export function App() {
  const [lang, setLang] = useState<Lang>(initialLang ?? "en");
  const t = STRINGS[lang];
  const langValue = useMemo(() => ({ lang, t }), [lang, t]);
  const [screen, setScreen] = useState<Screen>("billing");
  const [layout, setLayout] = useState(readLayout);
  const [bill, setBill] = useState<Bill | null>(null);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [pending, setPending] = useState<Effect | null>(null);
  const [share, setShare] = useState<Bill | null>(null);
  const [error, setError] = useState("");
  const [listen, setListen] = useState({ active: false, hearing: false });
  const [more, setMore] = useState(false);
  const micRef = useRef<MicControl | null>(null);
  const bindMic = useCallback((control: MicControl) => {
    micRef.current = control;
  }, []);
  const onListen = useCallback((state: { active: boolean; hearing: boolean }) => setListen(state), []);

  useEffect(() => {
    void Promise.all([api.bill(), api.config()])
      .then(([nextBill, nextConfig]) => {
        try {
          sessionStorage.removeItem(BOOT_OFFLINE_KEY);
        } catch {
          /* private mode */
        }
        setConfig(nextConfig);
        if (!initialLang && isLang(nextConfig.language) && nextConfig.language !== "en") {
          setApiLang(nextConfig.language);
          setLang(nextConfig.language);
          void api.bill().then(setBill);
        } else {
          setBill(nextBill);
        }
      })
      .catch((err: unknown) => {
        const saved = readDraft();
        if (saved) {
          try {
            sessionStorage.setItem(BOOT_OFFLINE_KEY, "1");
          } catch {
            /* private mode */
          }
          setBill(saved);
          setConfig(offlineConfig);
          return;
        }
        setError(err instanceof Error ? err.message : STRINGS[lang].appFailed);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function changeLang(next: Lang) {
    if (next === lang) return;
    setLang(next);
    setApiLang(next);
    storeLang(next);
    setError("");
    void api
      .bill()
      .then(setBill)
      .catch(() => undefined);
  }

  useEffect(() => {
    document.documentElement.lang = lang === "en" ? "en-IN" : lang === "hi" ? "hi" : "hi-Latn";
  }, [lang]);

  useEffect(() => {
    let hasLocal = false;
    try {
      hasLocal = localStorage.getItem(LAYOUT_KEY) !== null;
    } catch {
      hasLocal = false;
    }
    if (hasLocal) return;
    void api
      .layout()
      .then((remote) => {
        const next = layoutFrom(remote);
        setLayout(next);
        writeLayout(next);
      })
      .catch(() => undefined);
  }, []);

  const onError = useCallback((message: string) => setError(message), []);

  async function newBill() {
    try {
      setBill(await api.newBill());
      setPending(null);
      setScreen("billing");
    } catch (err) {
      setError(err instanceof Error ? err.message : t.newBillFailed);
    }
  }

  function openShare(target: Bill) {
    if (!target.ready) {
      setError(t.blockedReason(target.missing_names.join(", ")));
      return;
    }
    setShare(target);
  }

  async function useCustomer(row: CustomerRecord) {
    try {
      setBill(await api.setCustomer({ name: row.name, phone: row.phone, gstin: row.gstin, state: row.state }));
      setPending(null);
      setScreen("billing");
      setMore(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.saveFailed);
    }
  }

  function signOut() {
    void api.logout().finally(() => {
      window.location.href = "/app";
    });
  }

  function onMic() {
    const control = micRef.current;
    if (!control) return;
    if (control.active()) {
      control.stop();
      return;
    }
    setMore(false);
    if (screen !== "billing") setScreen("billing");
    control.start();
  }

  const ready = Boolean(bill && config);

  return (
    <LangContext.Provider value={langValue}>
      <div className="min-h-dvh text-ink">
        <div className="no-print relative z-10 mx-auto flex h-dvh w-full min-w-0 max-w-[440px] flex-col md:max-w-none">
          <header className="flex items-center gap-3 px-4 pb-2 pt-[max(12px,env(safe-area-inset-top))] md:mx-auto md:w-full md:max-w-[1180px] md:px-6 md:py-4 lg:px-8">
            <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-marigold text-white shadow-mic">
              <MicIcon className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h1 className="text-[18px] font-semibold leading-none tracking-tight md:text-[20px]">
                <a href="/">Bill Bolo</a>
              </h1>
              <p className="mt-1 hidden text-[12px] text-ink-soft md:block">{t.tagline}</p>
            </div>
            <div className="ml-auto flex items-center gap-1">
              <button type="button" onClick={signOut} className="hidden h-10 rounded-full px-3 text-[14px] font-medium text-ink-soft md:inline">
                {t.signOut}
              </button>
              <LanguageMenu value={lang} onChange={changeLang} label={t.language} />
            </div>
          </header>

          {error ? (
            <div className="md:mx-auto md:w-full md:max-w-[1180px] md:px-6 lg:px-8">
              <button
                type="button"
                onClick={() => setError("")}
                className="mx-4 mb-2 rounded-2xl bg-[#F8E6E3] px-3 py-2 text-left text-[14px] text-[#8C2F28] md:mx-0 md:w-full"
                data-testid="error"
              >
                {error}
              </button>
            </div>
          ) : null}

          <main className="flex min-h-0 w-full min-w-0 flex-1 flex-col md:mx-auto md:max-w-[1180px]">
            {!ready || !bill || !config ? (
              <div className="grid flex-1 place-items-center text-ink-soft">{t.loading}</div>
            ) : (
              <>
                <div className={screen === "billing" ? "flex min-h-0 flex-1 flex-col" : "hidden"}>
                  <Billing
                    bill={bill}
                    config={config}
                    pending={pending}
                    onBill={setBill}
                    onPending={setPending}
                    onShare={openShare}
                    onError={onError}
                    onNewBill={() => void newBill()}
                    onListen={onListen}
                    bindMic={bindMic}
                  />
                </div>
                {screen === "catalogue" ? <Catalogue onError={onError} /> : null}
                {screen === "customers" ? <CustomersPage onError={onError} onUse={(row) => void useCustomer(row)} /> : null}
                {screen === "history" ? (
                  <History
                    onOpen={(next) => {
                      setBill(next);
                      setPending(null);
                      setScreen("billing");
                    }}
                    onShare={openShare}
                    onError={onError}
                  />
                ) : null}
                {screen === "whatsapp" ? <WhatsAppOrders /> : null}
                {screen === "reports" ? <Reports /> : null}
                {screen === "layout" ? <LayoutEditor layout={layout} bill={bill} onChange={setLayout} /> : null}
              </>
            )}
          </main>
        </div>

        {listen.active ? <div className="bb-listen-glow" data-testid="listen-glow" /> : null}

        <BottomNav
          screen={screen}
          listening={listen.active}
          more={more}
          onMore={() => setMore((open) => !open)}
          onNavigate={(next) => {
            setScreen(next);
            setMore(false);
          }}
          onMic={onMic}
          onSignOut={signOut}
        />

        {share ? <ShareSheet bill={share} layout={layout} onClose={() => setShare(null)} /> : null}
        {bill && bill.lines.length > 0 ? (
          <div className={`print-sheet ${paperClass(layout.paper)}`}>
            <Receipt bill={bill} layout={layout} />
          </div>
        ) : null}
      </div>
    </LangContext.Provider>
  );
}

function LanguageMenu({ value, onChange, label }: { value: Lang; onChange: (lang: Lang) => void; label: string }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const current = LANGS.find((option) => option.id === value) ?? LANGS[0];
  useEffect(() => {
    if (!open) return;
    function onDoc(event: PointerEvent) {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", onDoc);
    return () => document.removeEventListener("pointerdown", onDoc);
  }, [open]);
  return (
    <div className="relative" data-testid="language-switch" ref={box}>
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((valueOpen) => !valueOpen)}
        className="flex h-10 items-center gap-1 rounded-full px-2 text-[15px] font-medium"
      >
        {current.label}
        <span aria-hidden className="text-[11px] text-ink-soft">
          ▾
        </span>
      </button>
      {open ? (
        <ul role="listbox" className="absolute right-0 z-50 mt-1 w-40 overflow-hidden rounded-2xl bg-white py-1 shadow-paper">
          {LANGS.map((option) => (
            <li key={option.id}>
              <button
                type="button"
                role="option"
                aria-selected={option.id === value}
                data-testid={`lang-${option.id}`}
                onClick={() => {
                  onChange(option.id);
                  setOpen(false);
                }}
                className={`flex h-11 w-full items-center px-4 text-left text-[15px] ${option.id === value ? "font-semibold" : "text-ink-soft"}`}
              >
                {option.label}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function BottomNav({
  screen,
  listening,
  more,
  onMore,
  onNavigate,
  onMic,
  onSignOut,
}: {
  screen: Screen;
  listening: boolean;
  more: boolean;
  onMore: () => void;
  onNavigate: (screen: Screen) => void;
  onMic: () => void;
  onSignOut: () => void;
}) {
  const { t } = useLang();
  const [hover, setHover] = useState(false);
  const [held, setHeld] = useState(false);
  const long = useRef(false);
  const timer = useRef<number | null>(null);
  const hideHeld = useRef<number | null>(null);
  const suppress = useRef(false);
  const micBtn = useRef<HTMLButtonElement>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const [tipBox, setTipBox] = useState<{ left: number; top: number; arrow: number; width: number } | null>(null);

  const hint = hover || held;

  useEffect(() => {
    if (!hint) {
      setTipBox(null);
      return;
    }
    function place() {
      const button = micBtn.current;
      if (!button) return;
      const rect = button.getBoundingClientRect();
      const width = Math.min(220, window.innerWidth - 16);
      const left = Math.max(8, Math.min(rect.left + rect.width / 2 - width / 2, window.innerWidth - width - 8));
      const top = Math.max(8, rect.top - 72);
      setTipBox({ left, top, arrow: rect.left + rect.width / 2 - left, width });
    }
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [hint]);

  useEffect(() => {
    if (!hint || !tipBox) return;
    const tip = tipRef.current;
    const button = micBtn.current;
    if (!tip || !button) return;
    const top = Math.max(8, button.getBoundingClientRect().top - tip.offsetHeight - 12);
    if (Math.abs(top - tipBox.top) > 1) setTipBox({ ...tipBox, top });
  }, [hint, tipBox]);
  const moreActive = MORE.includes(screen);

  return (
    <>
      {more ? (
        <div className="fixed inset-0 z-40 md:hidden" data-testid="more-menu">
          <button type="button" className="absolute inset-0 bg-ink/25" aria-label={t.close} onClick={onMore} />
          <div className="absolute inset-x-3 bottom-[calc(84px+env(safe-area-inset-bottom))] rounded-[24px] bg-white p-2 shadow-paper">
            <MoreRow icon={<PersonIcon />} label={t.tabCustomers} active={screen === "customers"} onClick={() => onNavigate("customers")} testId="more-customers" />
            <MoreRow icon={<ChatIcon />} label={t.tabWhatsApp} active={screen === "whatsapp"} onClick={() => onNavigate("whatsapp")} testId="more-whatsapp" />
            <MoreRow icon={<ChartIcon />} label={t.tabReports} active={screen === "reports"} onClick={() => onNavigate("reports")} testId="more-reports" />
            <MoreRow icon={<LayoutIcon />} label={t.tabLayout} active={screen === "layout"} onClick={() => onNavigate("layout")} testId="more-layout" />
            <MoreRow icon={<span className="text-[16px]">↪</span>} label={t.signOut} active={false} onClick={onSignOut} testId="sign-out" />
          </div>
        </div>
      ) : null}
      <nav
        className="fixed inset-x-0 bottom-0 z-50 border-t border-ink/10 bg-white/95 px-1 pb-[max(6px,env(safe-area-inset-bottom))] pt-1 backdrop-blur md:inset-x-auto md:bottom-4 md:left-1/2 md:w-max md:-translate-x-1/2 md:rounded-full md:border-0 md:px-2 md:py-2 md:shadow-paper"
        aria-label="Sections"
      >
        <div className="grid grid-cols-5 items-end md:flex md:items-end md:gap-0.5">
          <NavButton id="billing" label={t.tabBilling} icon={<BillIcon />} active={screen === "billing"} onClick={() => onNavigate("billing")} />
          <NavButton id="catalogue" label={t.tabCatalogue} icon={<ShelfIcon />} active={screen === "catalogue"} onClick={() => onNavigate("catalogue")} />
          <NavButton id="customers" label={t.tabCustomers} icon={<PersonIcon />} active={screen === "customers"} onClick={() => onNavigate("customers")} className="hidden md:flex" />
          <div className="relative flex justify-center">
            <button
              ref={micBtn}
              type="button"
              data-testid="mic"
              aria-pressed={listening}
              aria-label={listening ? t.tapToStop : t.speak}
              onMouseEnter={() => {
                if (window.matchMedia("(hover: hover)").matches) setHover(true);
              }}
              onMouseLeave={() => setHover(false)}
              onPointerDown={() => {
                long.current = false;
                if (timer.current) window.clearTimeout(timer.current);
                timer.current = window.setTimeout(() => {
                  long.current = true;
                  setHeld(true);
                }, 450);
              }}
              onPointerUp={() => {
                if (timer.current) window.clearTimeout(timer.current);
                if (long.current) {
                  suppress.current = true;
                  if (hideHeld.current) window.clearTimeout(hideHeld.current);
                  hideHeld.current = window.setTimeout(() => setHeld(false), 2500);
                }
              }}
              onPointerCancel={() => {
                if (timer.current) window.clearTimeout(timer.current);
                long.current = false;
                setHeld(false);
              }}
              onClick={() => {
                setHeld(false);
                if (suppress.current) {
                  suppress.current = false;
                  return;
                }
                onMic();
              }}
              className="relative -mt-6 grid h-16 w-16 place-items-center rounded-full bg-marigold text-white shadow-mic md:-mt-8 md:h-[68px] md:w-[68px]"
            >
              {listening ? <Waveform /> : <MicIcon className="h-7 w-7" />}
            </button>
          </div>
          <NavButton id="history" label={t.tabHistory} icon={<ClockIcon />} active={screen === "history"} onClick={() => onNavigate("history")} />
          <NavButton id="whatsapp" label={t.tabWhatsApp} icon={<ChatIcon />} active={screen === "whatsapp"} onClick={() => onNavigate("whatsapp")} className="hidden md:flex" />
          <NavButton id="reports" label={t.tabReports} icon={<ChartIcon />} active={screen === "reports"} onClick={() => onNavigate("reports")} className="hidden md:flex" />
          <NavButton id="layout" label={t.tabLayout} icon={<LayoutIcon />} active={screen === "layout"} onClick={() => onNavigate("layout")} className="hidden md:flex" />
          <button
            type="button"
            data-testid="tab-more"
            onClick={onMore}
            aria-expanded={more}
            className={`flex min-h-14 flex-col items-center justify-center gap-0.5 md:hidden ${moreActive || more ? "text-ink" : "text-ink-soft"}`}
          >
            <MoreIcon />
            <span className="text-[11px] font-semibold leading-none">{t.tabMore}</span>
          </button>
        </div>
      </nav>
      {hint && tipBox ? (
        <div
          role="tooltip"
          ref={tipRef}
          data-testid="mic-hint"
          className="pointer-events-none fixed z-[70] rounded-2xl bg-ink px-3 py-2 text-center text-cream shadow-paper"
          style={{ left: tipBox.left, top: tipBox.top, width: tipBox.width }}
        >
          <p className="text-[11px] text-cream/70">{t.trySaying}</p>
          <p className="text-[13px] font-semibold leading-snug">{t.micExample}</p>
          <span
            aria-hidden
            className="absolute top-full h-2.5 w-2.5 -translate-x-1/2 -translate-y-1 rotate-45 bg-ink"
            style={{ left: tipBox.arrow }}
          />
        </div>
      ) : null}
    </>
  );
}

function NavButton({
  id,
  label,
  icon,
  active,
  onClick,
  className = "",
}: {
  id: string;
  label: string;
  icon: ReactNode;
  active: boolean;
  onClick: () => void;
  className?: string;
}) {
  return (
    <button
      type="button"
      data-testid={`tab-${id}`}
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      className={`min-h-14 flex-col items-center justify-center gap-0.5 rounded-2xl px-1 md:min-h-11 md:flex-row md:gap-2 md:px-3 ${className || "flex"} ${
        active ? "text-ink md:bg-ink md:text-white" : "text-ink-soft"
      }`}
    >
      {icon}
      <span className="text-[11px] font-semibold leading-none md:text-[13px]">{label}</span>
    </button>
  );
}

function MoreRow({
  icon,
  label,
  active,
  onClick,
  testId,
}: {
  icon: ReactNode;
  label: string;
  active: boolean;
  onClick: () => void;
  testId: string;
}) {
  return (
    <button
      type="button"
      data-testid={testId}
      onClick={onClick}
      className={`flex h-12 w-full items-center gap-3 rounded-2xl px-3 text-left text-[15px] font-semibold ${active ? "bg-[#F6F1E8] text-ink" : "text-ink-soft"}`}
    >
      {icon}
      {label}
    </button>
  );
}

function vpaFrom(uri: string | null): string {
  if (!uri) return "";
  return new URLSearchParams(uri.split("?")[1] || "").get("pa") || "";
}

function ShareSheet({ bill, layout, onClose }: { bill: Bill; layout: LayoutSettings; onClose: () => void }) {
  const { t } = useLang();
  return (
    <div className="no-print fixed inset-0 z-[60] flex items-end justify-center bg-ink/40 md:items-center md:p-6" data-testid="share-sheet">
      <div className="max-h-[92dvh] w-full max-w-[440px] overflow-y-auto rounded-t-[28px] bg-cream p-4 pb-[max(16px,env(safe-area-inset-bottom))] md:max-w-[760px] md:rounded-[28px] md:p-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-[20px] font-semibold">{t.sendBill}</h2>
          <button type="button" onClick={onClose} className="h-11 rounded-full px-3 text-ink-soft">
            {t.close}
          </button>
        </div>
        <div className="md:grid md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] md:gap-4">
          <div className="rounded-[24px] bg-white p-4 shadow-paper">
            <Receipt bill={bill} layout={layout} />
          </div>
          <div>
            <div className="mt-3 grid grid-cols-2 gap-2 md:mt-0">
              <a
                href={bill.whatsapp_url ?? undefined}
                target="_blank"
                rel="noopener noreferrer"
                className="grid h-12 place-items-center rounded-full bg-[#0E6B4E] text-[15px] font-semibold text-white"
              >
                WhatsApp
              </a>
              <button type="button" onClick={() => window.print()} className="h-12 rounded-full bg-ink text-[15px] font-semibold text-white">
                {t.print}
              </button>
            </div>
            <div className="mt-3 rounded-[24px] bg-white p-4 text-center shadow-paper">
              <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">UPI</p>
              {bill.qr_svg && bill.qr_svg.includes("<svg") ? (
                <div className="mx-auto mt-2 w-[180px] [&_svg]:h-auto [&_svg]:w-full" dangerouslySetInnerHTML={{ __html: bill.qr_svg }} />
              ) : (
                <p className="mt-2 text-[14px] text-ink-soft">{t.noVpa}</p>
              )}
              <p className="mt-2 text-[14px] font-medium">{vpaFrom(bill.upi_uri)}</p>
              <p className="tabular text-[18px] font-semibold">{rupee(bill.payable_rupees)}</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
