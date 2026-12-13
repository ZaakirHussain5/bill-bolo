import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { speechLocale, useLang, type Lang } from "./i18n";
import { MicIcon, Waveform } from "./icons";
import { speak } from "./speech";
import type { AppConfig, AskAnswer, AskStep, ReportPayload, ReportPreset } from "./types";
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
    dismiss: string;
    stepUnderstand: string;
    stepFast: string;
    stepModel: string;
    stepCheck: string;
    stepRetry: string;
    stepPull: string;
    stepHighlights: string;
    stepShow: string;
    stepShowCard: string;
    stepFailed: string;
    pathFast: string;
    pathChecked: string;
    rowsWord: string;
    sampleNote: string;
    paisaNote: string;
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
    dismiss: "Dismiss",
    stepUnderstand: "Understanding the question",
    stepFast: "Using the fast path",
    stepModel: "Writing SQL with the small model",
    stepCheck: "Checking the query is read-only",
    stepRetry: "Checking again after a rejected query",
    stepPull: "Pulling {rows} rows from {views}",
    stepHighlights: "Finding highlights",
    stepShow: "Showing on the {tab} tab",
    stepShowCard: "Showing the answer on the report",
    stepFailed: "Could not finish",
    pathFast: "Fast path",
    pathChecked: "Checked SELECT",
    rowsWord: "rows",
    sampleNote: "sample bills included",
    paisaNote: "Money in the query is paisa (100 = ₹1).",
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
    dismiss: "Hatao",
    stepUnderstand: "Sawaal samajh rahe hain",
    stepFast: "Fast path use ho raha hai",
    stepModel: "Chhota model SQL likh raha hai",
    stepCheck: "Query sirf padhne layak hai, yeh check ho raha hai",
    stepRetry: "Pehli query reject hui, dobara check",
    stepPull: "{views} se {rows} rows la rahe hain",
    stepHighlights: "Highlights nikaal rahe hain",
    stepShow: "{tab} tab par dikha rahe hain",
    stepShowCard: "Jawaab report par dikha rahe hain",
    stepFailed: "Poora nahi ho paya",
    pathFast: "Fast path",
    pathChecked: "Jaanchi hui SELECT",
    rowsWord: "rows",
    sampleNote: "sample bills shaamil",
    paisaNote: "Query mein rakam paise mein hai (100 = ₹1).",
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
    dismiss: "हटाएँ",
    stepUnderstand: "सवाल समझ रहे हैं",
    stepFast: "तेज़ रास्ता इस्तेमाल हो रहा है",
    stepModel: "छोटा मॉडल SQL लिख रहा है",
    stepCheck: "क्वेरी सिर्फ पढ़ने योग्य है, यह जाँच हो रही है",
    stepRetry: "पहली क्वेरी रद्द हुई, फिर से जाँच",
    stepPull: "{views} से {rows} पंक्तियाँ ला रहे हैं",
    stepHighlights: "हाइलाइट निकाल रहे हैं",
    stepShow: "{tab} टैब पर दिखा रहे हैं",
    stepShowCard: "जवाब रिपोर्ट पर दिखा रहे हैं",
    stepFailed: "पूरा नहीं हो पाया",
    pathFast: "तेज़ रास्ता",
    pathChecked: "जाँची हुई SELECT",
    rowsWord: "पंक्तियाँ",
    sampleNote: "नमूना बिल शामिल",
    paisaNote: "क्वेरी में रकम पैसे में है (100 = ₹1)।",
  },
};

type Turn = { id: number; question: string; answer?: AskAnswer; revealed: number };

const ASK_OPEN_KEY = "billbolo.reports.askOpen";
const THREAD_KEY = "billbolo.reports.thread.v1";
const THREAD_KEEP = 6;

type SavedThread = { thread: Turn[]; pinnedId: number | null };

