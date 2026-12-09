import { useCallback, useEffect, useRef, useState } from "react";

/** Silence after speech that ends one utterance. Tune here. */
export const SILENCE_MS = 1700;
/** Server STT voice activity detection (WebAudio RMS). Tune here. */
export const SERVER_SILENCE_MS = 1300; // pause that ends an utterance
const MIN_LEVEL = 0.012; // absolute floor for "speech" (0..1 RMS)
const NOISE_FACTOR = 3; // speech must be this many times above the learned room noise
const ONSET_MS = 120; // voiced time needed to count as speech (ignores clicks)
const MIN_SPEECH_MS = 350; // shorter segments are dropped, never uploaded
const MAX_UTTERANCE_MS = 20_000; // hard cap per clip (Vercel body limit, provider limits)
const IDLE_RESET_MS = 3_000; // restart the idle recorder so clips do not carry long silence

function pickMime(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  for (const type of ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"]) {
    if (MediaRecorder.isTypeSupported?.(type)) return type;
  }
  return undefined;
}

export type VoiceState = "idle" | "listening" | "hearing" | "muted";

type SpeechRec = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string; confidence?: number } }> }) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
};

type Options = {
  mode: "browser" | "server";
  locale: string;
  onUtterance: (text: string) => void;
  onAudio: (blob: Blob) => void;
  onError: (reason: "unsupported" | "denied" | "failed") => void;
  /** A final result the browser itself marked as a weak match. */
  onLowConfidence?: (text: string) => void;
  /** The speaker paused, and nothing usable came back. */
  onEmpty?: () => void;
};

/**
 * Hands-free listening. Speech is buffered silently (never shown) and handed
 * over once the speaker pauses for SILENCE_MS. Listening resumes afterwards.
 */
const LOW_CONFIDENCE = 0.45;

