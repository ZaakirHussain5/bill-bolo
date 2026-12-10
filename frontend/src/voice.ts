import { useCallback, useEffect, useRef, useState } from "react";

/** Silence after speech that ends the listening session. */
export const SILENCE_MS = 2000;
/** Server recording: a pause this long ends the session and uploads the tail. */
export const SERVER_SILENCE_MS = 2000;
/** How long a stable browser transcript waits before a clause can be committed. */
export const SETTLED_MS = 700;
/** While server speech continues, transcribe the audio so far about this often. */
export const CHUNK_MS = 1600;

const MIN_LEVEL = 0.012;
const NOISE_FACTOR = 3;
const ONSET_MS = 120;
const MIN_SPEECH_MS = 350;
const MAX_UTTERANCE_MS = 20_000;
const IDLE_RESET_MS = 3_000;
const LOW_CONFIDENCE = 0.45;

function pickMime(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  for (const type of ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4", "audio/webm"]) {
    if (MediaRecorder.isTypeSupported?.(type)) return type;
  }
  return undefined;
}

export type VoiceState = "idle" | "listening" | "hearing" | "muted";

export type PartialMeta = { final: boolean; settled: boolean; weak: boolean };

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
  /** Browser transcript so far. `settled` is a short pause; `final` ends the session. */
  onPartial: (text: string, meta: PartialMeta) => void;
  /** Server audio so far. `fresh` starts a new clip (the transcript is not a prefix of the last one). */
  onAudioChunk: (blob: Blob, meta: { final: boolean; fresh: boolean }) => void;
  onError: (reason: "unsupported" | "denied" | "failed") => void;
  onEmpty?: () => void;
};

type Seg = {
  startedAt: number;
  speechMs: number;
  discard: boolean;
  emitted: number;
  fresh: boolean;
  endAfter: boolean;
  chunks: Blob[];
};

/**
 * Tap once to listen. Browser speech reports the growing transcript; server
 * speech uploads the clip so far every CHUNK_MS. A second tap, or about two
 * seconds of silence, ends the session.
 */
