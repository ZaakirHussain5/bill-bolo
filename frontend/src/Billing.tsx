import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { CustomerSection } from "./Customer";
import { MicIcon, SendIcon } from "./icons";
import { speechLocale, useLang } from "./i18n";
import { rupee, speak, unitLabel } from "./speech";
import type { AppConfig, Bill, Effect, Line } from "./types";
import { useVoice } from "./voice";

type Props = {
  bill: Bill;
  config: AppConfig;
  pending: Effect | null;
  onBill: (bill: Bill) => void;
  onPending: (effect: Effect | null) => void;
  onShare: (bill: Bill) => void;
  onError: (message: string) => void;
};

export function Billing({ bill, config, pending, onBill, onPending, onShare, onError }: Props) {
  const { lang, t } = useLang();
  const locale = speechLocale(lang);
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState<Effect | null>(null);
  const questionRef = useRef<Effect | null>(null);
  questionRef.current = question;
  const busyRef = useRef(false);
  const [transcribing, setTranscribing] = useState(0);
  const queue = useRef<string[]>([]);

  const voice = useVoice({
    mode: config.stt_provider === "browser" ? "browser" : "server",
    locale,
    onUtterance: (heard) => void submit(heard),
    onAudio: (blob) => {
      setTranscribing((n) => n + 1);
      void api
        .transcribe(blob)
        .then((result) => {
          if (result.text?.trim()) void submit(result.text);
        })
        .catch((error: unknown) => onError(error instanceof Error ? error.message : t.micFailed))
        .finally(() => setTranscribing((n) => Math.max(0, n - 1)));
    },
    onError: (reason) => onError(reason === "unsupported" ? t.noBrowserMic : reason === "denied" ? t.micDenied : t.micFailed),
  });

  useEffect(() => {
    window.speechSynthesis?.getVoices();
  }, []);

  // A changed language invalidates a pending question's wording.
  useEffect(() => setQuestion(null), [lang]);

  function say(line: string) {
    void voice.mute(speak(line, locale));
  }

  async function submit(raw: string) {
    const utterance = raw.trim();
    if (!utterance) return;
    if (busyRef.current) {
      queue.current.push(utterance);
      return;
    }
    busyRef.current = true;
    setBusy(true);
    setText("");
    try {
      const context = (questionRef.current?.context as Record<string, unknown> | undefined) ?? null;
      const result = await api.say(utterance, context);
      onBill(result.bill);
      const ambiguous = result.effects.find((effect) => effect.type === "ambiguous");
      onPending(ambiguous || null);
      setQuestion(result.clarify && !ambiguous ? result.clarify : null);
      if (result.effects.some((effect) => effect.type === "share")) onShare(result.bill);
      if (result.speech) say(result.speech);
    } catch (error) {
      onError(error instanceof Error ? error.message : t.didntGet);
    } finally {
      busyRef.current = false;
      setBusy(false);
      const next = queue.current.shift();
      if (next) void submit(next);
    }
  }

  async function choose(itemId: number) {
    if (!pending) return;
    setBusy(true);
    try {
      const next = await api.choose({
        item_id: itemId,
        qty: pending.qty || "1",
        unit: pending.unit,
        heard: pending.heard || pending.name || "",
      });
      onBill(next);
      onPending(null);
      say(t.sayAdded);
    } catch (error) {
      onError(error instanceof Error ? error.message : t.addFailed);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    try {
      onBill(await api.removeLine(id));
    } catch (error) {
      onError(error instanceof Error ? error.message : t.removeFailed);
    }
  }

  const mode =
    config.llm_provider === "rules"
      ? config.stt_provider === "browser"
        ? "Rules · browser voice"
        : `Rules · ${config.stt_provider === "openai" ? "OpenAI" : "Sarvam"} speech`
      : `${config.llm_provider} · ${config.stt_provider}`;

  const working = busy || transcribing > 0;
  const status = working
    ? t.processing
    : voice.state === "hearing"
      ? t.hearing
      : voice.state === "muted"
        ? t.micBlocked
        : voice.active
          ? t.listeningHint
          : t.tapToTalk;

  return (
    <div className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] md:gap-5 md:px-6 md:pb-6 lg:gap-6 lg:px-8">
      {/* Bill: top on phones, right column on wide screens */}
      <section className="order-1 flex min-h-0 flex-1 flex-col md:order-2 md:rounded-[32px] md:bg-white/60 md:p-2 md:shadow-paper">
        <BillPanel bill={bill} mode={mode} pending={pending} onRemove={remove} onBill={onBill} onError={onError} onShare={onShare} />
      </section>

      {/* Voice: docked at the bottom on phones, left column on wide screens */}
      <section className="order-2 shrink-0 md:order-1 md:flex md:min-h-0 md:flex-col md:overflow-y-auto">
        <div className="space-y-2 px-4 pb-2 md:space-y-4 md:px-0 md:pb-0">
          {pending?.type === "ambiguous" ? (
            <div className="rounded-[24px] border border-marigold/60 bg-[#FFF8EC] p-3 md:p-4" data-testid="disambiguation">
              <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-[#C47E12]">{t.whichOne}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {(pending.candidates || []).map((candidate) => (
                  <button
                    key={candidate.item_id}
                    type="button"
                    disabled={busy}
                    onClick={() => void choose(candidate.item_id)}
                    className="min-h-11 rounded-full bg-white px-3 py-2 text-left shadow-sm ring-1 ring-ink/10 transition hover:ring-marigold"
                  >
                    <span className="block text-[14px] font-semibold leading-tight">{candidate.name}</span>
                    <span className="block text-[12px] text-ink-soft">
                      {rupee(candidate.price, true)} · {candidate.unit} · GST {candidate.gst_rate}%
                    </span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {question ? (
            <div className="flex items-start gap-3 rounded-[24px] bg-ink p-3 text-cream shadow-paper md:p-4" data-testid="followup" role="status">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-marigold text-[15px] font-bold text-ink">?</span>
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.askedLabel}</p>
                <p className="text-[16px] font-medium leading-snug md:text-[18px]">{question.question}</p>
              </div>
              <button type="button" onClick={() => setQuestion(null)} className="ml-auto h-8 w-8 shrink-0 rounded-full text-cream/70 hover:text-cream" aria-label={t.close}>
                ×
              </button>
            </div>
          ) : null}

          <div className="rounded-[28px] md:bg-white md:p-6 md:shadow-paper">
            <div className="hidden md:block">
              <p className="text-[12px] font-semibold uppercase tracking-[0.18em] text-marigold">{t.voiceTitle}</p>
              <p className="mt-1 text-[22px] font-semibold leading-tight lg:text-[26px]">{t.tagline}</p>
            </div>
            <div className="flex items-center gap-4 md:mt-6 md:flex-col md:gap-3">
              <MicButton
                active={voice.active}
                hearing={voice.state === "hearing"}
                busy={working}
                label={voice.active ? t.tapToStop : t.speak}
                onClick={() => (voice.active ? voice.stop() : voice.start())}
              />
              <div className="min-w-0 flex-1 md:text-center">
                <p className="text-[14px] font-medium text-ink md:text-[15px]" data-testid="voice-status" aria-live="polite">
                  {status}
                </p>
                <button
                  type="button"
                  onClick={() => setTyping((open) => !open)}
                  className="mt-0.5 text-[13px] font-medium text-ink-soft underline decoration-ink/20 underline-offset-4 hover:text-ink"
                  data-testid="type-toggle"
                >
                  {typing ? t.hideTyping : t.typeInstead}
                </button>
                {voice.active ? <ListeningPill live={voice.state === "hearing"} /> : null}
              </div>
            </div>
            {typing ? (
              <form
                className="mt-3 flex items-center gap-2 rounded-full bg-white p-1.5 shadow-paper md:bg-cream md:shadow-none"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submit(text);
                }}
              >
                <input
                  autoFocus
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  placeholder={t.placeholder}
                  aria-label={t.placeholder}
                  className="h-11 min-w-0 flex-1 bg-transparent px-3 text-[16px] outline-none placeholder:text-ink-soft/70"
                  data-testid="utterance"
                />
                <button type="submit" className="grid h-11 w-11 place-items-center rounded-full bg-ink text-cream" aria-label={t.send} disabled={busy}>
                  <SendIcon />
                </button>
              </form>
            ) : null}
            <div className="mt-6 hidden border-t border-dashed border-ink/10 pt-4 md:block">
              <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-ink-soft">{t.tryLabel}</p>
              <ul className="mt-2 space-y-1.5">
                {t.tips.map((tip) => (
                  <li key={tip}>
                    <button
                      type="button"
                      onClick={() => void submit(tip)}
                      className="w-full rounded-2xl bg-cream px-3 py-2 text-left text-[15px] text-ink transition hover:bg-[#FFF4E2]"
                    >
                      “{tip}”
                    </button>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-[12px] text-ink-soft">{mode}</p>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

function MicButton({
  active,
  hearing,
  busy,
  label,
  onClick,
}: {
  active: boolean;
  hearing: boolean;
  busy: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      aria-pressed={active}
      data-testid="mic"
      className="relative grid h-[68px] w-[68px] shrink-0 place-items-center rounded-full md:h-[120px] md:w-[120px]"
    >
      {active ? (
        <span className="pointer-events-none absolute inset-0" aria-hidden data-testid="mic-ripple">
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className={`bb-ripple absolute inset-0 rounded-full border-[3px] border-marigold ${hearing ? "bb-ripple-fast" : ""}`}
              style={{ animationDelay: `${i * 0.6}s` }}
            />
          ))}
        </span>
      ) : null}
      <span className="relative grid h-full w-full place-items-center rounded-full bg-marigold text-ink shadow-mic transition hover:brightness-105">
        {busy ? <Dots /> : <MicIcon className="h-8 w-8 md:h-11 md:w-11" />}
      </span>
    </button>
  );
}

function ListeningPill({ live }: { live: boolean }) {
  return (
    <span
      className="mt-2 flex h-[38px] w-[150px] md:mx-auto items-center justify-center gap-[4px] rounded-full bg-ink md:h-[46px] md:w-[180px]"
      aria-hidden
      data-testid="listening-pill"
    >
      {[0, 1, 2, 3, 4, 5, 6].map((i) => (
        <span
          key={i}
          className={`block w-[5px] rounded-full bg-marigold ${live ? "bb-eq" : "bb-eq bb-eq-idle"}`}
          style={{ animationDelay: `${i * 0.11}s` }}
        />
      ))}
    </span>
  );
}

function Dots() {
  return (
    <span className="flex gap-1" aria-hidden>
      {[0, 1, 2].map((i) => (
        <span key={i} className="bb-dot block h-2 w-2 rounded-full bg-current md:h-3 md:w-3" style={{ animationDelay: `${i * 0.15}s` }} />
      ))}
    </span>
  );
}

function BillPanel({
  bill,
  mode,
  pending,
  onRemove,
  onBill,
  onError,
  onShare,
}: {
  bill: Bill;
  mode: string;
  pending: Effect | null;
  onRemove: (id: number) => void;
  onBill: (bill: Bill) => void;
  onError: (message: string) => void;
  onShare: (bill: Bill) => void;
}) {
  const { t } = useLang();
  const count = bill.lines.length;
  const blocked = bill.missing_rates > 0;
  const seen = useRef<Set<number>>(new Set());
  const delays = new Map<number, number>();
  let fresh = 0;
  for (const line of bill.lines) if (!seen.current.has(line.id)) delays.set(line.id, fresh++ * 0.45);
  useEffect(() => {
    seen.current = new Set(bill.lines.map((line) => line.id));
  });
  return (
    <>
      <div className="px-4 pb-1 pt-1 md:px-5 md:pt-4">
        <p className="text-[11px] font-semibold tracking-[0.18em] text-ink-soft">{t.total}</p>
        <div className="flex items-end justify-between">
          <p
            key={`${bill.id}-${bill.payable_rupees}`}
            className={`tabular rounded-2xl text-[52px] font-medium leading-none tracking-tight md:text-[60px] ${bill.payable_rupees > 0 ? "bb-pop" : ""}`}
            data-testid="payable"
          >
            <span className="mr-1 text-[28px] text-marigold">₹</span>
            {bill.payable_rupees.toLocaleString("en-IN")}
          </p>
          <p className="pb-1 text-right text-[13px] text-ink-soft">
            Bill #{bill.id}
            <br />
            {count === 0 ? t.emptyBill : count === 1 ? t.oneItem : t.nItems(count)}
          </p>
        </div>
        {blocked ? (
          <p className="mt-1 text-[12px] font-medium text-[#B3261E]">{t.unpricedNote(bill.missing_rates)}</p>
        ) : (
          <p className="text-[12px] text-ink-soft md:hidden">{mode}</p>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-3 md:px-2">
        <CustomerSection bill={bill} onBill={onBill} onError={onError} />
        <div className="rounded-[28px] bg-white px-4 py-4 shadow-paper md:px-5" data-testid="bill-lines">
          {count === 0 ? (
            <div className="px-1 py-6 text-center md:py-12">
              <p className="text-[13px] font-semibold uppercase tracking-[0.16em] text-marigold">{t.sayPrompt}</p>
              <p className="mt-2 text-[20px] font-medium leading-snug md:text-[24px]">{t.example}</p>
              <p className="mt-3 text-[14px] text-ink-soft">{t.exampleHint}</p>
            </div>
          ) : (
            <>
              <ul className="space-y-3">
                {bill.lines.map((line) => (
                  <BillLineRow key={line.id} line={line} delay={delays.get(line.id)} onRemove={onRemove} onBill={onBill} onError={onError} />
                ))}
              </ul>
              {!pending ? (
                <div className="mt-2 space-y-1 border-t border-dashed border-ink/15 pt-3 text-[13px] text-ink-soft">
                  <Row label="Taxable" value={rupee(bill.taxable_total, true)} />
                  {bill.breakup.map((row) => (
                    <Row key={row.rate} label={`GST ${row.rate}% · CGST / SGST`} value={`${rupee(row.cgst, true)} / ${rupee(row.sgst, true)}`} />
                  ))}
                  <Row label="Round off" value={rupee(bill.round_off, true)} />
                </div>
              ) : null}
            </>
          )}
        </div>

        {count > 0 ? (
          <div className="mt-3 hidden md:block" data-testid="bill-actions">
            {blocked ? (
              <p className="mb-2 rounded-2xl bg-[#FCE8E6] px-3 py-2 text-[13px] font-medium text-[#8C1D18]" data-testid="blocked-reason">
                {t.blockedReason(bill.missing_names.join(", "))}
              </p>
            ) : null}
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                disabled={blocked}
                onClick={() => onShare(bill)}
                className="h-12 rounded-full bg-[#0E6B4E] text-[15px] font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
              >
                {t.whatsapp}
              </button>
              <button
                type="button"
                disabled={blocked}
                onClick={() => onShare(bill)}
                className="h-12 rounded-full bg-marigold text-[15px] font-semibold text-ink disabled:cursor-not-allowed disabled:opacity-40"
              >
                {t.upiQr}
              </button>
              <button
                type="button"
                disabled={blocked}
                onClick={() => window.print()}
                className="h-12 rounded-full bg-ink text-[15px] font-semibold text-cream disabled:cursor-not-allowed disabled:opacity-40"
              >
                {t.print}
              </button>
            </div>
          </div>
        ) : null}
      </div>
    </>
  );
}

function BillLineRow({
  line,
  delay,
  onRemove,
  onBill,
  onError,
}: {
  line: Line;
  delay?: number;
  onRemove: (id: number) => void;
  onBill: (bill: Bill) => void;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const [rate, setRate] = useState("");
  const [gst, setGst] = useState(line.gst_rate || "5");
  const [save, setSave] = useState(true);
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const valid = /^\d+(\.\d{1,2})?$/.test(rate.trim()) && Number(rate) > 0;

  async function commit() {
    setTouched(true);
    if (!valid || saving) return;
    setSaving(true);
    try {
      onBill(await api.setRate(line.id, { unit_price: rate.trim(), gst_rate: gst, save_to_catalogue: save }));
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    } finally {
      setSaving(false);
    }
  }

  return (
    <li
      style={delay === undefined ? undefined : { animationDelay: `${delay}s` }}
      className={`${delay === undefined ? "" : "bb-row-in "}border-b border-dashed border-ink/10 pb-3 last:border-0 ${line.needs_rate ? "-mx-2 rounded-2xl border-l-4 border-l-[#D93025] bg-[#FEF4F3] px-2 pt-2" : ""}`}
      data-testid={line.needs_rate ? "line-needs-rate" : undefined}
    >
      <div className="flex items-start gap-3">
        <div className="grid h-11 min-w-11 place-items-center rounded-2xl bg-[#FFF4E2] px-2 text-[15px] font-semibold tabular">{line.qty}</div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <p className="font-semibold leading-tight">
              {line.name}
              {line.name_hi ? <span className="mt-0.5 block text-[13px] font-normal text-ink-soft">{line.name_hi}</span> : null}
            </p>
            <p className={`tabular shrink-0 font-medium ${line.needs_rate ? "text-[#B3261E]" : ""}`}>
              {line.gross ? rupee(line.gross) : t.notPriced}
            </p>
          </div>
          {line.needs_rate ? (
            <div className="mt-2">
              <div className="flex flex-wrap items-center gap-2">
                <label className="relative">
                  <span className="sr-only">{t.ratePlaceholder}</span>
                  <input
                    inputMode="decimal"
                    value={rate}
                    onChange={(event) => setRate(event.target.value)}
                    onBlur={() => setTouched(true)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") void commit();
                    }}
                    placeholder={t.ratePlaceholder}
                    aria-invalid={!valid}
                    aria-required
                    data-testid="rate-input"
                    className="h-10 w-28 rounded-xl border-2 border-[#D93025] bg-white px-3 text-[15px] tabular outline-none focus:ring-4 focus:ring-[#D93025]/15"
                  />
                </label>
                <span className="text-[13px] text-ink-soft">/ {unitLabel(line.unit)}</span>
                <select
                  value={gst}
                  onChange={(event) => setGst(event.target.value)}
                  aria-label="GST"
                  className="h-10 rounded-xl border border-ink/15 bg-white px-2 text-[14px]"
                >
                  {["0", "5", "12", "18"].map((value) => (
                    <option key={value} value={value}>
                      GST {value}%
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => void commit()}
                  disabled={saving}
                  className="h-10 rounded-full bg-ink px-4 text-[14px] font-semibold text-cream disabled:opacity-50"
                >
                  {t.setRate}
                </button>
              </div>
              <p className="mt-1.5 flex items-center gap-1 text-[12px] font-semibold text-[#B3261E]" role="alert">
                <span aria-hidden className="inline-block h-1.5 w-1.5 rounded-full bg-[#D93025]" />
                {touched && rate.trim() && !valid ? t.rateInvalid : t.rateRequired}
              </p>
              <label className="mt-1.5 flex items-center gap-2 text-[13px] text-ink-soft">
                <input type="checkbox" checked={save} onChange={(event) => setSave(event.target.checked)} className="h-4 w-4 accent-[#1F2A5C]" />
                {t.saveToCatalogue}
              </label>
            </div>
          ) : (
            <p className="text-[13px] text-ink-soft">
              {unitLabel(line.unit)} · {rupee(line.unit_price, true)} · GST {line.gst_rate}%
            </p>
          )}
        </div>
        <button
          type="button"
          className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-[20px] text-ink-soft hover:bg-cream"
          aria-label={`${t.remove} ${line.name}`}
          onClick={() => onRemove(line.id)}
        >
          ×
        </button>
      </div>
    </li>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between">
      <span>{label}</span>
      <span className="tabular text-ink">{value}</span>
    </div>
  );
}

export function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className={`h-10 rounded-full px-3 text-[14px] font-medium ${active ? "bg-ink text-cream" : "bg-cream text-ink"}`}>
      {children}
    </button>
  );
}
