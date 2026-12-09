import type { CatalogueItem } from "./types";

const STOP = new Set([
  "kilo", "kg", "gram", "g", "litre", "liter", "packet", "piece", "dozen", "darjan",
  "one", "two", "three", "four", "five", "ek", "do", "teen", "char", "paanch",
  "a", "of", "and", "the", "please",
]);

function haystack(item: CatalogueItem): string {
  return [item.name, item.name_hi, ...(item.aliases || [])].join(" ").toLowerCase();
}

/** One chip per staple the counter reaches for when the mic is down. */
const PICKS: { label: string; keys: string[] }[] = [
  { label: "Atta", keys: ["aashirvaad atta", "atta"] },
  { label: "Parle-G", keys: ["parle-g", "parle g"] },
  { label: "Milk", keys: ["amul taaza", "taaza milk", "milk"] },
  { label: "Sugar", keys: ["sugar", "chini"] },
  { label: "Rice", keys: ["sona masoori", "rice", "chawal"] },
  { label: "Oil", keys: ["sunflower oil", "fortune", "oil", "tel"] },
];

export function quickPicks(items: CatalogueItem[]): { label: string; item: CatalogueItem }[] {
  const picks: { label: string; item: CatalogueItem }[] = [];
  for (const pick of PICKS) {
    const item = items.find((candidate) => {
      const hay = haystack(candidate);
      return pick.keys.some((key) => hay.includes(key));
    });
    if (item && !picks.some((row) => row.item.id === item.id)) picks.push({ label: pick.label, item });
  }
  return picks;
}

/** Catalogue rows that resemble a low-confidence utterance. Not a transcript. */
export function suggestItems(heard: string, items: CatalogueItem[], limit = 3): CatalogueItem[] {
  const tokens = heard
    .toLowerCase()
    .split(/[^a-z0-9\u0900-\u097f]+/i)
    .filter((token) => token.length > 1 && !STOP.has(token));
  if (tokens.length === 0) return [];
  const ranked = items
    .map((item) => {
      const hay = haystack(item);
      let score = 0;
      for (const token of tokens) {
        if (hay.includes(token)) score += token.length > 3 ? 3 : 2;
      }
      return { item, score };
    })
    .filter((row) => row.score > 0)
    .sort((a, b) => b.score - a.score || a.item.name.localeCompare(b.item.name));
  const seen = new Set<number>();
  const out: CatalogueItem[] = [];
  for (const row of ranked) {
    if (seen.has(row.item.id)) continue;
    seen.add(row.item.id);
    out.push(row.item);
    if (out.length >= limit) break;
  }
  return out;
}

export function filterCatalogue(query: string, items: CatalogueItem[]): CatalogueItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  return items.filter((item) => haystack(item).includes(q)).slice(0, 8);
}
