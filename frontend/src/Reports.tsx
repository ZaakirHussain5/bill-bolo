import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useLang, type Lang } from "./i18n";
import { MicIcon, Waveform } from "./icons";
import { speak } from "./speech";
import type { AppConfig, AskAnswer, ReportPayload, ReportPreset } from "./types";
import { useVoice } from "./voice";

type Tab = "sales" | "customers" | "items" | "gst" | "stock";

const TABS: Tab[] = ["sales", "customers", "items", "gst", "stock"];

const COPY: Record<
  Lang,
  {
    sample: string;
    shop: string;
    today: string;
    week: string;
    month: string;
    ask: string;
    close: string;
    collapse: string;
    expandAsk: string;
    sales: string;
    customers: string;
    items: string;
    gst: string;
    stock: string;
    paid: string;
    bills: string;
    average: string;
    inside: string;
    byWeek: string;
    byDay: string;
    best: string;
    repeats: string;
    once: string;
    walk: string;
    cameBack: string;
    single: string;
    noName: string;
    most: string;
    least: string;
    sold: string;
    never: string;
    none: string;
    taxable: string;
    local: string;
    noIgst: string;
    stockTitle: string;
    stockBody: string;
    askTitle: string;
    askBody: string;
    you: string;
    spoken: string;
    how: string;
    placeholder: string;
    hearing: string;
    missed: string;
    working: string;
    empty: string;
    repeat: string;
    oneOff: string;
    walkKind: string;
  }