/** The last few answered questions and the pinned card, so a reload keeps them. */
function readThread(): SavedThread {
  try {
    const raw = localStorage.getItem(THREAD_KEY);
    if (!raw) return { thread: [], pinnedId: null };
    const parsed = JSON.parse(raw) as Partial<SavedThread>;
    const thread = (Array.isArray(parsed.thread) ? parsed.thread : [])
      .filter(
        (turn): turn is Turn =>
          !!turn &&
          typeof turn.id === "number" &&
          typeof turn.question === "string" &&
          !!turn.answer &&
          Array.isArray(turn.answer.steps) &&
          !!turn.answer.range &&
          !!turn.answer.focus,
      )
      .slice(-THREAD_KEEP)
      .map((turn) => ({ ...turn, revealed: turn.answer!.steps.length }));
    const pinnedId =
      typeof parsed.pinnedId === "number" && thread.some((turn) => turn.id === parsed.pinnedId) ? parsed.pinnedId : null;
    return { thread, pinnedId };
  } catch {
    return { thread: [], pinnedId: null };
  }
}

function storeThread(thread: Turn[], pinnedId: number | null) {
  try {
    const answered = thread.filter((turn) => turn.answer).slice(-THREAD_KEEP);
    localStorage.setItem(THREAD_KEY, JSON.stringify({ thread: answered, pinnedId }));
  } catch {
    /* private mode or full storage */
  }
}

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
  const [saved] = useState(readThread);
  const savedPin = saved.thread.find((turn) => turn.id === saved.pinnedId)?.answer?.focus;
  const [preset, setPreset] = useState<ReportPreset>(savedPin?.preset ?? "last_month");
  const [tab, setTab] = useState<Tab>((savedPin?.tab as Tab | null | undefined) ?? "sales");
  const [report, setReport] = useState<ReportPayload | null>(null);
  const [askOpen, setAskOpen] = useState(readAskOpen);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [pinnedId, setPinnedId] = useState<number | null>(saved.pinnedId);
  const panelRef = useRef<HTMLElement>(null);
  const pageRef = useRef<HTMLDivElement>(null);
  const spacerRef = useRef<HTMLDivElement>(null);
  const [thread, setThread] = useState<Turn[]>(saved.thread);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [missed, setMissed] = useState(false);
  const [error, setError] = useState("");
  const [config, setConfig] = useState<AppConfig | null>(null);
  const presetRef = useRef(preset);
  const busyRef = useRef(false);
  const idRef = useRef(Math.max(0, ...saved.thread.map((turn) => turn.id)) + 1);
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
  }, [preset, lang]);

  function setOpen(next: boolean, focus = true) {
    setAskOpen(next);
    storeAskOpen(next);
    if (!focus) return;
    window.setTimeout(() => {
      if (next) {
        inputRef.current?.focus();
        return;
      }
      toggleRef.current?.focus();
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
    setThread((prev) => [...prev, { id, question: trimmed, revealed: 0 }]);
    setDraft("");
    setBusy(true);
    try {
      const answer = await api.askReport(trimmed, presetRef.current);
      setThread((prev) => prev.map((turn) => (turn.id === id ? { ...turn, answer, revealed: 0 } : turn)));
      setPinnedId(id);
      if (answer.focus?.preset) setPreset(answer.focus.preset);
      if (answer.focus?.tab) setTab(answer.focus.tab);
      // The spoken reply follows the question's language, not the app's selected language.
      const spokenLang = answer.speech_lang ?? lang;
      void speak(answer.speech, speechLocale(spokenLang), spokenLang);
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

  useEffect(() => {
    const waiting = thread.some((turn) => turn.answer && turn.revealed < turn.answer.steps.length);
    if (!waiting) return;
    const timer = window.setTimeout(() => {
      setThread((prev) =>
        prev.map((turn) => {
          if (!turn.answer || turn.revealed >= turn.answer.steps.length) return turn;
          return { ...turn, revealed: turn.revealed + 1 };
        }),
      );
    }, 120);
    return () => window.clearTimeout(timer);
  }, [thread]);

  useEffect(() => {
    storeThread(thread, pinnedId);
  }, [thread, pinnedId]);

  useEffect(() => {
    const pinned = thread.find((turn) => turn.id === pinnedId);
    const names = pinned?.answer?.focus.highlight ?? [];
    const name = names[0];
    if (!name) return;
    const node = document.querySelector<HTMLElement>(`[data-highlight-row="${CSS.escape(name)}"]`);
    if (!node) return;
    // Other flashed rows in the same list (top customers, items) should show too when they fit.
    const group = names
      .map((each) => node.parentElement?.querySelector<HTMLElement>(`:scope > [data-highlight-row="${CSS.escape(each)}"]`) ?? null)
      .filter((each): each is HTMLElement => each !== null);
    const last = group.length ? group[group.length - 1] : node;
    // The bottom nav floats over the page, and on a phone the Ask drawer sits above it.
    // Reserve that space so the flashed row lands in the visible part, never under them.
    const desktop = window.matchMedia("(min-width: 768px)").matches;
    const drawer = !desktop && askOpen ? (panelRef.current?.getBoundingClientRect().height ?? 0) + 12 : 0;
    const bottom = 104 + drawer;
    // Bottom padding of a scrolling flex column does not add scroll room in Chrome,
    // so a real spacer at the end of the page provides it.
    if (spacerRef.current) spacerRef.current.style.height = `${bottom + 24}px`;
    const marginTop = desktop ? 16 : 64;
    for (const each of [node, last]) {
      each.style.scrollMarginTop = `${marginTop}px`;
      each.style.scrollMarginBottom = `${bottom}px`;
    }
    const frame = window.requestAnimationFrame(() => {
      const scroller = pageRef.current;
      const view = scroller ? scroller.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
      const first = node.getBoundingClientRect();
      const end = last.getBoundingClientRect();
      const room = view.bottom - Math.max(view.top, 0) - marginTop - bottom;
      const fits = end.bottom - first.top <= room;
      const above = first.top < Math.max(view.top, 0) + marginTop;
      (fits && !above ? last : node).scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [pinnedId, report, tab, thread, askOpen]);

  const labels: Record<Tab, string> = {
    sales: t.sales,
    customers: t.customers,
    items: t.items,
    gst: t.gst,
    stock: t.stock,
  };
  const maxBar = Math.max(1, ...(report?.sales.buckets.map((row) => row.paise) ?? [1]));
  const pinned = thread.find((turn) => turn.id === pinnedId && turn.answer) ?? null;
  const highlight = pinned?.answer?.focus.highlight ?? [];
  // Once a question has been asked, the chat input docks at the bottom of the Ask panel,
  // just above the bottom nav, and only the conversation scrolls above it.
  const docked = thread.length > 0;
  const threadBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!docked) return;
    const box = threadBoxRef.current;
    if (!box) return;
    const frame = window.requestAnimationFrame(() => {
      box.scrollTop = box.scrollHeight;
    });
    return () => window.cancelAnimationFrame(frame);
  }, [docked, thread, askOpen, busy, missed, voice.active]);

  return (
    <div ref={pageRef} className="flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-y-auto px-4 pb-28 md:px-6" data-testid="reports-page">
      {/* The Ask panel sits beside the whole report column, header included, so opening it
          narrows the column and the date range pills move over instead of being covered. */}
      <div className="flex items-start" data-testid="reports-columns">
      <div className="min-w-0 flex-1">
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

      <div className="mt-3 flex items-center gap-2">
        <div className="flex min-w-0 flex-1 gap-2 overflow-x-auto" role="tablist">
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
        <button
          ref={toggleRef}
          type="button"
          data-testid="ask-toggle"
          title={t.ask}
          aria-label={t.ask}
          aria-expanded={askOpen}
          aria-controls="ask-panel"
          onClick={() => setOpen(!askOpen)}
          className={`grid h-9 w-9 shrink-0 place-items-center rounded-full ${askOpen ? "bg-white text-ink shadow-paper" : "text-ink-soft hover:bg-white"}`}
        >
          <MicIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-3">
        <div className="min-w-0" data-testid={`panel-${tab}`}>
          {pinned ? (
            <AnswerCard
              answer={pinned.answer!}
              spokenLabel={t.spoken}
              howLabel={t.how}
              howNote={
                [
                  pinned.answer!.path === "fast" ? t.pathFast : t.pathChecked,
                  pinned.answer!.range.label,
                  `${pinned.answer!.row_count} ${t.rowsWord}`,
                  ...(pinned.answer!.sample ? [t.sampleNote] : []),
                ].join(" · ") + `. ${t.paisaNote}`
              }
              dismissLabel={t.dismiss}
              onDismiss={() => setPinnedId(null)}
              onSuggest={(question) => void submit(question)}
            />
          ) : null}
          {!report ? (
            <p className="px-2 py-8 text-ink-soft">{t.working}</p>
          ) : tab === "sales" ? (
            <SalesPanel report={report} maxBar={maxBar} t={t} highlight={highlight} />
          ) : tab === "customers" ? (
            <CustomersPanel report={report} t={t} highlight={highlight} />
          ) : tab === "items" ? (
            <ItemsPanel report={report} t={t} highlight={highlight} />
          ) : tab === "gst" ? (
            <GstPanel report={report} t={t} highlight={highlight} />
          ) : (
            <article className="mx-auto mt-6 max-w-md rounded-[28px] bg-white px-6 py-10 text-center shadow-paper">
              <p className="text-[12px] font-bold uppercase tracking-[0.14em] text-marigold">{t.stock}</p>
              <h2 className="mt-2 text-[28px] font-semibold tracking-tight">{t.stockTitle}</h2>
              <p className="mt-3 text-[15px] leading-relaxed text-ink-soft">{t.stockBody}</p>
            </article>
          )}
        </div>
      </div>
      </div>

        <aside
          ref={panelRef}
          id="ask-panel"
          data-testid="ask-panel"
          aria-labelledby="ask-title"
          aria-hidden={!askOpen}
          className={`motion-reduce:transition-none max-md:fixed max-md:inset-x-3 ${docked ? "" : "max-md:bottom-[84px]"} max-md:top-auto max-md:z-40 max-md:max-h-[46dvh] ${docked ? "max-md:bottom-[calc(70px+env(safe-area-inset-bottom))] max-md:flex max-md:flex-col max-md:overflow-hidden max-md:pb-[26px]" : "max-md:overflow-y-auto"} max-md:rounded-[28px] max-md:bg-[#f4efe6] max-md:p-3 max-md:shadow-paper max-md:transition-transform max-md:duration-300 max-md:ease-out ${docked ? "md:fixed md:bottom-[72px] md:right-[max(1.5rem,calc((100vw-1180px)/2+1.5rem))] md:top-[86px] md:z-30 md:flex md:flex-col md:overflow-hidden md:bg-[#f4efe6] md:pb-[26px]" : "md:sticky md:top-3 md:max-h-[calc(100dvh-8.5rem)] md:overflow-y-auto"} md:shrink-0 md:overflow-x-hidden md:transition-[width] md:duration-300 md:ease-out ${askOpen ? "max-md:translate-y-0 md:w-[352px] md:pl-3 lg:w-[412px]" : "pointer-events-none max-md:translate-y-[120%] md:w-0"}`}
        >
          <div className={`flex min-w-0 flex-col gap-3 md:w-full md:pr-1 ${docked ? "min-h-0 flex-1 md:pl-3" : ""}`}>
            <div className={`flex items-start justify-between gap-2 ${docked ? "shrink-0" : ""}`} data-ask-head>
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
                aria-label={t.collapse}
                title={t.collapse}
                className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-ink-soft transition-colors hover:bg-white hover:text-ink"
              >
                <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
                  <path d="M6 6l12 12M18 6L6 18" strokeLinecap="round" />
                </svg>
              </button>
            </div>
            <div
              ref={threadBoxRef}
              data-testid="ask-thread"
              className={`flex flex-col gap-3 ${docked ? "min-h-0 flex-1 overflow-y-auto overscroll-contain pb-1 md:pr-1" : ""}`}
            >
              {thread.map((turn) => (
                <div key={turn.id} className="flex flex-col gap-2">
                  <div className="max-w-[92%] self-end rounded-[18px] rounded-br-md bg-ink px-3.5 py-2.5 text-[15px] font-medium text-cream" data-testid="ask-bubble">
                    <p className="text-[10px] font-bold uppercase tracking-[0.08em] text-cream/70">{t.you}</p>
                    {turn.question}
                  </div>
                  {turn.answer ? (
                    <ProgressTrail turn={turn} t={t} labels={labels} />
                  ) : busy ? (
                    <p className="text-[13px] text-ink-soft">{t.working}</p>
                  ) : null}
                </div>
              ))}
            </div>
            {voice.active ? (
              <p className={`flex items-center gap-2 ${docked ? "shrink-0" : ""} text-[13px] font-semibold text-ink`} data-testid="ask-hearing">
                <Waveform />
                {t.hearing}
              </p>
            ) : null}
            {missed ? <p className={`text-[13px] text-[#8C2F28] ${docked ? "shrink-0" : ""}`}>{t.missed}</p> : null}
            <form
              data-testid="ask-form"
              data-docked={docked ? "1" : "0"}
              className={`flex items-center gap-2 rounded-full bg-white p-1.5 pl-3.5 shadow-paper ${docked ? "shrink-0" : ""}`}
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
        {docked && askOpen ? <div aria-hidden className="hidden md:block md:w-[352px] md:shrink-0 lg:w-[412px]" data-testid="ask-dock-space" /> : null}
      </div>
      <div ref={spacerRef} aria-hidden className="shrink-0" data-testid="reports-spacer" />
    </div>
  );
}

function SalesPanel({
  report,
  maxBar,
  t,
  highlight,
}: {
  report: ReportPayload;
  maxBar: number;
  t: (typeof COPY)["en"];
  highlight: string[];
}) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.sales} n={report.sales.payable} s={t.paid} flash={highlight.includes(report.sales.payable)} />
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

function CustomersPanel({ report, t, highlight }: { report: ReportPayload; t: (typeof COPY)["en"]; highlight: string[] }) {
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
              <tr key={`${row.kind}-${row.name}`} data-highlight-row={row.name} className={`border-t border-ink/10 ${highlight.includes(row.name) ? "bb-hl" : ""}`}>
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

function ItemsPanel({ report, t, highlight }: { report: ReportPayload; t: (typeof COPY)["en"]; highlight: string[] }) {
  const rows = [...report.items.rows];
  if (report.items.bottom && highlight.includes(report.items.bottom.name) && !rows.some((row) => row.name === report.items.bottom?.name)) {
    rows.push(report.items.bottom);
  }
  const max = Math.max(1, ...rows.map((row) => row.paise));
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
            {rows.map((row) => (
              <tr key={row.name} data-highlight-row={row.name} className={`border-t border-ink/10 ${highlight.includes(row.name) ? "bb-hl" : ""}`}>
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

function GstPanel({ report, t, highlight }: { report: ReportPayload; t: (typeof COPY)["en"]; highlight: string[] }) {
  return (
    <div>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        <Kpi k={t.taxable} n={report.gst.taxable} s={t.taxable} flash={highlight.includes(report.gst.taxable)} />
        <Kpi k="CGST" n={report.gst.cgst} s={t.local} flash={highlight.includes(report.gst.cgst)} />
        <Kpi k="SGST" n={report.gst.sgst} s={t.local} flash={highlight.includes(report.gst.sgst)} />
        <Kpi k="IGST" n={report.gst.igst} s={t.noIgst} flash={highlight.includes(report.gst.igst)} />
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

function Kpi({ k, n, s, flash = false }: { k: string; n: string; s: string; flash?: boolean }) {
  return (
    <article data-highlight-row={flash ? n : undefined} className={`rounded-[22px] bg-white p-3.5 shadow-paper ${flash ? "bb-hl" : ""}`}>
      <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-ink-soft">{k}</p>
      <p className="mt-1 truncate text-[22px] font-semibold tracking-tight tabular md:text-[26px]">{n}</p>
      {s ? <p className="mt-1 truncate text-[12px] text-ink-soft">{s}</p> : null}
    </article>
  );
}

function AnswerCard({
  answer,
  spokenLabel,
  howLabel,
  howNote,
  dismissLabel,
  onDismiss,
  onSuggest,
}: {
  answer: AskAnswer;
  spokenLabel: string;
  howLabel: string;
  howNote: string;
  dismissLabel: string;
  onDismiss: () => void;
  onSuggest: (question: string) => void;
}) {
  const max = Math.max(1, ...(answer.chart?.points.map((point) => point.value) ?? [1]));
  return (
    <article id="report-answer" className="mb-3 rounded-[22px] bg-white p-4 shadow-paper" data-testid="report-answer">
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-[16px] font-semibold leading-snug">{answer.headline}</h3>
        <button type="button" data-testid="answer-dismiss" onClick={onDismiss} className="h-9 shrink-0 rounded-full px-3 text-[13px] font-semibold text-ink-soft">
          {dismissLabel}
        </button>
      </div>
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
      {!answer.chart && answer.table.rows.length > 0 ? (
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
          <p className="mt-2 text-[12px] leading-snug text-ink-soft">{howNote}</p>
        </details>
      ) : null}
      {answer.highlights.length > 0 ? (
        <div className="mt-3 grid gap-2" data-testid="answer-highlights">
          {answer.highlights.map((item) =>
            item.kind === "suggestion" && item.question ? (
              <button
                key={item.text}
                type="button"
                onClick={() => onSuggest(item.question)}
                className="flex items-start gap-2 rounded-2xl bg-[#E7F8EE] px-3 py-2 text-left text-[13px] leading-snug text-[#17663A]"
              >
                <HighlightIcon kind={item.kind} />
                <span>{item.text}</span>
              </button>
            ) : (
              <p
                key={item.text}
                className={`flex items-start gap-2 rounded-2xl px-3 py-2 text-[13px] leading-snug ${item.kind === "recommendation" ? "bg-[#FFF7EA] text-[#8A5A12]" : "bg-[#EBF0FA] text-[#2C4482]"}`}
              >
                <HighlightIcon kind={item.kind} />
                <span>{item.text}</span>
              </p>
            ),
          )}
        </div>
      ) : null}
    </article>
  );
}

function HighlightIcon({ kind }: { kind: string }) {
  const path =
    kind === "recommendation"
      ? "M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3z"
      : kind === "suggestion"
        ? "M5 12h12M13 6l6 6-6 6"
        : "M12 8v5M12 16h.01M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16z";
  return (
    <svg viewBox="0 0 24 24" className="mt-0.5 h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
      <path d={path} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function ProgressTrail({
  turn,
  t,
  labels,
}: {
  turn: Turn;
  t: (typeof COPY)["en"];
  labels: Record<Tab, string>;
}) {
  const steps = turn.answer?.steps ?? [];
  return (
    <ol className="grid gap-1.5" data-testid="ask-progress">
      {steps.map((step, index) => {
        const state = index < turn.revealed ? (step.status === "failed" ? "failed" : "done") : index === turn.revealed ? "active" : "wait";
        if (state === "wait") return null;
        const show = step.id === "show";
        return (
          <li key={`${step.id}-${index}`}>
            {show && state === "done" ? (
              <button type="button" onClick={() => document.getElementById("report-answer")?.scrollIntoView({ behavior: "smooth", block: "start" })} className="flex w-full items-start gap-2 text-left text-[13px]" data-testid="ask-step" data-status={state}>
                <StepMark state={state} />
                <span>{stepText(step, t, labels)}</span>
              </button>
            ) : (
              <p className="flex items-start gap-2 text-[13px]" data-testid="ask-step" data-status={state}>
                <StepMark state={state} />
                <span>{stepText(step, t, labels)}</span>
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function stepText(step: AskStep, t: (typeof COPY)["en"], labels: Record<Tab, string>) {
  if (step.id === "understand") return t.stepUnderstand;
  if (step.id === "route") return step.path === "model" ? t.stepModel : t.stepFast;
  if (step.id === "check") return step.status === "retried" ? t.stepRetry : t.stepCheck;
  if (step.id === "pull") return t.stepPull.replace("{rows}", String(step.rows ?? 0)).replace("{views}", (step.views ?? []).join(", "));
  if (step.id === "highlights") return t.stepHighlights;
  if (step.id === "show") {
    const tab = step.tab && step.tab in labels ? labels[step.tab as Tab] : "";
    return tab ? t.stepShow.replace("{tab}", tab) : t.stepShowCard;
  }
  return step.message || t.stepFailed;
}

function StepMark({ state }: { state: "done" | "failed" | "active" | "wait" }) {
  if (state === "active") {
    return <span className="mt-1 h-3.5 w-3.5 shrink-0 animate-spin rounded-full border-2 border-marigold border-t-transparent" aria-hidden />;
  }
  if (state === "failed") {
    return <span className="mt-0.5 text-[13px] font-bold text-[#8C2F28]" aria-hidden>!</span>;
  }
  return <span className="mt-0.5 text-[13px] font-bold text-[#17663A]" aria-hidden>✓</span>;
}
