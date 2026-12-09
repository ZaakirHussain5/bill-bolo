import type { Bill, CatalogueItem, Customer, Line } from "./types";

/** Last bill the device showed. Survives a refresh while the network is down. */
export const DRAFT_KEY = "billbolo.draft.v1";
export const SERVER_KEY = "billbolo.server.v1";
export const CATALOGUE_KEY = "billbolo.catalogue.v1";
/** Set when the app had to open from the on-device bill because the server did not answer. */
export const BOOT_OFFLINE_KEY = "billbolo.boot-offline";

export type SyncOp =
  | { op: "customer"; customer: Customer }
  | { op: "delete"; id: number }
  | { op: "patch"; id: number; qty?: string; unit_price?: string }
  | { op: "choose"; item_id: number; qty: string; unit: string | null; heard: string };

const emptyCustomer: Customer = { name: "", phone: "", gstin: "", state: "" };

function num(value: string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function sameNum(a: string, b: string): boolean {
  return Math.abs(num(a) - num(b)) < 1e-6;
}

/** Paisa, half up (positive amounts). */
export function money(value: number): string {
  return (Math.round(value * 100) / 100).toFixed(2);
}

/** Nearest rupee, half up, matching the server's payable for an inclusive bill with no discount. */
export function payableRupees(lines: { qty: string; unit_price: string }[]): number {
  const sum = lines.reduce((total, line) => {
    if (!line.unit_price) return total;
    return total + num(money(num(line.qty) * num(line.unit_price)));
  }, 0);
  return Math.round(sum);
}

export function isNetworkError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error ?? "");
  return /failed to fetch|networkerror|network error|load failed|offline/i.test(message);
}

export function readDraft(): Bill | null {
  try {
    return parseBill(localStorage.getItem(DRAFT_KEY));
  } catch {
    return null;
  }
}

export function writeDraft(bill: Bill): void {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(bill));
  } catch {
    /* private mode or a full disk: the on-screen bill still stands */
  }
}

function parseBill(raw: string | null): Bill | null {
  if (!raw) return null;
  try {
    const bill = JSON.parse(raw) as Bill;
    if (!bill || typeof bill.id !== "number" || !Array.isArray(bill.lines)) return null;
    if (!bill.customer) bill.customer = { ...emptyCustomer };
    return bill;
  } catch {
    return null;
  }
}

export function readServerBill(): Bill | null {
  try {
    return parseBill(localStorage.getItem(SERVER_KEY));
  } catch {
    return null;
  }
}

export function writeServerBill(bill: Bill): void {
  try {
    localStorage.setItem(SERVER_KEY, JSON.stringify(bill));
  } catch {
    /* ignore */
  }
}

export function readCatalogue(): CatalogueItem[] {
  try {
    const raw = localStorage.getItem(CATALOGUE_KEY);
    if (!raw) return [];
    const items = JSON.parse(raw) as CatalogueItem[];
    return Array.isArray(items) ? items : [];
  } catch {
    return [];
  }
}

export function writeCatalogue(items: CatalogueItem[]): void {
  try {
    localStorage.setItem(CATALOGUE_KEY, JSON.stringify(items));
  } catch {
    /* ignore */
  }
}

function retotal(bill: Bill): Bill {
  const lines = bill.lines.map((line) => ({
    ...line,
    gross: line.unit_price ? money(num(line.qty) * num(line.unit_price)) : null,
  }));
  const rupees = payableRupees(lines);
  return {
    ...bill,
    lines,
    payable_rupees: rupees,
    payable: `${rupees}.00`,
    gross_total: money(lines.reduce((total, line) => total + num(line.gross ?? "0"), 0)),
  };
}

export function withQty(bill: Bill, id: number, qty: string): Bill {
  return retotal({
    ...bill,
    lines: bill.lines.map((line) => (line.id === id ? { ...line, qty } : line)),
  });
}

export function withPrice(bill: Bill, id: number, unitPrice: string): Bill {
  const price = money(num(unitPrice));
  return retotal({
    ...bill,
    lines: bill.lines.map((line) =>
      line.id === id ? { ...line, unit_price: price, needs_rate: false, gross: money(num(line.qty) * num(price)) } : line,
    ),
  });
}

export function withoutLine(bill: Bill, id: number): Bill {
  return retotal({ ...bill, lines: bill.lines.filter((line) => line.id !== id) });
}

export function withCustomer(bill: Bill, customer: Customer): Bill {
  return { ...bill, customer };
}

let tempIds = 0;

export function withItem(bill: Bill, item: CatalogueItem, qty = "1"): Bill {
  tempIds -= 1;
  const line: Line = {
    id: tempIds,
    item_id: item.id,
    name: item.name,
    name_hi: item.name_hi,
    qty,
    unit: item.unit,
    unit_price: item.price,
    gst_rate: item.gst_rate,
    heard: item.name,
    needs_rate: false,
    gross: money(num(qty) * num(item.price)),
  };
  return retotal({ ...bill, lines: [...bill.lines, line] });
}

/**
 * What to send when the device is back online.
 * The local bill is the source of truth for edits made offline; server ids are reused.
 */
export function planSync(server: Bill, local: Bill): SyncOp[] {
  const ops: SyncOp[] = [];
  const serverCustomer = server.customer ?? emptyCustomer;
  const localCustomer = local.customer ?? emptyCustomer;
  if (
    serverCustomer.name !== localCustomer.name ||
    serverCustomer.phone !== localCustomer.phone ||
    serverCustomer.gstin !== localCustomer.gstin ||
    serverCustomer.state !== localCustomer.state
  ) {
    ops.push({ op: "customer", customer: localCustomer });
  }

  const localById = new Map(local.lines.map((line) => [line.id, line]));
  for (const line of server.lines) {
    const next = localById.get(line.id);
    if (!next) {
      ops.push({ op: "delete", id: line.id });
      continue;
    }
    const patch: { id: number; qty?: string; unit_price?: string } = { id: line.id };
    if (!sameNum(line.qty, next.qty)) patch.qty = next.qty;
    if ((line.unit_price || "") !== (next.unit_price || "")) patch.unit_price = next.unit_price;
    if (patch.qty !== undefined || patch.unit_price !== undefined) ops.push({ op: "patch", ...patch });
  }

  for (const line of local.lines) {
    if (line.id < 0 && line.item_id) {
      ops.push({
        op: "choose",
        item_id: line.item_id,
        qty: line.qty,
        unit: line.unit || null,
        heard: line.heard || line.name,
      });
    }
  }
  return ops;
}