> = {
  en: {
    sample: "Sample data",
    shop: "Shared demo shop",
    today: "Today",
    week: "This week",
    month: "Last month",
    ask: "Ask",
    close: "Close",
    collapse: "Collapse",
    expandAsk: "Open Ask",
    sales: "Sales",
    customers: "Customers",
    items: "Items",
    gst: "GST",
    stock: "Stock",
    paid: "What customers paid",
    bills: "Closed bills in this range",
    average: "Per bill",
    inside: "Inside the prices",
    byWeek: "By week",
    byDay: "By day",
    best: "Best repeat",
    repeats: "Repeat names",
    once: "One-off",
    walk: "Walk-in",
    cameBack: "Came back at least twice",
    single: "A single bill each",
    noName: "Bills with no name",
    most: "Sold most",
    least: "Sold least",
    sold: "Items sold",
    never: "Never sold",
    none: "On the list, no sale in this range",
    taxable: "After discount, before tax",
    local: "Local bills",
    noIgst: "Other-state bills",
    stockTitle: "Coming soon",
    stockBody:
      "The catalogue stores a price and a GST rate, not how many are on the shelf. Asking what is running low gets a straight no, not a guessed number.",
    askTitle: "Ask your bills",
    askBody: "Speak or type. The answer is spoken back. Figures come from this shop's bills.",
    you: "You asked",
    spoken: "Spoken reply",
    how: "How I got this",
    placeholder: "Ask in Hindi, English or Hinglish",
    hearing: "Hearing you…",
    missed: "Didn't catch that. Type it instead.",
    working: "Looking at the bills…",
    empty: "No bills in this range.",
    repeat: "Repeat",
    oneOff: "One-off",
    walkKind: "No name",
  },
  hinglish: {
    sample: "Sample data",
    shop: "Demo dukaan",
    today: "Aaj",
    week: "Is hafte",
    month: "Pichla mahina",
    ask: "Poocho",
    close: "Band",
    collapse: "Band karo",
    expandAsk: "Poocho kholo",
    sales: "Sales",
    customers: "Grahak",
    items: "Items",
    gst: "GST",
    stock: "Stock",
    paid: "Jo customer ne diya",
    bills: "Is range ke bills",
    average: "Har bill",
    inside: "Price ke andar",
    byWeek: "Hafte ke hisaab se",
    byDay: "Din ke hisaab se",
    best: "Sabse bada repeat",
    repeats: "Repeat naam",
    once: "Ek baar",
    walk: "Walk-in",
    cameBack: "Kam se kam do baar aaye",
    single: "Sirf ek bill",
    noName: "Bina naam ke bills",
    most: "Sabse zyada",
    least: "Sabse kam",
    sold: "Items biki",
    never: "Ek bhi nahi bika",
    none: "List mein hai, is range mein sale nahi",
    taxable: "Discount ke baad, tax se pehle",
    local: "Local bills",
    noIgst: "Doosre state ke bills",
    stockTitle: "Jald aa raha hai",
    stockBody:
      "Catalogue mein price aur GST rate hai, shelf par kitna hai yeh nahi. Kam stock poochoge to seedha jawab: pata nahi. Andaza nahi.",
    askTitle: "Bills se poocho",
    askBody: "Bolo ya likho. Jawaab bol kar bhi aayega. Figures isi dukaan ke bills se hain.",
    you: "Aapne poocha",
    spoken: "Bola hua jawaab",
    how: "Yeh kaise nikla",
    placeholder: "Hindi, English ya Hinglish mein poocho",
    hearing: "Sun rahe hain…",
    missed: "Samajh nahi aaya. Likh dijiye.",
    working: "Bills dekh rahe hain…",
    empty: "Is range mein koi bill nahi.",
    repeat: "Repeat",
    oneOff: "Ek baar",
    walkKind: "Naam nahi",
  },
  hi: {
    sample: "नमूना आँकड़े",
    shop: "डेमो दुकान",
    today: "आज",
    week: "इस हफ्ते",
    month: "पिछला महीना",
    ask: "पूछें",
    close: "बंद",
    collapse: "समेटें",
    expandAsk: "पूछें खोलें",
    sales: "बिक्री",
    customers: "ग्राहक",
    items: "सामान",
    gst: "जीएसटी",
    stock: "स्टॉक",
    paid: "ग्राहकों ने जो दिया",
    bills: "इस अवधि के बिल",
    average: "हर बिल",
    inside: "कीमत के अंदर",
    byWeek: "हफ्ते के हिसाब से",
    byDay: "दिन के हिसाब से",
    best: "सबसे बड़े दोहराव",
    repeats: "दोहराव वाले नाम",
    once: "एक बार",
    walk: "बिना नाम",
    cameBack: "कम से कम दो बार आए",
    single: "सिर्फ एक बिल",
    noName: "बिना नाम के बिल",
    most: "सबसे ज्यादा",
    least: "सबसे कम",
    sold: "बिके हुए सामान",
    never: "एक भी नहीं बिका",
    none: "सूची में है, इस अवधि में बिक्री नहीं",
    taxable: "छूट के बाद, कर से पहले",
    local: "स्थानीय बिल",
    noIgst: "दूसरे राज्य के बिल",
    stockTitle: "जल्द आ रहा है",
    stockBody:
      "सूची में दाम और जीएसटी दर है, शेल्फ पर कितना है यह नहीं। कम स्टॉक पूछने पर सीधा जवाब मिलेगा, अंदाज़ा नहीं।",
    askTitle: "बिलों से पूछें",
    askBody: "बोलें या लिखें। जवाब सुनाई भी देगा। आँकड़े इसी दुकान के बिलों से हैं।",
    you: "आपने पूछा",
    spoken: "बोला हुआ जवाब",
    how: "यह कैसे निकला",
    placeholder: "हिंदी, अंग्रेज़ी या हिंग्लिश में पूछें",
    hearing: "सुन रहे हैं…",
    missed: "समझ नहीं आया। लिख दीजिए।",
    working: "बिल देख रहे हैं…",
    empty: "इस अवधि में कोई बिल नहीं।",
    repeat: "दोहराव",
    oneOff: "एक बार",
    walkKind: "नाम नहीं",
  },
};

const PROMPTS = [
  "Show sales for last month",
  "Which item sold the most",
  "Which item sold the least",
  "Show me top 3 repeat customers",
  "Aaj kitna bika?",
  "पिछले महीने की बिक्री दिखाओ",
];

type Turn = { id: number; question?: string; answer?: AskAnswer };

const ASK_OPEN_KEY = "billbolo.reports.askOpen";

