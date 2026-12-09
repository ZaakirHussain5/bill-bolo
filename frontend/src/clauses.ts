/**
 * Split a growing transcript into clauses the bill parser can apply immediately.
 * The last, still-forming clause stays unsent until the speaker pauses or stops.
 */

const QTY = new Set([
  "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
  "ek", "do", "teen", "tin", "char", "chaar", "paanch", "panch", "che", "cheh", "chhe", "chhah",
  "saat", "sat", "aath", "ath", "nau", "das",
  "aadha", "adha", "half", "dedh", "derh", "dhedh", "dhai", "dhay", "dhaai", "sawa", "saade", "sade", "paune", "pauna",
  "एक", "दो", "तीन", "चार", "पांच", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "आधा",
]);

const UNITS = new Set([
  "kilo", "kg", "kilogram", "kilos", "gram", "grams", "g", "litre", "liter", "litres", "liters", "l", "ml",
  "packet", "packets", "piece", "pieces", "dozen", "pau", "pav", "लीटर", "किलो", "ग्राम",
]);

const SKIP = new Set(["of", "a", "the", "please", "only", "just"]);

export type TakeOptions = {
  /** Session ended: send whatever is left, including a short or corrected phrase. */
  flush: boolean;
  /** The transcript has been stable for a short pause, so the last clause can go too. */
  settled: boolean;
  /** A follow-up question is open: wait for the finished answer. */
  hold: boolean;
};

function bare(token: string): string {
  return token.toLowerCase().replace(/^[("']+|[)"',.।]+$/g, "");
}

function isQty(token: string): boolean {
  const t = bare(token);
  if (!t) return false;
  if (QTY.has(t)) return true;
  if (/^\d+(?:\.\d+)?$/.test(t)) return true;
  if (/^[०-९]+$/.test(t)) return true;
  if (/^\d+(?:\.\d+)?(?:kg|g|kilo|l|ml)$/.test(t)) return true;
  return false;
}

function cutWords(text: string, count: number): string {
  if (count <= 0) return text.trim();
  const re = /\S+/g;
  let seen = 0;
  let end = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(text))) {
    if (!match[0].replace(/[,।|&]/g, "")) continue;
    seen += 1;
    if (seen >= count) {
      end = match.index + match[0].length;
      break;
    }
  }
  return text.slice(end).replace(/^[\s,।]+/, "").trim();
}

export function wordsOf(text: string): string[] {
  return text
    .replace(/[,।|&]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .split(" ")
    .filter(Boolean);
}

export function splitClauses(text: string): string[] {
  const shielded = text.replace(/\b([a-z0-9.]+)\s+and\s+(?:a\s+)?half\b/gi, "$1 anda-half");
  const rough = shielded.split(/\s*(?:,|&|\||।)\s*|\s+aur\s+|\s+and\s+|\s+plus\s+| और /i);
  const out: string[] = [];
  for (const piece of rough) {
    const restored = piece.trim();
    if (!restored) continue;
    for (const bit of splitRunon(restored)) {
      const clause = bit.replace(/anda-half/gi, "and a half").trim();
      if (clause) out.push(clause);
    }
  }
  return out;
}

function splitRunon(chunk: string): string[] {
  const tokens = chunk.split(/\s+/).filter(Boolean);
  if (tokens.length < 4) return [chunk.trim()];
  const groups: string[][] = [[]];
  let hasQty = false;
  let hasName = false;
  let prevQty = false;
  for (const token of tokens) {
    const qty = isQty(token);
    if (qty && hasQty && hasName && !prevQty) {
      groups.push([]);
      hasQty = false;
      hasName = false;
    }
    groups[groups.length - 1].push(token);
    const tokenBare = bare(token);
    if (qty) {
      hasQty = true;
      prevQty = true;
    } else if (UNITS.has(tokenBare) && prevQty) {
      prevQty = true;
    } else {
      if (!SKIP.has(tokenBare) && !UNITS.has(tokenBare)) hasName = true;
      prevQty = false;
    }
  }
  if (groups.length === 1) return [chunk.trim()];
  return groups.map((group) => group.join(" ")).filter(Boolean);
}

function looksComplete(clause: string): boolean {
  const tokens = clause.split(/\s+/).filter(Boolean);
  if (tokens.length < 2) return false;
  let qty = false;
  let name = false;
  for (const token of tokens) {
    const tokenBare = bare(token);
    if (isQty(token)) qty = true;
    else if (!UNITS.has(tokenBare) && !SKIP.has(tokenBare)) name = true;
  }
  return qty && name;
}

function isNegation(clause: string): boolean {
  return /^(no|nope|nahi|nahin|nahi+|नहीं|नही)$/i.test(clause.trim());
}

function isCommand(clause: string): boolean {
  return /\b(total|kitna|send the bill|bill bhejo|bill bhej|bhej do|new bill|naya bill|discount|customer|gstin|grahak|ग्राहक)\b/i.test(
    clause,
  );
}

function eligible(clause: string): boolean {
  return isCommand(clause) || looksComplete(clause);
}

export function takeClauses(
  full: string,
  applied: string,
  opts: TakeOptions,
): { applied: string; say: string } | null {
  const sourceWords = wordsOf(full);
  if (!sourceWords.length) return null;
  if (opts.hold && !opts.flush) return null;
  const appliedWords = wordsOf(applied);
  let matched = 0;
  while (
    matched < appliedWords.length &&
    matched < sourceWords.length &&
    appliedWords[matched].toLowerCase() === sourceWords[matched].toLowerCase()
  ) {
    matched += 1;
  }
  if (appliedWords.length && matched < appliedWords.length && !opts.flush) return null;
  const suffix = cutWords(full, matched);
  if (!suffix) return null;
  const clauses = splitClauses(suffix);
  if (!clauses.length) return null;
  if (clauses.some(isNegation) && !opts.flush) return null;

  const ready: string[] = [];
  const pool = opts.flush ? clauses : opts.settled ? clauses : clauses.slice(0, -1);
  for (const clause of pool) {
    if (!opts.flush && !eligible(clause)) break;
    ready.push(clause);
  }
  if (!ready.length) return null;
  const say = ready.join(", ");
  const consumed = wordsOf(say).length;
  const next = sourceWords.slice(0, matched + consumed).join(" ");
  if (wordsOf(next).length <= appliedWords.length && matched >= appliedWords.length) return null;
  return { applied: next, say };
}
