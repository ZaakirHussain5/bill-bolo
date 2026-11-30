import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setApiLang } from "./api";
import { Billing } from "./Billing";
import { Catalogue } from "./Catalogue";
import { History } from "./History";
import { Receipt } from "./Receipt";
import { BillIcon, ClockIcon, MicIcon, ShelfIcon } from "./icons";
import { LANGS, LangContext, STRINGS, isLang, storeLang, storedLang, useLang, type Lang } from "./i18n";
import { rupee } from "./speech";
import type { AppConfig, Bill, Effect, Screen } from "./types";

const initialLang = storedLang();
setApiLang(initialLang ?? "");

export function App() {
  const [lang, setLang] = useState<Lang>(initialLang ?? "en");
  const t = STRINGS[lang];
  const langValue = useMemo(() => ({ lang, t }), [lang, t]);
  const [screen, setScreen] = useState<Screen>("billing");
  const [bill, setBill] = useState<Bill | null>(null);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [pending, setPending] = useState<Effect | null>(null);
  const [share, setShare] = useState<Bill | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    void Promise.all([api.bill(), api.config()])
      .then(([nextBill, nextConfig]) => {
        setConfig(nextConfig);
        if (!initialLang && isLang(nextConfig.language) && nextConfig.language !== "en") {
          setApiLang(nextConfig.language);
          setLang(nextConfig.language);
          void api.bill().then(setBill);
        } else {
          setBill(nextBill);
        }
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : STRINGS[lang].appFailed));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function changeLang(next: Lang) {
    if (next === lang) return;
    setLang(next);
    setApiLang(next);
    storeLang(next);
    setError("");
    // Refetch so the WhatsApp text and spoken total follow the new language.
    void api
      .bill()
      .then(setBill)
      .catch(() => undefined);
  }

  useEffect(() => {
    document.documentElement.lang = lang === "en" ? "en-IN" : lang === "hi" ? "hi" : "hi-Latn";
  }, [lang]);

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

  return (
    <LangContext.Provider value={langValue}>
    <div className="min-h-dvh text-ink">
      <div className="no-print mx-auto flex h-dvh w-full max-w-[440px] flex-col bg-cream">
        <header className="flex items-center gap-3 px-4 pb-2 pt-[max(12px,env(safe-area-inset-top))]">
          <div className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-[17px] font-semibold leading-none tracking-tight">Bill Bolo</h1>
            <p className="mt-1 truncate text-[12px] text-ink-soft">{t.tagline}</p>
          </div>
          {screen === "billing" && bill ? (
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => setShare(bill)} className="h-11 rounded-full px-3 text-[14px] font-semibold">
                {t.share}
              </button>
              <button type="button" onClick={() => void newBill()} className="h-11 rounded-full bg-white px-3 text-[14px] font-semibold shadow-paper">
                {t.newBill}
              </button>
            </div>
          ) : null}
        </header>
        <div className="px-4 pb-2">
          <LanguageSwitch value={lang} onChange={changeLang} label={t.language} />
        </div>

        {error ? (
          <button
            type="button"
            onClick={() => setError("")}
            className="mx-4 mb-2 rounded-2xl bg-[#F8E6E3] px-3 py-2 text-left text-[14px] text-[#8C2F28]"
          >
            {error}
          </button>
        ) : null}

        {!bill || !config ? (
          <div className="grid flex-1 place-items-center text-ink-soft">{t.loading}</div>
        ) : screen === "billing" ? (
          <Billing
            bill={bill}
            config={config}
            pending={pending}
            onBill={setBill}
            onPending={setPending}
            onShare={setShare}
            onError={onError}
          />
        ) : screen === "catalogue" ? (
          <Catalogue onError={onError} />
        ) : (
          <History
            onOpen={(next) => {
              setBill(next);
              setPending(null);
              setScreen("billing");
            }}
            onShare={setShare}
            onError={onError}
          />
        )}

        <nav className="grid grid-cols-3 border-t border-ink/10 bg-cream pb-[max(8px,env(safe-area-inset-bottom))] pt-1">
          <Tab id="billing" label={t.tabBilling} hi={t.tabBillingSub} active={screen === "billing"} onClick={() => setScreen("billing")} icon={<BillIcon />} />
          <Tab
            id="catalogue"
            label={t.tabCatalogue}
            hi={t.tabCatalogueSub}
            active={screen === "catalogue"}
            onClick={() => setScreen("catalogue")}
            icon={<ShelfIcon />}
          />
          <Tab id="history" label={t.tabHistory} hi={t.tabHistorySub} active={screen === "history"} onClick={() => setScreen("history")} icon={<ClockIcon />} />
        </nav>
      </div>

      {share ? <ShareSheet bill={share} onClose={() => setShare(null)} /> : null}
      {bill && bill.lines.length > 0 ? (
        <div className="print-sheet">
          <Receipt bill={bill} />
        </div>
      ) : null}
    </div>
    </LangContext.Provider>
  );
}