export function useVoice({ mode, locale, onUtterance, onAudio, onError, onLowConfidence, onEmpty }: Options) {
  const [state, setState] = useState<VoiceState>("idle");
  const active = useRef(false);
  const muted = useRef(false);
  const recRef = useRef<SpeechRec | null>(null);
  const timer = useRef<number | null>(null);
  const buffer = useRef({ final: "", interim: "" });
  const media = useRef<{ stream: MediaStream; ctx: AudioContext; raf: number; recorder: MediaRecorder | null } | null>(null);
  const handlers = useRef({ onUtterance, onAudio, onError, onLowConfidence, onEmpty });
  handlers.current = { onUtterance, onAudio, onError, onLowConfidence, onEmpty };
  const confidence = useRef<number[]>([]);
  const heardSpeech = useRef(false);
  const serverHooks = useRef<{ pause: () => void; resume: () => void } | null>(null);
  const localeRef = useRef(locale);
  localeRef.current = locale;

  const clearTimer = () => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
  };

  const startBrowser = useCallback(() => {
    const w = window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      active.current = false;
      setState("idle");
      handlers.current.onError("unsupported");
      return;
    }
    const rec = new Ctor();
    rec.lang = localeRef.current;
    rec.continuous = true;
    rec.interimResults = true;
    buffer.current = { final: "", interim: "" };
    confidence.current = [];
    rec.onresult = (event) => {
      if (muted.current) return;
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const piece = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          buffer.current.final += `${piece} `;
          const score = event.results[i][0].confidence;
          // Chrome often reports 0. That is "unknown", not a weak match.
          if (typeof score === "number" && score > 0) confidence.current.push(score);
        } else interim += piece;
      }
      buffer.current.interim = interim;
      if ((buffer.current.final + interim).trim()) {
        heardSpeech.current = true;
        setState("hearing");
        clearTimer();
        // A pause ends the utterance: stop, flush in onend, then resume.
        timer.current = window.setTimeout(() => rec.stop(), SILENCE_MS);
      }
    };
    rec.onerror = (event) => {
      if (event?.error === "not-allowed" || event?.error === "service-not-allowed") {
        active.current = false;
        handlers.current.onError("denied");
      }
    };
    rec.onend = () => {
      clearTimer();
      const text = `${buffer.current.final} ${buffer.current.interim}`.trim();
      const scores = confidence.current;
      const weak = scores.length > 0 && scores.reduce((sum, score) => sum + score, 0) / scores.length < LOW_CONFIDENCE;
      const spoke = heardSpeech.current;
      buffer.current = { final: "", interim: "" };
      confidence.current = [];
      heardSpeech.current = false;
      recRef.current = null;
      if (!muted.current) {
        if (text && weak && handlers.current.onLowConfidence) handlers.current.onLowConfidence(text);
        else if (text) handlers.current.onUtterance(text);
        else if (spoke) handlers.current.onEmpty?.();
      }
      if (active.current && !muted.current) {
        setState("listening");
        window.setTimeout(() => {
          if (active.current && !muted.current && !recRef.current) startBrowser();
        }, 120);
      } else if (!active.current) {
        setState("idle");
      }
    };
    recRef.current = rec;
    try {
      rec.start();
      setState("listening");
    } catch {
      handlers.current.onError("failed");
    }
  }, []);

  const startServer = useCallback(async () => {
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      active.current = false;
      setState("idle");
      handlers.current.onError("unsupported");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      const ctx = new AudioContext();
      if (ctx.state === "suspended") await ctx.resume();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Float32Array(analyser.fftSize);
      const mimeType = pickMime();

      // One recorder per utterance. A clip is uploaded only when it held real speech
      // and the app was not talking (muted) at any point during it.
      let seg = { startedAt: 0, speechMs: 0, discard: false };
      let speaking = false;
      let voicedMs = 0;
      let lastVoice = 0;
      let noise = 0.01;
      let last = performance.now();

      const begin = () => {
        if (!media.current || !active.current) return;
        const recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 32000 });
        const chunks: Blob[] = [];
        const meta = { startedAt: performance.now(), speechMs: 0, discard: false };
        seg = meta;
        recorder.ondataavailable = (event) => {
          if (event.data.size) chunks.push(event.data);
        };
        recorder.onstop = () => {
          const blob = new Blob(chunks, { type: recorder.mimeType || mimeType || "audio/webm" });
          if (!meta.discard && meta.speechMs >= MIN_SPEECH_MS && blob.size > 1500) handlers.current.onAudio(blob);
          if (active.current && media.current && !muted.current) begin();
          else if (media.current) media.current.recorder = null;
        };
        media.current.recorder = recorder;
        recorder.start(250);
      };
      const finish = (discard: boolean) => {
        seg.discard = seg.discard || discard;
        speaking = false;
        voicedMs = 0;
        const recorder = media.current?.recorder;
        if (recorder && recorder.state !== "inactive") recorder.stop();
      };

      const tick = () => {
        const m = media.current;
        if (!m) return;
        const now = performance.now();
        const dt = Math.min(100, now - last);
        last = now;
        analyser.getFloatTimeDomainData(data);
        let sum = 0;
        for (const v of data) sum += v * v;
        const rms = Math.sqrt(sum / data.length);
        if (muted.current) {
          seg.discard = true;
        } else {
          const threshold = Math.max(MIN_LEVEL, noise * NOISE_FACTOR);
          const loud = rms > threshold;
          if (!speaking) {
            // Learn the room's noise floor only while nobody is talking.
            if (!loud) noise = noise * 0.97 + rms * 0.03;
            voicedMs = loud ? voicedMs + dt : Math.max(0, voicedMs - dt);
            if (voicedMs >= ONSET_MS) {
              speaking = true;
              lastVoice = now;
              setState("hearing");
            } else if (m.recorder && now - seg.startedAt > IDLE_RESET_MS) {
              finish(true);
            }
          } else {
            if (loud) {
              lastVoice = now;
              seg.speechMs += dt;
            }
            if (now - lastVoice > SERVER_SILENCE_MS || now - seg.startedAt > MAX_UTTERANCE_MS) {
              setState("listening");
              finish(false);
            }
          }
        }
        m.raf = requestAnimationFrame(tick);
      };
      media.current = { stream, ctx, raf: 0, recorder: null };
      begin();
      setState("listening");
      media.current.raf = requestAnimationFrame(tick);
      serverHooks.current = {
        pause: () => finish(true),
        resume: () => {
          if (media.current && !media.current.recorder) begin();
          setState("listening");
        },
      };
    } catch {
      active.current = false;
      setState("idle");
      handlers.current.onError("denied");
    }
  }, []);

  const stopAll = useCallback(() => {
    clearTimer();
    if (recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      rec.abort();
    }
    if (media.current) {
      const m = media.current;
      media.current = null;
      cancelAnimationFrame(m.raf);
      if (m.recorder) {
        m.recorder.onstop = null;
        if (m.recorder.state !== "inactive") m.recorder.stop();
      }
      serverHooks.current = null;
      m.stream.getTracks().forEach((track) => track.stop());
      void m.ctx.close();
    }
    buffer.current = { final: "", interim: "" };
  }, []);

  const start = useCallback(() => {
    if (active.current) return;
    active.current = true;
    muted.current = false;
    if (mode === "browser") startBrowser();
    else void startServer();
  }, [mode, startBrowser, startServer]);

  const stop = useCallback(() => {
    active.current = false;
    stopAll();
    setState("idle");
  }, [stopAll]);

  /** Mute while the app talks, so it does not hear itself. */
  const mute = useCallback(async (during: Promise<unknown>) => {
    if (!active.current) {
      await during;
      return;
    }
    muted.current = true;
    setState("muted");
    if (mode === "browser" && recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      clearTimer();
      rec.abort();
    }
    if (mode === "server") serverHooks.current?.pause();
    try {
      await during;
    } finally {
      muted.current = false;
      if (active.current) {
        if (mode === "browser") startBrowser();
        else serverHooks.current?.resume();
      }
    }
  }, [mode, startBrowser]);

  // Restart with the new language when it changes mid-session.
  useEffect(() => {
    if (active.current && mode === "browser" && recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      rec.abort();
      startBrowser();
    }
  }, [locale, mode, startBrowser]);

  useEffect(() => () => {
    active.current = false;
    stopAll();
  }, [stopAll]);

  return { state, active: state !== "idle", start, stop, mute };
}
