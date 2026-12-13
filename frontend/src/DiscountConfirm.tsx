import { useLang, type Lang } from "./i18n";

/** Guardrails for the discount inputs: a discount over 50%, or a flat amount at or
 *  above the bill, is not saved until the shopkeeper taps Apply. */

export const BIG_PERCENT = 50;

export function isBigDiscount(kind: string, raw: string, subtotal: number): boolean {
  const value = Number(String(raw).trim());
  if (!Number.isFinite(value) || value <= 0) return false;
  if (kind === "flat") {
    if (!(subtotal > 0)) return false;
    return value >= subtotal;
  }
  return value > BIG_PERCENT;
}

/** Keep a typed discount inside 0..100% (or 0..subtotal for a flat amount). */
export function clampDiscount(kind: string, raw: string, subtotal: number): string {
  const text = String(raw).trim();
  if (!text) return "";
  const value = Number(text);
  if (!Number.isFinite(value)) return text;
  let capped = Math.max(0, value);
  if (kind === "flat") {
    if (subtotal > 0) capped = Math.min(capped, subtotal);
  } else {
    capped = Math.min(capped, 100);
  }
  return capped === value ? text : String(Math.round(capped * 100) / 100);
}

const WORDS: Record<Lang, { ask: (label: string) => string; full: string; apply: string; keep: string }> = {
  en: {
    ask: (label) => label + " is a big discount. Apply it?",
    full: "A full 100% discount? The bill becomes ₹0.",
    apply: "Apply",
    keep: "Cancel",
  },
  hinglish: {
    ask: (label) => label + " discount kaafi zyada hai. Lagayein?",
    full: "Poora 100% discount? Bill ₹0 ho jayega.",
    apply: "Lagao",
    keep: "Rehne do",
  },
  hi: {
    ask: (label) => label + " छूट काफ़ी ज़्यादा है। लगाएँ?",
    full: "पूरा 100% छूट? बिल ₹0 हो जाएगा।",
    apply: "लगाएँ",
    keep: "रहने दें",
  },
};

export function DiscountConfirm({
  kind,
  value,
  onApply,
  onCancel,
}: {
  kind: string;
  value: string;
  onApply: () => void;
  onCancel: () => void;
}) {
  const { lang } = useLang();
  const words = WORDS[lang] ?? WORDS.en;
  const full = kind !== "flat" && Number(value) >= 100;
  const label = kind === "flat" ? "₹" + value : value + "%";
  return (
    <div
      role="alertdialog"
      aria-live="polite"
      data-testid="discount-confirm"
      className="mt-2 flex flex-wrap items-center gap-2 rounded-2xl border border-marigold/60 bg-marigold/10 px-3 py-2"
    >
      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-marigold text-[13px] font-bold text-ink" aria-hidden>
        !
      </span>
      <p className="min-w-0 flex-1 text-[13px] font-medium leading-snug text-ink">{full ? words.full : words.ask(label)}</p>
      <div className="flex gap-1.5">
        <button
          type="button"
          data-testid="discount-confirm-apply"
          onClick={onApply}
          className="h-9 rounded-full bg-ink px-3 text-[13px] font-semibold text-cream"
        >
          {words.apply}
        </button>
        <button
          type="button"
          data-testid="discount-confirm-cancel"
          onClick={onCancel}
          className="h-9 rounded-full border border-ink/15 bg-white px-3 text-[13px] font-semibold text-ink"
        >
          {words.keep}
        </button>
      </div>
    </div>
  );
}