function LanguageSwitch({ value, onChange, label }: { value: Lang; onChange: (lang: Lang) => void; label: string }) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      data-testid="language-switch"
      className="grid grid-cols-3 gap-1 rounded-full bg-white p-1 shadow-paper"
    >
      {LANGS.map((option) => {
        const active = option.id === value;
        return (
          <button
            key={option.id}
            type="button"
            role="radio"
            aria-checked={active}
            data-testid={`lang-${option.id}`}
            onClick={() => onChange(option.id)}
            className={`h-9 rounded-full text-[13px] font-semibold transition-colors ${
              active ? "bg-ink text-cream shadow-sm" : "text-ink-soft hover:text-ink"
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

function vpaFrom(uri: string | null): string {
  if (!uri) return "";
  return new URLSearchParams(uri.split("?")[1] || "").get("pa") || "";
}

function Tab({
  id,
  label,
  hi,
  active,
  onClick,
  icon,
}: {
  id: string;
  label: string;
  hi: string;
  active: boolean;
  onClick: () => void;
  icon: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={`tab-${id}`}
      className={`flex min-h-14 flex-col items-center justify-center ${active ? "text-ink" : "text-ink-soft"}`}
    >
      <span className={active ? "text-marigold" : ""}>{icon}</span>
      <span className="text-[13px] font-semibold leading-none">{label}</span>
      <span className="text-[11px] leading-tight">{hi}</span>
    </button>
  );
}

function ShareSheet({ bill, onClose }: { bill: Bill; onClose: () => void }) {
  const { t } = useLang();
  return (
    <div className="no-print fixed inset-0 z-40 flex items-end justify-center bg-ink/40" data-testid="share-sheet">
      <div className="max-h-[92dvh] w-full max-w-[440px] overflow-y-auto rounded-t-[28px] bg-cream p-4 pb-[max(16px,env(safe-area-inset-bottom))]">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-[20px] font-semibold">{t.sendBill}</h2>
          <button type="button" onClick={onClose} className="h-11 rounded-full px-3 text-ink-soft">
            {t.close}
          </button>
        </div>
        <div className="rounded-[24px] bg-white p-4 shadow-paper">
          <Receipt bill={bill} />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <a
            href={bill.whatsapp_url}
            target="_blank"
            rel="noopener noreferrer"
            className="grid h-12 place-items-center rounded-full bg-[#0E6B4E] text-[15px] font-semibold text-white"
          >
            WhatsApp
          </a>
          <button
            type="button"
            onClick={() => window.print()}
            className="h-12 rounded-full bg-ink text-[15px] font-semibold text-cream"
          >
            {t.print}
          </button>
        </div>
        <div className="mt-3 rounded-[24px] bg-white p-4 text-center shadow-paper">
          <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">UPI</p>
          {bill.qr_svg && bill.qr_svg.includes("<svg") ? (
            <div
              className="mx-auto mt-2 w-[180px] [&_svg]:h-auto [&_svg]:w-full"
              dangerouslySetInnerHTML={{ __html: bill.qr_svg }}
            />
          ) : (
            <p className="mt-2 text-[14px] text-ink-soft">{t.noVpa}</p>
          )}
          <p className="mt-2 text-[14px] font-medium">{vpaFrom(bill.upi_uri)}</p>
          <p className="tabular text-[18px] font-semibold">{rupee(bill.payable_rupees)}</p>
        </div>
      </div>
    </div>
  );
}
