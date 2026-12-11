import { splitClauses } from "./clauses.ts";
import type { CatalogueItem } from "./types";

export type Spot = {
  clauseId: string;
  itemId: number;
  name: string;
  qty: number;
  unit: string;
  price: string;
  heard: string;
};

const QTY_VALUE: Record<string, number> = {
  one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  ek: 1, do: 2, teen: 3, tin: 3, char: 4, chaar: 4, paanch: 5, panch: 5, che: 6, cheh: 6, chhe: 6, chhah: 6,
  saat: 7, sat: 7, aath: 8, ath: 8, nau: 9, das: 10,
  एक: 1, दो: 2, तीन: 3, चार: 4, पांच: 5, पाँच: 5, छह: 6, सात: 7, आठ: 8, नौ: 9, दस: 10,
  "१": 1, "२": 2, "३": 3, "४": 4, "५": 5, "६": 6, "७": 7, "८": 8, "९": 9,
};

const NEGATION = /^(no|nope|nahi|nahin|नहीं|नही)\b/i;

function norm(value: string): string {
  return value
    .toLowerCase()
    .replace(/[-_/]+/g, " ")
    .replace(/[^\p{L}\p{N}\s.]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function qtyIn(clause: string): number | null {
  const tokens = norm(clause).split(" ").filter(Boolean);
  for (const token of tokens) {
    if (QTY_VALUE[token] != null) return QTY_VALUE[token];
    if (/^\d+(?:\.\d+)?$/.test(token)) return Number(token);
  }
  return null;
}

function matchItem(clause: string, catalogue: CatalogueItem[]): CatalogueItem | null {
  const hay = ` ${norm(clause)} `;
  let best: { item: CatalogueItem; length: number } | null = null;
  let tied = false;
  for (const item of catalogue) {
    const aliases = [item.name, item.name_hi, ...item.aliases];
    let length = 0;
    for (const alias of aliases) {
      const needle = norm(alias);
      if (needle.length < 3) continue;
      if (hay.includes(` ${needle} `) || hay.includes(needle)) {
        length = Math.max(length, needle.length);
      }
    }
    if (!length) continue;
    if (!best || length > best.length) {
      best = { item, length };
      tied = false;
    } else if (length === best.length && item.id !== best.item.id) {
      tied = true;
    }
  }
  if (!best || tied) return null;
  return best.item;
}

/** What the words heard so far seem to be, before the server has confirmed them. */
export function interpretUtterance(text: string, catalogue: CatalogueItem[]): Spot[] {
  const spots: Spot[] = [];
  const marked = text.replace(/\b(no|nope|nahi|nahin|नहीं|नही)\b/gi, "| $1");
  splitClauses(marked).forEach((clause, index) => {
    const qty = qtyIn(clause);
    if (NEGATION.test(clause.trim())) {
      if (qty != null && spots.length) spots[spots.length - 1] = { ...spots[spots.length - 1], qty, heard: clause };
      return;
    }
    const item = matchItem(clause, catalogue);
    if (!item) return;
    const amount = qty ?? 1;
    const existing = spots.findIndex((spot) => spot.itemId === item.id);
    const next: Spot = {
      clauseId: `c${index}`,
      itemId: item.id,
      name: item.name,
      qty: amount,
      unit: item.unit,
      price: item.price,
      heard: clause,
    };
    if (existing >= 0) spots[existing] = next;
    else spots.push(next);
  });
  return spots;
}

export type BillEcho = { item_id: number | null; qty: string };

/** Lines to draw faintly, and quantity edits still waiting on the server. */
export function reconcileSpots(spots: Spot[], lines: BillEcho[]): { extras: Spot[]; edits: { itemId: number; qty: number }[] } {
  const extras: Spot[] = [];
  const edits: { itemId: number; qty: number }[] = [];
  for (const spot of spots) {
    const line = lines.find((row) => row.item_id === spot.itemId);
    if (!line) {
      extras.push(spot);
      continue;
    }
    const qty = Number(line.qty);
    if (!Number.isFinite(qty) || Math.abs(qty - spot.qty) > 0.001) edits.push({ itemId: spot.itemId, qty: spot.qty });
  }
  return { extras, edits };
}
