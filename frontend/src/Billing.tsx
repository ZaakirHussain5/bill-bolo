import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { Adjustments } from "./Adjustments";
import { DiscountConfirm, clampDiscount, isBigDiscount } from "./DiscountConfirm";
import { BillingCatalogue } from "./BillingCatalogue";
import { CustomerBar, type CustomerControl } from "./Customer";
import { FallbackPanel, type VoiceFailure } from "./Fallback";
import { TrashIcon, SendIcon } from "./icons";
import { takeClauses } from "./clauses";
import { interpretUtterance, reconcileSpots, type Spot } from "./provisional";
import { isLang, speechLocale, useLang, type Lang } from "./i18n";
import { isNetworkError, readCatalogue, withAdjust, withCustomer, withItem, withLineDiscount, withPrice, withQty, withoutLine, writeCatalogue } from "./offline";
import { rupee, speak, unitLabel } from "./speech";
import type { AppConfig, Bill, CatalogueItem, Effect, Line } from "./types";
import { useOfflineBill } from "./useOfflineBill";
import { useVoice, type PartialMeta } from "./voice";

export type MicControl = {
  active: () => boolean;
  start: () => void;
  stop: () => void;
};

type Props = {
  bill: Bill;
  config: AppConfig;
  pending: Effect | null;
  onBill: (bill: Bill) => void;
  onPending: (effect: Effect | null) => void;
  onShare: (bill: Bill) => void;
  onError: (message: string) => void;
  onNewBill: () => void;
  onListen: (state: { active: boolean; hearing: boolean }) => void;
  bindMic: (control: MicControl) => void;
};

type Toast = { id: number; text: string; undo?: () => Promise<void> };