export function useVoice({ mode, locale, onPartial, onAudioChunk, onError, onEmpty }: Options) {
  const [state, setState] = useState<VoiceState>("idle");
  const active = useRef(false);
  const muted = useRef(false);
  const ending = useRef(false);
  const recRef = useRef<SpeechRec | null>(null);
  const silenceTimer = useRef<number | null>(null);
  const settledTimer = useRef<number | null>(null);
  const buffer = useRef({ final: "", interim: "" });
  const media = useRef<{ stream: MediaStream; ctx: AudioContext; raf: number; recorder: MediaRecorder | null } | null>(null);
  const handlers = useRef({ onPartial, onAudioChunk, onError, onEmpty });
  handlers.current = { onPartial, onAudioChunk, onError, onEmpty };
  const confidence = useRef<number[]>([]);
  const heardSpeech = useRef(false);
  const serverHooks = useRef<{ pause: () => void; resume: () => void; stop: () => void } | null>(null);
  const localeRef = useRef(locale);
  localeRef.current = locale;
  const segRef = useRef<Seg | null>(null);

  const fullText = () => `${buffer.current.final} ${buffer.current.interim}`.replace(/\s+/g, " ").trim();

  const clearSilence = () => {
    if (silenceTimer.current) window.clearTimeout(silenceTimer.current);
    if (settledTimer.current) window.clearTimeout(settledTimer.current);
    silenceTimer.current = null;
    settledTimer.current = null;
  };

  const startBrowser = useCallback((keep = false) => {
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
    if (!keep) {
      buffer.current = { final: "", interim: "" };
      confidence.current = [];
      heardSpeech.current = false;
    }
    const arm = () => {
      clearSilence();
      settledTimer.current = window.setTimeout(() => {
        if (!active.current || muted.current || ending.current) return;
        const text = fullText();
        if (text) handlers.current.onPartial(text, { final: false, settled: true, weak: false });
      }, SETTLED_MS);
      silenceTimer.current = window.setTimeout(() => {
        ending.current = true;
        recRef.current?.stop();
      }, SILENCE_MS);
    };
    rec.onresult = (event) => {
      if (muted.current || ending.current) return;
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const piece = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          buffer.current.final += `${piece} `;
          const score = event.results[i][0].confidence;
          if (typeof score === "number" && score > 0) confidence.current.push(score);
        } else interim += piece;
      }
      buffer.current.interim = interim;
      if (fullText()) {
        heardSpeech.current = true;
        setState("hearing");
        const stable = buffer.current.final.trim();
        if (stable) handlers.current.onPartial(stable, { final: false, settled: false, weak: false });
        arm();
      }
    };
    rec.onerror = (event) => {
      if (event?.error === "not-allowed" || event?.error === "service-not-allowed") {
        active.current = false;
        ending.current = true;
        handlers.current.onError("denied");
      }
    };
    rec.onend = () => {
      const wasEnding = ending.current || !active.current;
      recRef.current = null;
      if (!wasEnding && active.current && !muted.current) {
        window.setTimeout(() => {
          if (active.current && !ending.current && !muted.current && !recRef.current) startBrowser(true);
        }, 120);
        return;
      }
      clearSilence();
      const text = fullText();
      const scores = confidence.current;
      const weak = scores.length > 0 && scores.reduce((sum, score) => sum + score, 0) / scores.length < LOW_CONFIDENCE;
      const spoke = heardSpeech.current;
      buffer.current = { final: "", interim: "" };
      confidence.current = [];
      heardSpeech.current = false;
      if (!muted.current) {
        if (text) handlers.current.onPartial(text, { final: true, settled: true, weak });
        else if (spoke) handlers.current.onEmpty?.();
      }
      active.current = false;
      ending.current = false;
      setState("idle");
    };
    recRef.current = rec;
    try {
      rec.start();
      setState((current) => (current === "hearing" ? current : "listening"));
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
      if (!active.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const ctx = new AudioContext();
      if (ctx.state === "suspended") await ctx.resume();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Float32Array(analyser.fftSize);
      const mimeType = pickMime();
      let speaking = false;
      let voicedMs = 0;
      let lastVoice = 0;
      let noise = 0.01;
      let last = performance.now();
      let stopping = false;

      const teardown = () => {
        const current = media.current;
        if (!current) return;
        media.current = null;
        segRef.current = null;
        cancelAnimationFrame(current.raf);
        serverHooks.current = null;
        current.stream.getTracks().forEach((track) => track.stop());
        void current.ctx.close();
        active.current = false;
        ending.current = false;
        setState("idle");
      };

      const begin = () => {
        if (!media.current || !active.current) return;
        const recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 32000 });
        const seg: Seg = {
          startedAt: performance.now(),
          speechMs: 0,
          discard: false,
          emitted: 0,
          fresh: true,
          endAfter: false,
          chunks: [],
        };
        segRef.current = seg;
        recorder.ondataavailable = (event) => {
          if (event.data.size) seg.chunks.push(event.data);
        };
        recorder.onstop = () => {
          stopping = false;
          const blob = new Blob(seg.chunks, { type: recorder.mimeType || mimeType || "audio/webm" });
          const usable = !seg.discard && seg.speechMs >= MIN_SPEECH_MS && blob.size > 1500;
          if (usable) {
            handlers.current.onAudioChunk(blob, { final: seg.endAfter, fresh: seg.fresh });
            seg.fresh = false;
          } else if (seg.endAfter && !seg.discard && seg.speechMs > 0) {
            handlers.current.onEmpty?.();
          }
          if (seg.endAfter || !active.current) teardown();
          else if (active.current && media.current && !muted.current) begin();
          else if (media.current) media.current.recorder = null;
        };
        media.current.recorder = recorder;
        recorder.start(250);
      };

      const finish = (discard: boolean, endSession: boolean) => {
        const seg = segRef.current;
        const recorder = media.current?.recorder;
        if (!seg || !recorder || recorder.state === "inactive" || stopping) {
          if (endSession) teardown();
          return;
        }
        stopping = true;
        seg.discard = seg.discard || discard;
        seg.endAfter = endSession;
        speaking = false;
        voicedMs = 0;
        recorder.stop();
      };

      const tick = () => {
        const current = media.current;
        const seg = segRef.current;
        if (!current || !seg) return;
        const now = performance.now();
        const dt = Math.min(100, now - last);
        last = now;
        analyser.getFloatTimeDomainData(data);
        let sum = 0;
        for (const sample of data) sum += sample * sample;
        const rms = Math.sqrt(sum / data.length);
        if (muted.current) {
          seg.discard = true;
        } else if (!stopping) {
          const threshold = Math.max(MIN_LEVEL, noise * NOISE_FACTOR);
          const loud = rms > threshold;
          if (!speaking) {
            if (!loud) noise = noise * 0.97 + rms * 0.03;
            voicedMs = loud ? voicedMs + dt : Math.max(0, voicedMs - dt);
            if (voicedMs >= ONSET_MS) {
              speaking = true;
              lastVoice = now;
              setState("hearing");
            } else if (current.recorder && now - seg.startedAt > IDLE_RESET_MS && seg.speechMs === 0) {
              finish(true, false);
            }
          } else {
            if (loud) {
              lastVoice = now;
              seg.speechMs += dt;
            }
            if (seg.speechMs - seg.emitted >= CHUNK_MS && current.recorder) {
              seg.emitted = seg.speechMs;
              const blob = new Blob(seg.chunks, { type: current.recorder.mimeType || mimeType || "audio/webm" });
              if (blob.size > 1500) {
                handlers.current.onAudioChunk(blob, { final: false, fresh: seg.fresh });
                seg.fresh = false;
              }
            }
            if (now - lastVoice > SERVER_SILENCE_MS || now - seg.startedAt > MAX_UTTERANCE_MS) {
              setState("listening");
              finish(false, true);
            }
          }
        }
        current.raf = requestAnimationFrame(tick);
      };

      media.current = { stream, ctx, raf: 0, recorder: null };
      begin();
      setState("listening");
      media.current.raf = requestAnimationFrame(tick);
      serverHooks.current = {
        pause: () => finish(true, false),
        resume: () => {
          if (media.current && !media.current.recorder && active.current) begin();
          setState("listening");
        },
        stop: () => finish(false, true),
      };
    } catch {
      active.current = false;
      setState("idle");
      handlers.current.onError("denied");
    }
  }, []);

  const stopAll = useCallback(() => {
    clearSilence();
    if (recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      rec.abort();
    }
    if (media.current) {
      const current = media.current;
      media.current = null;
      segRef.current = null;
      cancelAnimationFrame(current.raf);
      if (current.recorder) {
        current.recorder.onstop = null;
        if (current.recorder.state !== "inactive") current.recorder.stop();
      }
      serverHooks.current = null;
      current.stream.getTracks().forEach((track) => track.stop());
      void current.ctx.close();
    }
  }, []);

  const start = useCallback(() => {
    if (active.current) return;
    active.current = true;
    muted.current = false;
    ending.current = false;
    if (mode === "browser") startBrowser(false);
    else void startServer();
  }, [mode, startBrowser, startServer]);

  const stop = useCallback(() => {
    if (!active.current) return;
    if (mode === "server") {
      if (serverHooks.current) {
        ending.current = true;
        serverHooks.current.stop();
        return;
      }
      active.current = false;
      stopAll();
      setState("idle");
      return;
    }
    const text = fullText();
    active.current = false;
    ending.current = true;
    stopAll();
    ending.current = false;
    setState("idle");
    buffer.current = { final: "", interim: "" };
    if (text) handlers.current.onPartial(text, { final: true, settled: true, weak: false });
  }, [mode, stopAll]);

  const mute = useCallback(async (during: Promise<unknown>) => {
    if (!active.current) {
      await during;
      return;
    }
    muted.current = true;
    setState("muted");
    clearSilence();
    if (mode === "browser" && recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      rec.abort();
      buffer.current = { final: "", interim: "" };
    }
    if (mode === "server") serverHooks.current?.pause();
    try {
      await during;
    } finally {
      muted.current = false;
      if (active.current && !ending.current) {
        if (mode === "browser") startBrowser(false);
        else serverHooks.current?.resume();
      }
    }
  }, [mode, startBrowser]);

  useEffect(() => {
    if (active.current && mode === "browser" && recRef.current) {
      const rec = recRef.current;
      recRef.current = null;
      rec.onend = null;
      rec.abort();
      startBrowser(true);
    }
  }, [locale, mode, startBrowser]);

  useEffect(() => () => {
    active.current = false;
    stopAll();
  }, [stopAll]);

  return { state, active: state !== "idle", start, stop, mute };
}
