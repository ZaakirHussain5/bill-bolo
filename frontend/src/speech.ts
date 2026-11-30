export function speakHindi(text: string) {
  if (!text || typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "hi-IN";
  utterance.rate = 1;
  const voice = window.speechSynthesis.getVoices().find((item) => item.lang.toLowerCase().startsWith("hi"));
  if (voice) utterance.voice = voice;
  window.speechSynthesis.speak(utterance);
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