export function Billing({ bill, config, pending, onBill, onPending, onShare, onError, onNewBill, onListen, bindMic }: Props) {
  const { lang, t } = useLang();
  const draft = useOfflineBill(bill, onBill);
  const shown = draft.bill;
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState<Effect | null>(null);
  const questionRef = useRef<Effect | null>(null);
  questionRef.current = question;
  const busyRef = useRef(false);
  const [transcribing, setTranscribing] = useState(0);
  const queue = useRef<{ text: string; voice: boolean }[]>([]);
  const [failure, setFailure] = useState<{ kind: VoiceFailure; heard: string } | null>(null);
  const [catalogue, setCatalogue] = useState<CatalogueItem[]>(() => readCatalogue());
  const [toast, setToast] = useState<Toast | null>(null);
  const [flashLines, setFlashLines] = useState<number[]>([]);
  const [flashItem, setFlashItem] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [liveSpots, setLiveSpots] = useState<Spot[]>([]);
  const qtyTimer = useRef<number | null>(null);
  const applied = useRef("");
  const committed = useRef(false);
  const pendingSpeech = useRef<{ text: string; lang: Lang } | null>(null);
  const spoken = useRef(false);
  const voiceActive = useRef(false);
  const flashToken = useRef(0);
  const catalogueRef = useRef(catalogue);
  catalogueRef.current = catalogue;
  const shownRef = useRef(shown);
  const customerRef = useRef<CustomerControl | null>(null);
  shownRef.current = shown;
  const pipe = useRef<{ running: boolean; next: { blob: Blob; final: boolean; fresh: boolean } | null }>({
    running: false,
    next: null,
  });

  useEffect(() => {
    void api
      .catalogue()
      .then((items) => {
        setCatalogue(items);
        writeCatalogue(items);
      })
      .catch(() => undefined);
  }, []);

  function failVoice(kind: VoiceFailure, heard = "") {
    setFailure({ kind, heard });
    setTyping(false);
  }

  function resetListen() {
    applied.current = "";
    committed.current = false;
    spoken.current = false;
    pendingSpeech.current = null;
    setLiveSpots([]);
    if (qtyTimer.current) window.clearTimeout(qtyTimer.current);
  }

  function markFresh(ids: number[], itemId: number | null) {
    if (!ids.length && itemId == null) return;
    const token = Date.now();
    flashToken.current = token;
    setFlashLines(ids);
    setFlashItem(itemId);
    window.setTimeout(() => {
      if (flashToken.current !== token) return;
      setFlashLines([]);
      setFlashItem(null);
    }, 1300);
  }

  function showToast(next: Toast) {
    setToast(next);
    window.setTimeout(() => setToast((current) => (current?.id === next.id ? null : current)), 4200);
  }

  const acceptRef = useRef<(text: string, meta: PartialMeta) => void>(() => undefined);

  const voice = useVoice({
    mode: config.stt_provider === "browser" ? "browser" : "server",
    onPartial: (heard, meta) => acceptRef.current(heard, meta),
    onAudioChunk: (blob, meta) => {
      pipe.current.next = { blob, ...meta };
      void drain();
    },
    onEmpty: () => failVoice("empty"),
    onError: (reason) => failVoice(reason === "unsupported" ? "unsupported" : reason === "denied" ? "denied" : "stt"),
  });

  voiceActive.current = voice.active;

  function say(line: string, speechLang?: Lang) {
    const chosen = speechLang ?? lang;
    void voice.mute(speak(line, speechLocale(chosen), chosen));
  }

  function flushSpeech() {
    if (voiceActive.current || spoken.current) return;
    const pending = pendingSpeech.current;
    if (!pending?.text) return;
    spoken.current = true;
    pendingSpeech.current = null;
    say(pending.text, pending.lang);
  }

  useEffect(() => {
    onListen({ active: voice.active, hearing: voice.state === "hearing" });
    if (!voice.active) flushSpeech();
    // flushSpeech closes over the latest say/voice; voice state is the trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voice.active, voice.state]);

  useEffect(() => {
    bindMic({
      active: () => voice.active,
      start: () => {
        resetListen();
        setFailure(null);
        voice.start();
      },
      stop: () => voice.stop(),
    });
  });

  useEffect(() => {
    window.speechSynthesis?.getVoices();
  }, []);

  useEffect(() => {
    if (voice.active) return;
    const timer = window.setTimeout(() => setLiveSpots([]), 1600);
    return () => window.clearTimeout(timer);
  }, [voice.active]);

  useEffect(() => setQuestion(null), [lang]);

  function noteSpeech(transcript: string, stable: boolean) {
    const spots = interpretUtterance(transcript, catalogueRef.current);
    setLiveSpots(spots);
    if (qtyTimer.current) window.clearTimeout(qtyTimer.current);
    const apply = () => {
      const { edits } = reconcileSpots(spots, shownRef.current.lines);
      for (const edit of edits) {
        const line = shownRef.current.lines.find((row) => row.item_id === edit.itemId);
        if (line) void changeQty(line.id, String(edit.qty));
      }
    };
    if (stable) apply();
    else qtyTimer.current = window.setTimeout(apply, 350);
  }

  function acceptTranscript(transcript: string, meta: PartialMeta) {
    if (!questionRef.current) noteSpeech(transcript, meta.final || meta.settled);
    if (meta.final && meta.weak && !committed.current) {
      setLiveSpots([]);
      failVoice("low", transcript);
      return;
    }
    const taken = takeClauses(transcript, applied.current, {
      flush: meta.final,
      settled: meta.settled,
      hold: Boolean(questionRef.current),
    });
    if (!taken) return;
    applied.current = taken.applied;
    committed.current = true;
    void submit(taken.say, true);
  }
  acceptRef.current = acceptTranscript;

  async function drain() {
    if (pipe.current.running) return;
    pipe.current.running = true;
    while (pipe.current.next) {
      const job = pipe.current.next;
      pipe.current.next = null;
      setTranscribing((count) => count + 1);
      try {
        const result = await api.transcribe(job.blob);
        const heard = result.text?.trim() ?? "";
        if (!heard) {
          if (job.final) failVoice("empty");
        } else {
          if (job.fresh) applied.current = "";
          acceptRef.current(heard, { final: job.final, settled: false, weak: false });
        }
      } catch (error) {
        if (job.final) {
          if (isNetworkError(error)) failVoice("network");
          else failVoice("stt");
        }
      } finally {
        setTranscribing((count) => Math.max(0, count - 1));
      }
    }
    pipe.current.running = false;
  }

  async function submit(raw: string, fromVoice = false) {
    const utterance = raw.trim();
    if (!utterance) return;
    if (busyRef.current) {
      queue.current.push({ text: utterance, voice: fromVoice });
      return;
    }
    busyRef.current = true;
    setBusy(true);
    setText("");
    const before = shownRef.current;
    if (!draft.online) {
      failVoice("network", utterance);
      busyRef.current = false;
      setBusy(false);
      return;
    }
    try {
      const context = (questionRef.current?.context as Record<string, unknown> | undefined) ?? null;
      const result = await api.say(utterance, context);
      onBill(result.bill);
      setFailure(null);
      const ambiguous = result.effects.find((effect) => effect.type === "ambiguous");
      onPending(ambiguous || null);
      setQuestion(result.clarify && !ambiguous ? result.clarify : null);
      if (result.effects.some((effect) => effect.type === "share")) shareWhatsApp(result.bill);
      const added = result.effects.filter((effect) => (effect.type === "added" || effect.type === "unknown") && effect.line_id);
      const updated = result.effects.filter((effect) => effect.type === "updated" && effect.line_id);
      const ids = added.map((effect) => effect.line_id).filter((id): id is number => typeof id === "number");
      const itemId = added.find((effect) => effect.item_id)?.item_id ?? null;
      markFresh(ids, itemId);
      if (fromVoice && (added.length || updated.length)) {
        const name = added[0]?.name || updated[0]?.name || "";
        const toastId = Date.now();
        showToast({
          id: toastId,
          text: added.length ? t.addedToast(name, added.length) : t.updatedToast(name),
          undo: async () => {
            let current = result.bill;
            for (const effect of [...added].reverse()) {
              if (effect.line_id) current = await api.removeLine(effect.line_id);
            }
            for (const effect of updated) {
              const prev = before.lines.find((line) => line.id === effect.line_id);
              if (prev && effect.line_id) current = await api.setRate(effect.line_id, { qty: prev.qty });
            }
            onBill(current);
            setToast((currentToast) => (currentToast?.id === toastId ? null : currentToast));
          },
        });
      }
      const spokenLine = (result.spoken || result.speech || "").trim();
      const spokenLang = isLang(result.speech_lang) ? result.speech_lang : lang;
      if (fromVoice) {
        if (spokenLine) {
          pendingSpeech.current = { text: spokenLine, lang: spokenLang };
          flushSpeech();
        }
      } else if (spokenLine) say(spokenLine, spokenLang);
    } catch (error) {
      if (isNetworkError(error)) failVoice("network", utterance);
      else onError(error instanceof Error ? error.message : t.didntGet);
    } finally {
      busyRef.current = false;
      setBusy(false);
      const next = queue.current.shift();
      if (next) void submit(next.text, next.voice);
    }
  }

  async function choose(itemId: number) {
    if (!pending) return;
    const candidate = (pending.candidates || []).find((row) => row.item_id === itemId);
    setBusy(true);
    try {
      await draft.commit(
        () =>
          api.choose({
            item_id: itemId,
            qty: pending.qty || "1",
            unit: pending.unit,
            heard: pending.heard || pending.name || "",
          }),
        (current) =>
          withItem(
            current,
            {
              id: itemId,
              slug: candidate?.slug || "",
              name: candidate?.name || pending.name || "",
              name_hi: candidate?.name_hi || "",
              aliases: [],
              unit: candidate?.unit || pending.unit || "piece",
              price: candidate?.price || "0.00",
              gst_rate: candidate?.gst_rate || "0",
              category: "other",
            },
            pending.qty || "1",
          ),
      );
      onPending(null);
      if (draft.online) say(t.sayAdded);
    } catch (error) {
      onError(error instanceof Error ? error.message : t.addFailed);
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    try {
      await draft.commit(
        () => api.removeLine(id),
        (current) => withoutLine(current, id),
      );
    } catch (error) {
      onError(error instanceof Error ? error.message : t.removeFailed);
    }
  }

  async function changeQty(id: number, qty: string) {
    if (Number(qty) <= 0) {
      await remove(id);
      return;
    }
    try {
      await draft.commit(
        () => api.setRate(id, { qty }),
        (current) => withQty(current, id, qty),
      );
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    }
  }

  async function changePrice(id: number, unitPrice: string) {
    try {
      await draft.commit(
        () => api.setRate(id, { unit_price: unitPrice }),
        (current) => withPrice(current, id, unitPrice),
      );
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    }
  }

  async function addCatalogueItem(item: CatalogueItem, qty = 1) {
    const before = new Set(shown.lines.map((line) => line.id));
    setBusy(true);
    try {
      await draft.commit(
        async () => {
          const next = await api.choose({ item_id: item.id, qty: String(qty), unit: null, heard: item.name });
          markFresh(
            next.lines.filter((line) => !before.has(line.id)).map((line) => line.id),
            item.id,
          );
          return next;
        },
        (current) => withItem(current, item, String(qty)),
      );
      setFailure(null);
    } catch (error) {
      onError(error instanceof Error ? error.message : t.addFailed);
    } finally {
      setBusy(false);
    }
  }

  async function saveAdjust(patch: Parameters<typeof api.setAdjustments>[0]) {
    try {
      await draft.commit(
        () => api.setAdjustments(patch),
        (current) => withAdjust(current, patch),
      );
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    }
  }

  async function lineDiscount(id: number, kind: string, value: string) {
    try {
      await draft.commit(
        () => api.setRate(id, { discount_kind: kind, discount_value: value }),
        (current) => withLineDiscount(current, id, kind, value),
      );
    } catch (error) {
      onError(error instanceof Error ? error.message : t.saveFailed);
    }
  }

  function shareWhatsApp(target: Bill) {
    if (target.ready && !target.customer.phone) {
      customerRef.current?.focusPhone();
      return;
    }
    onShare(target);
  }

  async function saveCustomer(next: Bill["customer"]) {
    await draft.commit(
      () => api.setCustomer(next),
      (current) => withCustomer(current, next),
    );
  }

  const working = busy || transcribing > 0;
  const status = working ? t.processing : voice.active ? t.listeningNow : t.tapToTalk;

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col gap-3 overflow-y-auto px-3 pb-28 pt-1 md:overflow-hidden md:px-6 md:pb-[84px] lg:px-8" data-testid="billing-screen">
      <p className="sr-only" data-testid="voice-status" aria-live="polite">
        {status}
      </p>
      {pending?.type === "ambiguous" ? (
        <div className="rounded-[24px] border border-marigold/50 bg-[#FFF8EC] p-3" data-testid="disambiguation">
          <p className="text-[12px] font-semibold uppercase tracking-[0.14em] text-[#C47E12]">{t.whichOne}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {(pending.candidates || []).map((candidate) => (
              <button
                key={candidate.item_id}
                type="button"
                disabled={busy}
                onClick={() => void choose(candidate.item_id)}
                className="min-h-11 rounded-full bg-white px-3 py-2 text-left shadow-sm ring-1 ring-ink/10"
              >
                <span className="block text-[14px] font-semibold leading-tight">{candidate.name}</span>
                <span className="block text-[12px] text-ink-soft">
                  {rupee(candidate.price, true)} · {candidate.unit}
                </span>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {question ? (
        <div className="flex items-start gap-3 rounded-[24px] bg-ink p-3 text-cream shadow-paper" data-testid="followup" role="status">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-marigold text-[15px] font-bold text-ink">?</span>
          <p className="text-[16px] font-medium leading-snug">{question.question}</p>
          <button type="button" onClick={() => setQuestion(null)} className="ml-auto h-8 w-8 shrink-0 rounded-full text-cream/70" aria-label={t.close}>
            ×
          </button>
        </div>
      ) : null}

      {failure ? (
        <FallbackPanel
          kind={failure.kind}
          heard={failure.heard}
          catalogue={catalogue}
          busy={busy || draft.syncing}
          onAdd={(item) => void addCatalogueItem(item)}
          onTryAgain={() => {
            setFailure(null);
            resetListen();
            voice.start();
          }}
          onCorrect={(utterance) => void submit(utterance)}
        />
      ) : null}

      <div className="grid w-full min-w-0 grid-cols-[minmax(0,1fr)] items-start gap-3 md:min-h-0 md:flex-1 md:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)] md:grid-rows-[auto_minmax(0,1fr)] md:items-stretch md:gap-4 md:overflow-hidden">
        <div className="flex min-w-0 max-w-full flex-col gap-3 md:col-start-1 md:row-start-1 md:min-h-0">
          <CustomerBar bill={shown} onSave={saveCustomer} onError={onError} bindFocus={(control) => { customerRef.current = control; }} />
          <BillingCatalogue items={catalogue} flashId={flashItem} onAdd={(item, qty) => void addCatalogueItem(item, qty)} onDragChange={setDragOver} />
        </div>
        <div className="flex min-w-0 max-w-full flex-col gap-3 md:col-start-2 md:row-span-2 md:row-start-1 md:min-h-0 md:overflow-hidden">
        <BillCard
          bill={shown}
          offline={!draft.online}
          dragOver={dragOver}
          flashLines={flashLines}
          spots={liveSpots}
          onRemove={remove}
          onQty={changeQty}
          onPrice={changePrice}
          onLineDiscount={lineDiscount}
          onNewBill={onNewBill}
          onBill={onBill}
          onError={onError}
        />
        </div>
        <div className="min-w-0 max-w-full md:col-start-1 md:row-start-2 md:min-h-0 md:overflow-y-auto">
        <BillDetails
          bill={shown}
          offline={!draft.online}
          payable={shown.payable_rupees}
          onAdjust={saveAdjust}
          typing={typing}
          text={text}
          busy={busy}
          onText={setText}
          onToggleTyping={() => setTyping((open) => !open)}
          onSubmit={() => void submit(text)}
        >
          <BillActions
            bill={shown}
            onSave={() => showToast({ id: Date.now(), text: draft.online ? t.savedBill : t.savedOnDevice })}
            onWhatsApp={() => shareWhatsApp(shown)}
            onShare={onShare}
          />
        </BillDetails>
        </div>
      </div>


      {toast ? (
        <div
          className="fixed bottom-24 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-full bg-ink px-4 py-2 text-[14px] text-white shadow-paper"
          data-testid="undo-toast"
          role="status"
        >
          <span>{toast.text}</span>
          {toast.undo ? (
            <button type="button" className="font-semibold text-marigold" onClick={() => void toast.undo?.()}>
              {t.undo}
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function BillCard({
  bill,
  offline,
  dragOver,
  flashLines,
  spots,
  onRemove,
  onQty,
  onPrice,
  onLineDiscount,
  onNewBill,
  onBill,
  onError,
}: {
  bill: Bill;
  offline: boolean;
  dragOver: boolean;
  flashLines: number[];
  spots: Spot[];
  onRemove: (id: number) => void;
  onQty: (id: number, qty: string) => void;
  onPrice: (id: number, price: string) => void;
  onLineDiscount: (id: number, kind: string, value: string) => void;
  onNewBill: () => void;
  onBill: (bill: Bill) => void;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const count = bill.lines.length;
  const blocked = bill.missing_rates > 0;
  const preview = reconcileSpots(spots, bill.lines);
  const extra = Math.round(preview.extras.reduce((sum, spot) => sum + spot.qty * Number(spot.price), 0));
  const payable = bill.payable_rupees + extra;
  return (
    <>
      <section
        className="flex min-w-0 max-w-full shrink-0 items-center justify-between gap-3 rounded-[28px] bg-white px-4 py-3 shadow-paper md:px-5"
        data-testid="bill-header"
      >
        <div className="flex min-w-0 items-center gap-2">
          <p className="text-[15px] font-semibold text-ink">Bill #{bill.id}</p>
          {offline ? (
            <p className="inline-block rounded-full bg-[#F8E3C0] px-3 py-1 text-[12px] font-semibold" data-testid="offline-badge">
              {t.offlineSaved}
            </p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={onNewBill}
          className="h-9 shrink-0 rounded-full border border-ink/10 px-3 text-[13px] font-semibold"
          data-testid="new-bill"
        >
          {t.newBillPlus}
        </button>
      </section>

      <section
        className={`flex min-w-0 max-w-full flex-col rounded-[28px] bg-white shadow-paper md:min-h-[140px] md:flex-1 md:overflow-hidden ${dragOver ? "ring-2 ring-marigold" : ""}`}
        data-drop="bill"
        data-testid="bill-items"
      >
        <div className="p-4 md:min-h-0 md:flex-1 md:overflow-y-auto md:p-5">
          {blocked ? <p className="mb-2 text-[12px] font-medium text-[#B3261E]">{t.unpricedNote(bill.missing_rates)}</p> : null}
      <div data-testid="bill-lines">
          {count === 0 && preview.extras.length === 0 ? (
            <div className={`rounded-2xl border border-dashed px-3 py-8 text-center ${dragOver ? "border-marigold bg-[#FFF8EC]" : "border-ink/15"}`}>
              <p className="text-[16px] font-semibold">{t.emptyBillTitle}</p>
              <p className="mt-1 text-[13px] text-ink-soft">{dragOver ? t.dropHere : t.emptyBillHint}</p>
            </div>
          ) : (
            <ul>
              {bill.lines.map((line) => {
                const edit = preview.edits.find((row) => row.itemId === line.item_id);
                return (
                  <BillLineRow
                    key={line.id}
                    line={line}
                    previewQty={edit?.qty}
                    fresh={flashLines.includes(line.id)}
                    onRemove={onRemove}
                    onQty={onQty}
                    onPrice={onPrice}
                    onLineDiscount={onLineDiscount}
                    onBill={onBill}
                    onError={onError}
                  />
                );
              })}
              {preview.extras.map((spot) => (
                <li key={spot.clauseId} className="bb-provisional border-b border-dashed border-ink/10 py-3" data-testid="provisional-line">
                  <div className="flex items-center gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-semibold leading-tight">{spot.name}</p>
                      <p className="text-[13px] text-ink-soft">
                        {spot.qty} {unitLabel(spot.unit)}
                      </p>
                    </div>
                    <p className="tabular shrink-0 text-[15px] font-medium">{rupee(spot.qty * Number(spot.price))}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {count > 0 ? (
            <div
              className={`mt-3 rounded-2xl border border-dashed px-3 py-3 text-center text-[13px] text-ink-soft ${
                dragOver ? "border-marigold bg-[#FFF8EC] text-ink" : "hidden border-ink/15 md:block"
              }`}
            >
              {t.dropHere}
            </div>
          ) : null}
        </div>
        </div>
        <div
          className="flex shrink-0 items-end justify-between gap-3 rounded-b-[28px] border-t border-ink/10 bg-white px-4 py-3 md:px-5"
          data-testid="bill-total"
        >
          <p className="pb-1 text-[11px] font-semibold tracking-[0.16em] text-ink-soft">{t.total}</p>
          <p
            key={`${bill.id}-${payable}`}
            className={`tabular text-[40px] font-medium leading-none tracking-tight md:text-[48px] ${payable > 0 ? "bb-pop" : ""}`}
            data-testid="payable"
          >
            <span className="mr-0.5 text-[22px] text-marigold md:text-[26px]">₹</span>
            {payable.toLocaleString("en-IN")}
          </p>
        </div>
      </section>
    </>
  );
}

function BillDetails({
  bill,
  offline,
  payable,
  onAdjust,
  typing,
  text,
  busy,
  onText,
  onToggleTyping,
  onSubmit,
  children,
}: {
  bill: Bill;
  offline: boolean;
  payable: number;
  onAdjust: (patch: Parameters<typeof api.setAdjustments>[0]) => Promise<void>;
  typing: boolean;
  text: string;
  busy: boolean;
  onText: (value: string) => void;
  onToggleTyping: () => void;
  onSubmit: () => void;
  children?: ReactNode;
}) {
  const { t } = useLang();
  const count = bill.lines.length;
  const blocked = bill.missing_rates > 0;
  return (
    <section
      className="min-w-0 max-w-full shrink-0 rounded-[28px] bg-white p-3 shadow-paper md:p-4"
      data-testid="bill-details"
    >
      {count > 0 ? (
        <div className="text-[13px] text-ink-soft">
          <div className="min-w-0 md:flex-1 [&>[data-testid=adjustments]]:mt-0 [&>[data-testid=adjustments]]:border-t-0 [&>[data-testid=adjustments]]:pt-0 md:[&>[data-testid=adjustments]]:grid md:[&>[data-testid=adjustments]]:grid-cols-2 md:[&>[data-testid=adjustments]]:items-end md:[&>[data-testid=adjustments]]:gap-x-3 md:[&>[data-testid=adjustments]]:gap-y-2 md:[&>[data-testid=adjustments]]:space-y-0">
            <Adjustments bill={bill} onSave={onAdjust} />
          </div>
          <div className="mt-3 flex items-start justify-between gap-4 border-t border-dashed border-ink/15 pt-3 md:mt-2 md:items-center md:pt-2">
            <div className="space-y-1 md:flex md:flex-wrap md:gap-x-4 md:gap-y-0.5 md:space-y-0">
              {offline ? <p>{t.taxWhenOnline}</p> : null}
              <Row label={t.subtotal} value={rupee(bill.subtotal, true)} />
              <Row label={t.discount} value={rupee(bill.discount_total, true)} />
              {bill.tax_split_applied === "igst" ? (
                <Row label={t.igst} value={rupee(bill.igst_total, true)} />
              ) : (
                <>
                  <Row label={t.cgst} value={rupee(bill.cgst_total, true)} />
                  <Row label={t.sgst} value={rupee(bill.sgst_total, true)} />
                </>
              )}
            </div>
            <div className="text-right md:flex md:items-baseline md:gap-2">
              <p className="whitespace-nowrap text-[12px]">{t.grandTotal}</p>
              <p className="text-[22px] font-semibold tabular text-ink md:text-[18px]">{rupee(payable)}</p>
            </div>
          </div>
        </div>
      ) : null}

      {blocked ? (
        <p className="mt-3 rounded-2xl bg-[#FCE8E6] px-3 py-2 text-[13px] font-medium text-[#8C1D18]" data-testid="blocked-reason">
          {t.blockedReason(bill.missing_names.join(", "))}
        </p>
      ) : null}

      <div className="md:mt-2 md:flex md:items-center md:gap-3 md:border-t md:border-dashed md:border-ink/15 md:pt-2">
      <button type="button" onClick={onToggleTyping} className="mt-2 shrink-0 md:mt-1 text-[13px] font-medium text-ink-soft underline decoration-ink/20 underline-offset-4" data-testid="type-toggle">
        {typing ? t.hideTyping : t.typeInstead}
      </button>
      {typing ? (
        <form
          className="mt-2 flex items-center gap-2 rounded-full bg-[#F6F1E8] p-1.5 md:min-w-0 md:flex-1"
          onSubmit={(event) => {
            event.preventDefault();
            onSubmit();
          }}
        >
          <input
            autoFocus
            value={text}
            onChange={(event) => onText(event.target.value)}
            placeholder={t.placeholder}
            aria-label={t.placeholder}
            className="h-11 min-w-0 flex-1 bg-transparent px-3 text-[16px] outline-none"
            data-testid="utterance"
          />
          <button type="submit" className="grid h-11 w-11 place-items-center rounded-full bg-ink text-white" aria-label={t.send} disabled={busy}>
            <SendIcon />
          </button>
        </form>
      ) : null}
      {children ? <div className="mt-3 border-t border-dashed border-ink/15 pt-3 md:mt-0 md:min-w-0 md:flex-1 md:border-t-0 md:pt-0">{children}</div> : null}
      </div>
    </section>
  );
}

function BillActions({
  bill,
  onSave,
  onWhatsApp,
  onShare,
}: {
  bill: Bill;
  onSave: () => void;
  onWhatsApp: () => void;
  onShare: (bill: Bill) => void;
}) {
  const { t } = useLang();
  const count = bill.lines.length;
  const blocked = bill.missing_rates > 0;
  const off = blocked || count === 0;
  const secondary =
    "flex h-12 items-center justify-center gap-1.5 rounded-2xl border border-ink/10 bg-[#F6F1E8] px-3 text-[14px] font-semibold text-ink transition hover:bg-[#EFE7D8] disabled:opacity-40 disabled:hover:bg-[#F6F1E8]";
  return (
    <section
      className="min-w-0 max-w-full"
      data-testid="bill-actions"
      aria-label={t.saveBill}
    >
      <div className="grid grid-cols-3 gap-2 md:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))]">
        <button
          type="button"
          onClick={onSave}
          className="col-span-3 flex h-12 items-center justify-center gap-2 rounded-2xl bg-ink text-[15px] font-semibold text-white transition hover:bg-ink/90 md:col-span-1"
          data-testid="save-bill"
        >
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M5 12.5l4.5 4.5L19 7.5" />
          </svg>
          {t.saveBill}
        </button>
        <button
          type="button"
          onClick={() => window.print()}
          disabled={off}
          className={secondary}
          data-testid="print-bill"
        >
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M7 9V4h10v5M7 17H5a1 1 0 0 1-1-1v-5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v5a1 1 0 0 1-1 1h-2" />
            <rect x="7" y="14" width="10" height="6" rx="1" />
          </svg>
          {t.print}
        </button>
        <button type="button" disabled={off} onClick={() => onShare(bill)} className={secondary}>
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="4" y="4" width="6" height="6" rx="1" />
            <rect x="14" y="4" width="6" height="6" rx="1" />
            <rect x="4" y="14" width="6" height="6" rx="1" />
            <path d="M14 14h3v3h-3zM20 14v.01M14 20h.01M17 20h3v-3" />
          </svg>
          {t.upiQr}
        </button>
        <button
          type="button"
          disabled={off}
          onClick={onWhatsApp}
          className="flex h-12 items-center justify-center gap-1.5 rounded-2xl border border-[#1FA855]/25 bg-[#E8F7EE] px-3 text-[14px] font-semibold text-[#0E6B4E] transition hover:bg-[#DCF2E5] disabled:opacity-40 disabled:hover:bg-[#E8F7EE]"
        >
          <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="currentColor" aria-hidden="true">
            <path d="M12 2.5a9.4 9.4 0 0 0-8.1 14.2L2.6 21.4l4.8-1.3A9.4 9.4 0 1 0 12 2.5zm0 17.2a7.8 7.8 0 0 1-4-1.1l-.3-.2-2.8.7.8-2.7-.2-.3A7.8 7.8 0 1 1 12 19.7zm4.3-5.8c-.2-.1-1.4-.7-1.6-.8s-.4-.1-.5.1-.6.8-.8 1-.3.2-.5.1a6.4 6.4 0 0 1-3.2-2.8c-.2-.4.2-.4.6-1.2.1-.1 0-.3 0-.4l-.7-1.8c-.2-.4-.4-.4-.5-.4h-.5a.9.9 0 0 0-.7.3 2.8 2.8 0 0 0-.9 2.1 4.9 4.9 0 0 0 1 2.6 11.2 11.2 0 0 0 4.3 3.8c1.6.7 2.2.7 3 .6a2.6 2.6 0 0 0 1.7-1.2 2.1 2.1 0 0 0 .1-1.2c0-.1-.2-.2-.4-.3z" />
          </svg>
          WhatsApp
        </button>
      </div>
    </section>
  );
}

function BillLineRow({
  line,
  previewQty,
  fresh,
  onRemove,
  onQty,
  onPrice,
  onLineDiscount,
  onBill,
  onError,
}: {
  line: Line;
  previewQty?: number;
  fresh: boolean;
  onRemove: (id: number) => void;
  onQty: (id: number, qty: string) => void;
  onPrice: (id: number, price: string) => void;
  onLineDiscount: (id: number, kind: string, value: string) => void;
  onBill: (bill: Bill) => void;
  onError: (message: string) => void;
}) {
  const { t } = useLang();
  const [rate, setRate] = useState("");
  const [discountOpen, setDiscountOpen] = useState(lineHasDiscount(line));
  const [gst, setGst] = useState(line.gst_rate || "5");
  const [save, setSave] = useState(true);
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editingPrice, setEditingPrice] = useState(false);
  const [price, setPrice] = useState(line.unit_price);
  const valid = /^\d+(\.\d{1,2})?$/.test(rate.trim()) && Number(rate) > 0;
  const priceValid = /^\d+(\.\d{1,2})?$/.test(price.trim()) && Number(price) > 0;

  useEffect(() => {
    if (lineHasDiscount(line)) setDiscountOpen(true);
  }, [line.discount_kind, line.discount_value]);

  function nudge(direction: number) {
    const next = Math.round((Number(line.qty) + direction) * 1000) / 1000;
    void onQty(line.id, String(next));
  }

  function commitPrice() {
    setEditingPrice(false);
    if (!priceValid || price.trim() === line.unit_price) return;
    void onPrice(line.id, price.trim());
  }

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
      className={`border-b border-dashed border-ink/10 py-3 last:border-0 ${line.needs_rate ? "rounded-2xl border-l-4 border-l-[#D93025] bg-[#FEF4F3] px-2" : ""} ${fresh ? "bb-row-in bb-line-flash" : ""} ${previewQty != null ? "bb-provisional" : ""}`}
      data-testid={line.needs_rate ? "line-needs-rate" : "bill-line"}
    >
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold leading-tight">{line.name}</p>
          <p className="text-[13px] text-ink-soft">
            {previewQty ?? qtyText(line.qty)} {unitLabel(line.unit)}
          </p>
        </div>
        <p className={`tabular shrink-0 text-[15px] font-medium ${line.needs_rate ? "text-[#B3261E]" : ""}`}>
          {line.gross ? rupee(line.gross) : t.notPriced}
        </p>
        <div className="flex h-10 items-center rounded-full border border-ink/10">
          <button type="button" className="h-10 w-8 text-[16px]" aria-label={`${t.decrease} ${line.name}`} data-testid="qty-dec" onClick={() => nudge(-1)}>
            −
          </button>
          <span className="min-w-4 text-center text-[14px] font-semibold tabular">{previewQty ?? qtyText(line.qty)}</span>
          <button type="button" className="h-10 w-8 text-[16px]" aria-label={`${t.increase} ${line.name}`} data-testid="qty-inc" onClick={() => nudge(1)}>
            +
          </button>
        </div>
        <button
          type="button"
          className="grid h-10 w-10 shrink-0 place-items-center rounded-xl text-[#D24B4B]"
          aria-label={`${t.remove} ${line.name}`}
          onClick={() => onRemove(line.id)}
        >
          <TrashIcon className="h-5 w-5" />
        </button>
      </div>
      {line.needs_rate ? (
        <div className="mt-2">
          <div className="flex flex-wrap items-center gap-2">
            <input
              inputMode="decimal"
              value={rate}
              onChange={(event) => setRate(event.target.value)}
              onBlur={() => setTouched(true)}
              onKeyDown={(event) => {
                if (event.key === "Enter") void commit();
              }}
              placeholder={t.ratePlaceholder}
              aria-label={t.ratePlaceholder}
              data-testid="rate-input"
              className="h-10 w-28 rounded-xl border-2 border-[#D93025] bg-white px-3 text-[15px] tabular outline-none"
            />
            <select value={gst} onChange={(event) => setGst(event.target.value)} aria-label="GST" className="h-10 rounded-xl border border-ink/15 bg-white px-2 text-[14px]">
              {["0", "5", "12", "18"].map((value) => (
                <option key={value} value={value}>
                  GST {value}%
                </option>
              ))}
            </select>
            <button type="button" onClick={() => void commit()} disabled={saving} className="h-10 rounded-full bg-ink px-4 text-[14px] font-semibold text-white disabled:opacity-50">
              {t.setRate}
            </button>
          </div>
          <p className="mt-1.5 text-[12px] font-semibold text-[#B3261E]">{touched && rate.trim() && !valid ? t.rateInvalid : t.rateRequired}</p>
          <label className="mt-1.5 flex items-center gap-2 text-[13px] text-ink-soft">
            <input type="checkbox" checked={save} onChange={(event) => setSave(event.target.checked)} className="h-4 w-4 accent-[#1F2A4D]" />
            {t.saveToCatalogue}
          </label>
        </div>
      ) : (
        <p className="mt-1 text-[13px] text-ink-soft">
          {editingPrice ? (
            <input
              autoFocus
              inputMode="decimal"
              value={price}
              aria-label={`${t.editPrice} ${line.name}`}
              data-testid="edit-price"
              onChange={(event) => setPrice(event.target.value)}
              onBlur={commitPrice}
              onKeyDown={(event) => {
                if (event.key === "Enter") commitPrice();
              }}
              className="h-8 w-20 rounded-lg border border-ink/20 bg-white px-2 text-[16px] tabular text-ink outline-none"
            />
          ) : (
            <button
              type="button"
              className="underline decoration-dotted underline-offset-2"
              onClick={() => {
                setPrice(line.unit_price);
                setEditingPrice(true);
              }}
            >
              {rupee(line.unit_price, true)}
            </button>
          )}
          {" · "}
          <button type="button" className="underline decoration-dotted underline-offset-2" aria-expanded={discountOpen} aria-label={t.lineDiscount} onClick={() => setDiscountOpen((open) => !open)}>
            GST {line.gst_rate}%
          </button>
          {discountOpen ? <LineDiscount line={line} onLineDiscount={onLineDiscount} /> : null}
        </p>
      )}
    </li>
  );
}

function lineHasDiscount(line: Line) {
  return line.discount_kind === "percent" && !!line.discount_value && line.discount_value !== "0";
}

function qtyText(qty: string) {
  const amount = Number(qty);
  if (!Number.isFinite(amount)) return qty;
  return String(Math.round(amount * 1000) / 1000);
}

function LineDiscount({ line, onLineDiscount }: { line: Line; onLineDiscount: (id: number, kind: string, value: string) => void }) {
  const { t } = useLang();
  const [value, setValue] = useState(line.discount_kind === "percent" ? line.discount_value : "");
  const [pending, setPending] = useState<string | null>(null);
  useEffect(() => {
    setValue(line.discount_kind === "percent" ? line.discount_value : "");
    setPending(null);
  }, [line.discount_kind, line.discount_value]);
  const commit = (trimmed: string) => onLineDiscount(line.id, trimmed ? "percent" : "", trimmed || "0");
  return (
    <label className="ml-2 inline-flex items-center gap-1 align-middle">
      <span className="sr-only">{t.lineDiscount}</span>
      <input
        inputMode="decimal"
        value={value}
        placeholder="%"
        aria-label={`${t.lineDiscount} ${line.name}`}
        onChange={(event) => {
          setValue(event.target.value);
          setPending(null);
        }}
        onBlur={() => {
          if (pending) return;
          const trimmed = clampDiscount("percent", value, 0);
          if (trimmed !== value.trim()) setValue(trimmed);
          const current = line.discount_kind === "percent" ? line.discount_value : "";
          if (trimmed === current) return;
          if (trimmed && isBigDiscount("percent", trimmed, 0)) {
            setPending(trimmed);
            return;
          }
          commit(trimmed);
        }}
        className="h-8 w-14 rounded-lg border border-ink/15 bg-white px-2 text-[16px] tabular text-ink outline-none"
      />
      {pending ? (
        <DiscountConfirm
          kind="percent"
          value={pending}
          onApply={() => {
            commit(pending);
            setPending(null);
          }}
          onCancel={() => {
            setPending(null);
            setValue(line.discount_kind === "percent" ? line.discount_value : "");
          }}
        />
      ) : null}
    </label>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-6">
      <span>{label}</span>
      <span className="tabular text-ink">{value}</span>
    </div>
  );
}
