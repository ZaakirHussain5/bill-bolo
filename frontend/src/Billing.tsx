import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { MicIcon, SendIcon } from "./icons";
import { rupee, speakHindi, unitLabel } from "./speech";
import type { AppConfig, Bill, Effect } from "./types";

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
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [preview, setPreview] = useState("");
  const latch = useRef(false);
  const downAt = useRef(0);
  const recRef = useRef<{ stop: () => void } | null>(null);
  const mediaRef = useRef<MediaRecorder | null>(null);

  useEffect(() => {
    window.speechSynthesis?.getVoices();
  }, []);

  async function submit(raw: string) {
    const utterance = raw.trim();
    if (!utterance || busy) return;
    setBusy(true);
    setText("");
    setPreview("");
    try {
      const result = await api.say(utterance);
      onBill(result.bill);
      const ambiguous = result.effects.find((effect) => effect.type === "ambiguous");
      const unknown = result.effects.find((effect) => effect.type === "unknown");
      onPending(ambiguous || unknown || null);
      if (result.effects.some((effect) => effect.type === "share")) onShare(result.bill);
      if (result.speech) speakHindi(result.speech);
    } catch (error) {
      onError(error instanceof Error ? error.message : "Samajh nahi aaya");
    } finally {
      setBusy(false);
    }
  }

  function stopListen() {
    latch.current = false;
    recRef.current?.stop();
    recRef.current = null;
    if (mediaRef.current && mediaRef.current.state !== "inactive") mediaRef.current.stop();
    setListening(false);
  }

  async function startListen() {
    onError("");
    if (config.stt_provider === "browser") {
      const w = window as unknown as {
        SpeechRecognition?: new () => SpeechRec;
        webkitSpeechRecognition?: new () => SpeechRec;
      };
      const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
      if (!Ctor) {
        onError("Is browser mein mic nahi chalta. Neeche likh ke bhej do.");
        return;
      }
      const rec = new Ctor();
      rec.lang = "hi-IN";
      rec.continuous = true;
      rec.interimResults = true;
      let finalText = "";
      rec.onresult = (event) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i][0].transcript;
          if (event.results[i].isFinal) finalText += `${piece} `;
          else interim = piece;
        }
        setPreview((finalText + interim).trim());
      };
      rec.onerror = () => {
        if (!finalText.trim()) onError("Mic nahi chala. Type kar sakte ho.");
      };
      rec.onend = () => {
        setListening(false);
        recRef.current = null;
        const heard = (finalText || preview).trim();
        if (heard) void submit(heard);
      };
      recRef.current = rec;
      setListening(true);
      rec.start();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        setListening(false);
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        void api
          .transcribe(blob)
          .then((result) => {
            if (result.text) void submit(result.text);
            else onError("Kuch suna nahi. Dobara boliye.");
          })
          .catch((error: unknown) => onError(error instanceof Error ? error.message : "STT fail"));
      };
      mediaRef.current = recorder;
      setListening(true);
      recorder.start();
    } catch {
      onError("Mic ki ijazat nahi mili. Likh ke bhej do.");
    }
  }

  function onPointerDown(event: React.PointerEvent<HTMLButtonElement>) {
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    if (listening && latch.current) {
      stopListen();
      return;
    }
    downAt.current = Date.now();
    void startListen();
  }

  function onPointerUp() {
    if (!listening) return;
    if (Date.now() - downAt.current < 280) {
      latch.current = true;
      return;
    }
    stopListen();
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
      speakHindi("Jod diya");
    } catch (error) {
      onError(error instanceof Error ? error.message : "Add nahi hua");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: number) {
    try {
      onBill(await api.removeLine(id));
    } catch (error) {
      onError(error instanceof Error ? error.message : "Hata nahi");
    }
  }

  const count = bill.lines.length;
  const mode =
    config.llm_provider === "rules"
      ? config.stt_provider === "browser"
        ? "Rules · browser voice"
        : `Rules · ${config.stt_provider}`
      : `${config.llm_provider} · ${config.stt_provider}`;

  return (
    <>
      <div className="px-4 pb-1 pt-1">
        <p className="text-[11px] font-semibold tracking-[0.18em] text-ink-soft">KUL</p>
        <div className="flex items-end justify-between">
          <p className="tabular text-[52px] font-medium leading-none tracking-tight" data-testid="payable">
            <span className="mr-1 text-[28px] text-marigold">₹</span>
            {bill.payable_rupees.toLocaleString("en-IN")}
          </p>
          <p className="pb-1 text-right text-[13px] text-ink-soft">
            Bill #{bill.id}
            <br />
            {count === 0 ? "Khali bill" : count === 1 ? "1 cheez" : `${count} cheezein`}
          </p>
        </div>
        <p className="text-[12px] text-ink-soft">{mode}</p>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-3">
        <div className="rounded-[28px] bg-white px-4 py-4 shadow-paper" data-testid="bill-lines">
          {count === 0 ? (
            <div className="px-1 py-6 text-center">
              <p className="text-[13px] font-semibold uppercase tracking-[0.16em] text-marigold">Boliye</p>
              <p className="mt-2 text-[20px] font-medium leading-snug">
                “do kilo atta, ek Parle-G, teen Amul doodh”
              </p>
              <p className="mt-3 text-[14px] text-ink-soft">Hindi, English ya Hinglish. Galat ho to “nahi, do doodh” bol dena.</p>
            </div>
          ) : (
            <>
              <ul className="space-y-3">
                {bill.lines.map((line) => (
                  <li key={line.id} className="border-b border-dashed border-ink/10 pb-3 last:border-0">
                    <div className="flex items-start gap-3">
                      <div className="grid h-11 min-w-11 place-items-center rounded-2xl bg-[#FFF4E2] px-2 text-[15px] font-semibold tabular">
                        {line.qty}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-start justify-between gap-2">
                          <p className="font-semibold leading-tight">
                            {line.name}
                            {line.name_hi ? (
                              <span className="mt-0.5 block text-[13px] font-normal text-ink-soft">{line.name_hi}</span>
                            ) : null}
                          </p>
                          <p className="tabular shrink-0 font-medium">{rupee(line.gross)}</p>
                        </div>
                        <p className="text-[13px] text-ink-soft">
                          {unitLabel(line.unit)} · {rupee(line.unit_price, true)} · GST {line.gst_rate}%
                        </p>
                        {line.heard ? <p className="text-[12px] italic text-[#9A6B2F]">suna · {line.heard}</p> : null}
                      </div>
                      <button
                        type="button"
                        className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-[20px] text-ink-soft"
                        aria-label={`Hatao ${line.name}`}
                        onClick={() => void remove(line.id)}
                      >
                        ×
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              {!pending ? <div className="mt-2 space-y-1 border-t border-dashed border-ink/15 pt-3 text-[13px] text-ink-soft">
                <Row label="Taxable" value={rupee(bill.taxable_total, true)} />
                {bill.breakup.map((row) => (
                  <Row
                    key={row.rate}
                    label={`GST ${row.rate}% · CGST / SGST`}
                    value={`${rupee(row.cgst, true)} / ${rupee(row.sgst, true)}`}
                  />
                ))}
                <Row label="Round off" value={rupee(bill.round_off, true)} />
              </div> : null}
            </>
          )}
        </div>
      </div>

      {pending?.type === "ambiguous" ? (
        <div className="px-4 pb-2" data-testid="disambiguation">
          <div className="rounded-[24px] border border-marigold/60 bg-[#FFF8EC] p-3">
            <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-[#C47E12]">Kaunsa wala?</p>
            <p className="mt-1 text-[15px] font-medium">“{pending.heard || pending.name}”</p>
            <div className="mt-3 flex flex-wrap gap-2">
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
                    {rupee(candidate.price, true)} · {candidate.unit} · GST {candidate.gst_rate}%
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      {pending?.type === "unknown" ? (
        <UnknownCard
          pending={pending}
          busy={busy}
          onDone={(next) => {
            onBill(next);
            onPending(null);
            speakHindi("Catalogue mein jod diya");
          }}
          onError={onError}
          onBusy={setBusy}
        />
      ) : null}

      <div className="px-4 pb-2 pt-1">
        <form
          className="flex items-center gap-2 rounded-full bg-white p-1.5 shadow-paper"
          onSubmit={(event) => {
            event.preventDefault();
            void submit(text);
          }}
        >
          <input
            value={listening ? preview || text : text}
            onChange={(event) => setText(event.target.value)}
            placeholder="bol ke ya likh ke"
            aria-label="bol ke ya likh ke"
            className="h-11 min-w-0 flex-1 bg-transparent px-3 text-[16px] outline-none placeholder:text-ink-soft/70"
            data-testid="utterance"
          />
          <button
            type="submit"
            className="grid h-11 w-11 place-items-center rounded-full bg-ink text-cream"
            aria-label="Bhejo"
            disabled={busy}
          >
            <SendIcon />
          </button>
        </form>
        <div className="mt-3 flex flex-col items-center">
          <button
            type="button"
            className={`grid h-[76px] w-[76px] place-items-center rounded-full text-ink touch-none ${
              listening ? "bg-ink text-marigold shadow-paper" : "bg-marigold shadow-mic"
            }`}
            aria-label={listening ? "Ruko" : "Boliye"}
            aria-pressed={listening}
            data-testid="mic"
            onPointerDown={onPointerDown}
            onPointerUp={onPointerUp}
            onPointerCancel={stopListen}
          >
            <MicIcon className="h-8 w-8" />
          </button>
          <p className="mt-2 text-[12px] font-medium text-ink-soft">
            {listening ? "Sun raha hoon…" : "Daba ke boliye"}
          </p>
        </div>
      </div>
    </>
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

function UnknownCard({
  pending,
  busy,
  onDone,
  onError,
  onBusy,
}: {
  pending: Effect;
  busy: boolean;
  onDone: (bill: Bill) => void;
  onError: (message: string) => void;
  onBusy: (value: boolean) => void;
}) {
  const [price, setPrice] = useState("");
  const [gst, setGst] = useState("5");
  const [unit, setUnit] = useState(pending.unit === "g" ? "kg" : pending.unit || "piece");

  async function save() {
    onBusy(true);
    try {
      const bill = await api.addNew({
        name: pending.name || "Nayi cheez",
        name_hi: "",
        aliases: [pending.name || ""],
        unit: unit === "dozen" ? "piece" : unit,
        price,
        gst_rate: gst,
        category: "other",
        qty: pending.qty || "1",
        heard: pending.heard || pending.name || "",
      });
      onDone(bill);
    } catch (error) {
      onError(error instanceof Error ? error.message : "Save nahi hua");
    } finally {
      onBusy(false);
    }
  }

  return (
    <div className="px-4 pb-2">
      <div className="rounded-[24px] bg-white p-3 shadow-paper">
        <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">Catalogue mein nahi</p>
        <p className="mt-1 font-semibold">{pending.heard || pending.name}</p>
        <label className="mt-3 block text-[13px] text-ink-soft">
          Daam (GST included)
          <input
            inputMode="decimal"
            value={price}
            onChange={(event) => setPrice(event.target.value)}
            className="mt-1 h-12 w-full rounded-2xl bg-cream px-3 text-[16px] outline-none"
            placeholder="45"
          />
        </label>
        <div className="mt-2 flex flex-wrap gap-2">
          {["0", "5", "12", "18"].map((rate) => (
            <Chip key={rate} active={gst === rate} onClick={() => setGst(rate)}>
              GST {rate}%
            </Chip>
          ))}
        </div>
        <div className="mt-2 flex flex-wrap gap-2">
          {[
            ["kg", "kg"],
            ["l", "litre"],
            ["packet", "packet"],
            ["piece", "piece"],
          ].map(([value, label]) => (
            <Chip key={value} active={unit === value} onClick={() => setUnit(value)}>
              {label}
            </Chip>
          ))}
        </div>
        <button
          type="button"
          disabled={busy || !price}
          onClick={() => void save()}
          className="mt-3 h-12 w-full rounded-full bg-marigold font-semibold text-ink disabled:opacity-50"
        >
          Catalogue mein jodo
        </button>
      </div>
    </div>
  );
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`h-10 rounded-full px-3 text-[14px] font-medium ${active ? "bg-ink text-cream" : "bg-cream text-ink"}`}
    >
      {children}
    </button>
  );
}

type SpeechRec = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
};
