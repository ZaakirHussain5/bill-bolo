import { api } from "./api";
import { rankVoices } from "./voices";

const spoken = new Map<string, string>();
const SPOKEN_MAX = 40;

/** Speak a reply. A server voice is used when it is configured; otherwise the best browser voice. */
export function speak(text: string, locale = "en-IN", lang?: string): Promise<void> {
  const phrase = text.trim();
  if (!phrase || typeof window === "undefined") return Promise.resolve();
  return speakServer(phrase, locale, lang).catch(() => speakBrowser(phrase, locale));
}

async function speakServer(text: string, locale: string, lang?: string): Promise<void> {
  const key = `${lang || locale}:${text}`;
  let url = spoken.get(key);
  if (!url) {
    const blob = await api.tts(text, lang);
    url = URL.createObjectURL(blob);
    spoken.set(key, url);
    if (spoken.size > SPOKEN_MAX) {
      const oldest = spoken.keys().next().value;
      if (oldest) {
        URL.revokeObjectURL(spoken.get(oldest) || "");
        spoken.delete(oldest);
      }
    }
  }
  await playUrl(url);
}

function playUrl(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const audio = new Audio(url);
    const done = () => resolve();
    audio.onended = done;
    audio.onerror = () => reject(new Error("playback"));
    window.setTimeout(done, 12000);
    void audio.play().catch(reject);
  });
}

function speakBrowser(text: string, locale: string): Promise<void> {
  if (!("speechSynthesis" in window)) return Promise.resolve();
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = locale;
  utterance.rate = 1;
  utterance.pitch = 1;
  const voice = rankVoices(window.speechSynthesis.getVoices(), locale);
  if (voice) utterance.voice = voice;
  return new Promise((resolve) => {
    const done = () => resolve();
    utterance.onend = done;
    utterance.onerror = done;
    window.setTimeout(done, Math.min(12000, 1500 + text.length * 90));
    window.speechSynthesis.speak(utterance);
  });
}

export function unitLabel(unit: string): string {
  if (unit === "l") return "litre";
  if (unit === "ml") return "ml";
  return unit;
}

export function rupee(value: string | number, paise = false): string {
  const amount = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(amount)) return "₹0";
  if (!paise && Number.isInteger(amount)) {
    return `₹${amount.toLocaleString("en-IN")}`;
  }
  return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
