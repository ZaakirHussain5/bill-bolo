import { useCallback, useEffect, useRef, useState } from "react";

/** Silence after speech that ends one utterance. Tune here. */
export const SILENCE_MS = 1700;
/** Server STT: RMS level that counts as speech (0..1). */
const VOICE_LEVEL = 0.035;

export type VoiceState = "idle" | "listening" | "hearing" | "muted";

type SpeechRec = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
};

type Options = {
  mode: "browser" | "server";
  locale: string;
  onUtterance: (text: string) => void;
  onAudio: (blob: Blob) => void;
  onError: (reason: "unsupported" | "denied" | "failed") => void;
};

/**
 * Hands-free listening. Speech is buffered silently (never shown) and handed
 * over once the speaker pauses for SILENCE_MS. Listening resumes afterwards.
 */
export function useVoice({ mode, locale, onUtterance, onAudio, onError }: Options) {
  const [state, setState] = useState<VoiceState>("idle");
  const active = useRef(false);
  const muted = useRef(false);
  const recRef = useRef<SpeechRec | null>(null);
  const timer = useRef<number | null>(null);
  const buffer = useRef({ final: "", interim: "" });
  const media = useRef<{ stream: MediaStream; ctx: AudioContext; raf: number; recorder: MediaRecorder | null } | null>(null);
  const handlers = useRef({ onUtterance, onAudio, onError });
  handlers.current = { onUtterance, onAudio, onError };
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
    rec.onresult = (event) => {
      if (muted.current) return;
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const piece = event.results[i][0].transcript;
        if (event.results[i].isFinal) buffer.current.final += `${piece} `;
        else interim += piece;
      }
      buffer.current.interim = interim;
      if ((buffer.current.final + interim).trim()) {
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
      buffer.current = { final: "", interim: "" };
      recRef.current = null;
      if (text && !muted.current) handlers.current.onUtterance(text);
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
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ctx = new AudioContext();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const data = new Float32Array(analyser.fftSize);
      let speaking = false;
      let quietSince = 0;
      let chunks: Blob[] = [];
      const newRecorder = () => {
        const recorder = new MediaRecorder(stream);
        chunks = [];
        recorder.ondataavailable = (event) => {
          if (event.data.size) chunks.push(event.data);
        };
        recorder.onstop = () => {
          const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
          if (blob.size > 2000 && !muted.current) handlers.current.onAudio(blob);
          if (active.current && media.current) {
            media.current.recorder = newRecorder();
            media.current.recorder.start();
          }
        };
        return recorder;
      };
      const tick = () => {
        if (!media.current) return;
        analyser.getFloatTimeDomainData(data);
        let sum = 0;
        for (const v of data) sum += v * v;
        const rms = Math.sqrt(sum / data.length);
        const now = performance.now();
        if (!muted.current && rms > VOICE_LEVEL) {
          speaking = true;
          quietSince = now;
          setState("hearing");
        } else if (speaking && now - quietSince > SILENCE_MS) {
          speaking = false;
          setState("listening");
          media.current.recorder?.stop();
        }
        media.current.raf = requestAnimationFrame(tick);
      };
      media.current = { stream, ctx, raf: 0, recorder: newRecorder() };
      media.current.recorder?.start();
      setState("listening");
      media.current.raf = requestAnimationFrame(tick);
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
    try {
      await during;
    } finally {
      muted.current = false;
      if (active.current) {
        if (mode === "browser") startBrowser();
        else setState("listening");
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