function readAskOpen(): boolean {
  try {
    return localStorage.getItem(ASK_OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

function storeAskOpen(open: boolean) {
  try {
    localStorage.setItem(ASK_OPEN_KEY, open ? "1" : "0");
  } catch {
    /* private mode */
  }
}

export function Reports() {
  const { lang } = useLang();
  const t = COPY[lang];
  const [preset, setPreset] = useState<ReportPreset>("last_month");
  const [tab, setTab] = useState<Tab>("sales");
  const [report, setReport] = useState<ReportPayload | null>(null);
  const [askOpen, setAskOpen] = useState(readAskOpen);
  const edgeRef = useRef<HTMLButtonElement>(null);
  const fabRef = useRef<HTMLButtonElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const [thread, setThread] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [missed, setMissed] = useState(false);
  const [error, setError] = useState("");
  const [config, setConfig] = useState<AppConfig | null>(null);
  const presetRef = useRef(preset);
  const busyRef = useRef(false);
  const idRef = useRef(1);
  presetRef.current = preset;
  busyRef.current = busy;

  useEffect(() => {
    void api.config().then(setConfig).catch(() => undefined);
  }, []);

  useEffect(() => {
    let live = true;
    setError("");
    void api
      .reports(preset)
      .then((next) => {
        if (live) setReport(next);
      })
      .catch((err: unknown) => {
        if (live) setError(err instanceof Error ? err.message : "Could not load reports");
      });
    return () => {
      live = false;
    };
  }, [preset]);

  function setOpen(next: boolean, focus = true) {
    setAskOpen(next);
    storeAskOpen(next);
    if (!focus) return;
    window.setTimeout(() => {
      if (next) {
        inputRef.current?.focus();
        return;
      }
      const wide = window.matchMedia("(min-width: 768px)").matches;
      (wide ? edgeRef : fabRef).current?.focus();
    }, 280);
  }

  useEffect(() => {
    if (panelRef.current) panelRef.current.inert = !askOpen;
  }, [askOpen]);

  useEffect(() => {
    if (!askOpen) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [askOpen]);

  async function submit(question: string) {
    const trimmed = question.trim();
    if (!trimmed || busyRef.current) return;
    setMissed(false);
    setOpen(true, false);
    setError("");
    const id = idRef.current++;
    setThread((prev) => [...prev, { id, question: trimmed }]);
    setDraft("");
    setBusy(true);
    try {
      const answer = await api.askReport(trimmed, presetRef.current);
      setThread((prev) => prev.map((turn) => (turn.id === id ? { ...turn, answer } : turn)));
      void speak(answer.speech, lang === "en" ? "en-IN" : "hi-IN");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not answer");
    } finally {
      setBusy(false);
    }
  }

  const submitRef = useRef(submit);
  submitRef.current = submit;

  const voice = useVoice({
    mode: config?.stt_provider === "browser" || !config ? "browser" : "server",
    locale: lang === "en" ? "en-IN" : "hi-IN",
    onPartial: (text, meta) => {
      if (meta.final && text.trim()) void submitRef.current(text.trim());
    },
    onAudioChunk: (blob, meta) => {
      if (!meta.final) return;
      void api
        .transcribe(blob)
        .then((result) => {
          if (result.text.trim()) void submitRef.current(result.text.trim());
          else setMissed(true);
        })
        .catch(() => setMissed(true));
    },
    onError: () => setMissed(true),
    onEmpty: () => setMissed(true),
  });

  const labels: Record<Tab, string> = {
    sales: t.sales,
    customers: t.customers,
    items: t.items,
    gst: t.gst,
    stock: t.stock,
  };
  const maxBar = Math.max(1, ...(report?.sales.buckets.map((row) => row.paise) ?? [1]));

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-y-auto px-4 pb-28 md:px-6" data-testid="reports-page">
      <div className="sticky top-0 z-30 -mx-4 flex flex-wrap items-center gap-2 bg-[#f4efe6]/95 px-4 pb-2 pt-1 backdrop-blur md:static md:mx-0 md:bg-transparent md:px-0 md:pb-0 md:backdrop-blur-none">
        {report?.sample ? (
          <span className="inline-flex h-7 items-center rounded-full bg-[#FFF4E2] px-2.5 text-[11px] font-bold uppercase tracking-wide text-[#8A5A12]" data-testid="sample-badge">
            {t.sample}
          </span>
        ) : null}
        <span className="text-[13px] text-ink-soft">{t.shop}</span>
        <div className="ml-auto flex flex-wrap gap-1.5">
          {(
            [
              ["today", t.today],
              ["week", t.week],
              ["last_month", t.month],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              data-testid={`range-${id}`}
              onClick={() => setPreset(id)}
              className={`h-9 rounded-full px-3 text-[14px] font-semibold ${preset === id ? "bg-ink text-cream" : "bg-white/70 text-ink-soft"}`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {error ? <p className="mt-3 rounded-2xl bg-[#F8E6E3] px-3 py-2 text-[14px] text-[#8C2F28]">{error}</p> : null}

      <div className="mt-3 flex gap-2 overflow-x-auto" role="tablist">
        {TABS.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            data-testid={`report-${id}`}
            onClick={() => setTab(id)}
            className={`h-9 shrink-0 rounded-full px-3 text-[14px] font-semibold ${tab === id ? "bg-white text-ink shadow-paper" : "text-ink-soft"}`}
          >
            {labels[id]}
          </button>
        ))}
      </div>

      <div className="mt-3 flex min-h-0 flex-1 items-start gap-3">
        <div className="min-w-0 flex-1" data-testid={`panel-${tab}`}>
          {!report ? (
            <p className="px-2 py-8 text-ink-soft">{t.working}</p>
          ) : tab === "sales" ? (
            <SalesPanel report={report} maxBar={maxBar} t={t} />
          ) : tab === "customers" ? (
            <CustomersPanel report={report} t={t} />
          ) : tab === "items" ? (
            <ItemsPanel report={report} t={t} />
          ) : tab === "gst" ? (
            <GstPanel report={report} t={t} />
          ) : (
            <article className="mx-auto mt-6 max-w-md rounded-[28px] bg-white px-6 py-10 text-center shadow-paper">
              <p className="text-[12px] font-bold uppercase tracking-[0.14em] text-marigold">{t.stock}</p>
              <h2 className="mt-2 text-[28px] font-semibold tracking-tight">{t.stockTitle}</h2>
              <p className="mt-3 text-[15px] leading-relaxed text-ink-soft">{t.stockBody}</p>
            </article>
          )}
        </div>

        <button
          ref={edgeRef}
          type="button"
          data-testid="ask-expand"
          aria-expanded={false}
          aria-controls="ask-panel"
          onClick={() => setOpen(true)}
          className={askOpen ? "hidden" : "sticky top-3 hidden h-fit shrink-0 flex-col items-center gap-2 rounded-full bg-marigold px-3 py-4 text-[13px] font-bold text-white shadow-mic md:flex"}
        >
          <MicIcon className="h-5 w-5" />
          <span className="[writing-mode:vertical-rl]">{t.ask}</span>
        </button>
        <button
          ref={fabRef}
          type="button"
          data-testid="ask-expand"
          aria-expanded={false}
          aria-controls="ask-panel"
          onClick={() => setOpen(true)}
          className={askOpen ? "hidden" : "fixed bottom-[88px] right-4 z-40 flex h-14 items-center gap-2 rounded-full bg-marigold px-4 text-[15px] font-bold text-white shadow-mic md:hidden"}
        >
          <MicIcon className="h-5 w-5" />
          {t.ask}
        </button>
        <aside
          ref={panelRef}
          id="ask-panel"
          data-testid="ask-panel"
          aria-labelledby="ask-title"
          aria-hidden={!askOpen}
          className={`motion-reduce:transition-none max-md:fixed max-md:inset-x-3 max-md:bottom-[84px] max-md:top-[8.75rem] max-md:z-40 max-md:overflow-y-auto max-md:rounded-[28px] max-md:bg-[#f4efe6] max-md:p-3 max-md:shadow-paper max-md:transition-transform max-md:duration-300 max-md:ease-out md:sticky md:top-3 md:max-h-[calc(100dvh-8.5rem)] md:shrink-0 md:overflow-x-hidden md:overflow-y-auto md:transition-[width] md:duration-300 md:ease-out ${askOpen ? "max-md:translate-y-0 md:w-[400px]" : "pointer-events-none max-md:translate-y-[120%] md:w-0"}`}
        >
          <div className="flex min-w-0 flex-col gap-3 md:w-[400px] md:pr-1">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 id="ask-title" className="text-[22px] font-semibold tracking-tight">{t.askTitle}</h2>
                <p className="mt-1 text-[13px] leading-snug text-ink-soft">{t.askBody}</p>
              </div>
              <button
                type="button"
                data-testid="ask-collapse"
                aria-expanded={askOpen}
                aria-controls="ask-panel"
                onClick={() => setOpen(false)}
                className="h-11 shrink-0 rounded-full px-3 text-[14px] font-semibold text-ink-soft"
              >
                {t.collapse}
              </button>
            </div>
            <div className="flex flex-col gap-3">
              {thread.map((turn) => (
                <div key={turn.id} className="flex flex-col gap-2">
                  {turn.question ? (
                    <div className="max-w-[92%] self-end rounded-[18px] rounded-br-md bg-ink px-3.5 py-2.5 text-[15px] font-medium text-cream" data-testid="ask-bubble">
                      <p className="text-[10px] font-bold uppercase tracking-[0.08em] text-cream/70">{t.you}</p>
                      {turn.question}
                    </div>
                  ) : null}
                  {turn.answer ? <AnswerCard answer={turn.answer} spokenLabel={t.spoken} howLabel={t.how} /> : null}
                </div>
              ))}
              {busy ? <p className="text-[13px] text-ink-soft">{t.working}</p> : null}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="rounded-full bg-white px-2.5 py-1.5 text-left text-[12px] font-semibold shadow-paper"
                  onClick={() => void submit(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
            {voice.active ? (
              <p className="flex items-center gap-2 text-[13px] font-semibold text-ink" data-testid="ask-hearing">
                <Waveform />
                {t.hearing}
              </p>
            ) : null}
            {missed ? <p className="text-[13px] text-[#8C2F28]">{t.missed}</p> : null}
            <form
              className="flex items-center gap-2 rounded-full bg-white p-1.5 pl-3.5 shadow-paper"
              onSubmit={(event) => {
                event.preventDefault();
                void submit(draft);
              }}
            >
              <input
                ref={inputRef}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder={t.placeholder}
                aria-label={t.placeholder}
                className="min-w-0 flex-1 bg-transparent text-[16px] outline-none"
                data-testid="ask-input"
              />
              <button
                type="button"
                data-testid="ask-mic"
                aria-label={t.ask}
                aria-pressed={voice.active}
                onClick={() => (voice.active ? voice.stop() : voice.start())}
                className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-marigold text-white shadow-mic"
              >
                {voice.active ? <Waveform /> : <MicIcon className="h-5 w-5" />}
              </button>
            </form>
          </div>
        </aside>
      </div>
    </div>
  );
}

function SalesPanel({
  report,
  maxBar,
  t,
}: {
  report: ReportPayload;
  maxBar: number;
  t: (typeof COPY)["en"];
}) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.sales} n={report.sales.payable} s={t.paid} />
        <Kpi k={t.bills} n={String(report.sales.bills)} s={report.label} />
        <Kpi k={t.average} n={report.sales.average} s={t.average} />
        <Kpi k={t.gst} n={report.sales.gst} s={t.inside} />
      </div>
      {report.sales.bills === 0 ? <p className="mt-4 text-[15px] text-ink-soft">{t.empty}</p> : null}
      <div className="mt-3 grid gap-3 md:grid-cols-[1.3fr_0.9fr]">
        <article className="rounded-[22px] bg-white p-4 shadow-paper">
          <h2 className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-soft">{report.sales.bucket === "week" ? t.byWeek : t.byDay}</h2>
          <div className="mt-3 flex h-36 items-end gap-2">
            {report.sales.buckets.map((row) => (
              <div key={row.label} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1">
                <span className="text-[10px] font-semibold tabular">{row.payable.replace("₹", "")}</span>
                <span
                  className={`block w-full max-w-10 rounded-t-lg ${row.paise === maxBar ? "bg-marigold" : "bg-[#F6E2C2]"}`}
                  style={{ height: `${Math.max(8, Math.round((row.paise / maxBar) * 100))}%` }}
                />
                <span className="text-center text-[10px] text-ink-soft">{row.label}</span>
              </div>
            ))}
          </div>
        </article>
        <article className="rounded-[22px] bg-white p-4 shadow-paper">
          <h2 className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-soft">{report.sales.bucket === "week" ? t.byWeek : t.byDay}</h2>
          <table className="mt-2 w-full text-[14px]">
            <tbody>
              {report.sales.buckets.map((row) => (
                <tr key={row.label} className="border-t border-ink/10">
                  <td className="py-2">{row.label}</td>
                  <td className="py-2 text-right font-medium tabular">{row.payable}</td>
                </tr>
              ))}
              <tr className="border-t border-ink/10 font-semibold">
                <td className="py-2">{report.label}</td>
                <td className="py-2 text-right tabular">{report.sales.payable}</td>
              </tr>
            </tbody>
          </table>
        </article>
      </div>
    </div>
  );
}

function CustomersPanel({ report, t }: { report: ReportPayload; t: (typeof COPY)["en"] }) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.best} n={report.customers.best?.name ?? "—"} s={report.customers.best ? `${report.customers.best.payable} · ${report.customers.best.bills}` : ""} />
        <Kpi k={t.repeats} n={String(report.customers.repeat_count)} s={t.cameBack} />
        <Kpi k={t.once} n={String(report.customers.one_off_count)} s={t.single} />
        <Kpi k={t.walk} n={report.customers.walk_in_payable} s={`${report.customers.walk_in_bills} · ${t.noName}`} />
      </div>
      <article className="mt-3 rounded-[22px] bg-white p-4 shadow-paper">
        <table className="w-full text-[14px]">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-[0.12em] text-ink-soft">
              <th className="pb-2 font-bold">{t.customers}</th>
              <th className="pb-2 text-right font-bold">{t.bills}</th>
              <th className="pb-2 text-right font-bold">{t.sales}</th>
            </tr>
          </thead>
          <tbody>
            {report.customers.rows.map((row) => (
              <tr key={`${row.kind}-${row.name}`} className="border-t border-ink/10">
                <td className="py-2">
                  {row.name}
                  <span className={`ml-2 inline-flex h-5 items-center rounded-full px-2 text-[11px] font-bold ${row.kind === "repeat" ? "bg-[#E3F5EA] text-[#17663A]" : row.kind === "walk" ? "bg-[#FFF4E2] text-[#8A5A12]" : "bg-[#F6F1E8] text-ink-soft"}`}>
                    {row.kind === "repeat" ? t.repeat : row.kind === "walk" ? t.walkKind : t.oneOff}
                  </span>
                </td>
                <td className="py-2 text-right tabular">{row.bills}</td>
                <td className="py-2 text-right tabular">{row.payable}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </div>
  );
}

function ItemsPanel({ report, t }: { report: ReportPayload; t: (typeof COPY)["en"] }) {
  const max = Math.max(1, ...report.items.rows.map((row) => row.paise));
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.most} n={report.items.top?.name ?? "—"} s={report.items.top ? `${report.items.top.amount} · ${report.items.top.qty}` : ""} />
        <Kpi k={t.least} n={report.items.bottom?.name ?? "—"} s={report.items.bottom ? `${report.items.bottom.amount} · ${report.items.bottom.qty}` : ""} />
        <Kpi k={t.sold} n={String(report.items.sold_count)} s={report.label} />
        <Kpi k={t.never} n={report.items.never_sold || "—"} s={t.none} />
      </div>
      <article className="mt-3 rounded-[22px] bg-white p-4 shadow-paper">
        <table className="w-full text-[14px]">
          <tbody>
            {report.items.rows.map((row) => (
              <tr key={row.name} className="border-t border-ink/10">
                <td className="py-2">
                  {row.name}
                  <span className="mt-1 block h-2 rounded-full bg-[#F6E2C2]">
                    <span className="block h-full rounded-full bg-marigold" style={{ width: `${Math.max(6, Math.round((row.paise / max) * 100))}%` }} />
                  </span>
                </td>
                <td className="py-2 text-right tabular whitespace-nowrap">{row.qty}</td>
                <td className="py-2 text-right tabular whitespace-nowrap">{row.amount}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </div>
  );
}

function GstPanel({ report, t }: { report: ReportPayload; t: (typeof COPY)["en"] }) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.taxable} n={report.gst.taxable} s={t.taxable} />
        <Kpi k="CGST" n={report.gst.cgst} s={t.local} />
        <Kpi k="SGST" n={report.gst.sgst} s={t.local} />
        <Kpi k="IGST" n={report.gst.igst} s={t.noIgst} />
      </div>
      <div className="mt-3 hidden overflow-x-auto rounded-[22px] bg-white p-4 shadow-paper md:block">
        <table className="w-full text-[14px]">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-[0.12em] text-ink-soft">
              <th className="pb-2">Rate</th>
              <th className="pb-2 text-right">Taxable</th>
              <th className="pb-2 text-right">CGST</th>
              <th className="pb-2 text-right">SGST</th>
              <th className="pb-2 text-right">IGST</th>
              <th className="pb-2 text-right">Gross</th>
            </tr>
          </thead>
          <tbody>
            {report.gst.rows.map((row) => (
              <tr key={row.rate} className="border-t border-ink/10">
                <td className="py-2">{row.rate}%</td>
                <td className="py-2 text-right tabular">{row.taxable}</td>
                <td className="py-2 text-right tabular">{row.cgst}</td>
                <td className="py-2 text-right tabular">{row.sgst}</td>
                <td className="py-2 text-right tabular">{row.igst}</td>
                <td className="py-2 text-right tabular">{row.gross}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 grid gap-2 md:hidden">
        {report.gst.rows.map((row) => (
          <article key={row.rate} className="rounded-[22px] bg-white p-4 shadow-paper">
            <h3 className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-soft">{row.rate}%</h3>
            <p className="mt-1 text-[14px] text-ink-soft">
              {row.taxable} · CGST {row.cgst} · SGST {row.sgst} · IGST {row.igst}
            </p>
          </article>
        ))}
      </div>
    </div>
  );
}

function Kpi({ k, n, s }: { k: string; n: string; s: string }) {
  return (
    <article className="rounded-[22px] bg-white p-3.5 shadow-paper">
      <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-ink-soft">{k}</p>
      <p className="mt-1 truncate text-[22px] font-semibold tracking-tight tabular md:text-[26px]">{n}</p>
      {s ? <p className="mt-1 truncate text-[12px] text-ink-soft">{s}</p> : null}
    </article>
  );
}

function AnswerCard({ answer, spokenLabel, howLabel }: { answer: AskAnswer; spokenLabel: string; howLabel: string }) {
  const max = Math.max(1, ...(answer.chart?.points.map((point) => point.value) ?? [1]));
  return (
    <article className="rounded-[22px] bg-white p-4 shadow-paper" data-testid="ask-answer">
      <h3 className="text-[16px] font-semibold leading-snug">{answer.headline}</h3>
      <div className="mt-2 flex items-start gap-2 rounded-2xl bg-[#FFF7EA] px-2.5 py-2 text-[13px] leading-snug">
        <Waveform />
        <span>
          <b className="block text-[10px] font-bold uppercase tracking-[0.12em] text-[#8A5A12]">{spokenLabel}</b>
          {answer.speech}
        </span>
      </div>
      {answer.chart ? (
        <div className="mt-3 grid gap-1.5">
          {answer.chart.points.slice(0, 8).map((point) => (
            <div key={point.label} className="grid grid-cols-[92px_1fr_auto] items-center gap-2 text-[12px]">
              <span className="truncate">{point.label}</span>
              <span className="h-2 rounded-full bg-[#F6F1E8]">
                <span className="block h-full rounded-full bg-ink" style={{ width: `${Math.max(6, Math.round((point.value / max) * 100))}%` }} />
              </span>
              <span className="tabular">{point.display}</span>
            </div>
          ))}
        </div>
      ) : null}
      {answer.table.rows.length > 0 ? (
        <table className="mt-3 w-full text-[13px]">
          <thead>
            <tr className="text-left text-[10px] uppercase tracking-[0.12em] text-ink-soft">
              {answer.table.columns.map((column) => (
                <th key={column} className="pb-1 font-bold">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {answer.table.rows.map((row, index) => (
              <tr key={index} className="border-t border-ink/10">
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex} className="py-1.5 tabular">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {answer.sql ? (
        <details className="mt-3" data-testid="how-i-got-this">
          <summary className="cursor-pointer text-[13px] font-bold">{howLabel}</summary>
          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded-xl bg-[#F6F1E8] p-2.5 font-mono text-[11px] leading-relaxed">{answer.sql}</pre>
          <p className="mt-2 text-[12px] leading-snug text-ink-soft">
            {answer.path === "fast" ? "Fast path" : "Checked SELECT"} · {answer.range.label} · {answer.row_count} rows
            {answer.sample ? " · sample bills included" : ""}. Money in the query is paisa (100 = ₹1).
          </p>
        </details>
      ) : null}
    </article>
  );
}
