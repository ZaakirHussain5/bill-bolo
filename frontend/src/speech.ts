/** Speak a reply. English uses an en-IN voice; Hinglish and Hindi use hi-IN. */
export function speak(text: string, locale = "en-IN"): Promise<void> {
  if (!text || typeof window === "undefined" || !("speechSynthesis" in window)) return Promise.resolve();
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = locale;
  utterance.rate = 1;
  const voices = window.speechSynthesis.getVoices();
  const wanted = locale.toLowerCase();
  const base = wanted.split("-")[0];
  const voice =
    voices.find((item) => item.lang.toLowerCase().replace("_", "-") === wanted) ||
    voices.find((item) => item.lang.toLowerCase().startsWith(base));
  if (voice) utterance.voice = voice;
  return new Promise((resolve) => {
    const done = () => resolve();
    utterance.onend = done;
    utterance.onerror = done;
    // Some browsers never fire onend; do not keep the mic muted forever.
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
