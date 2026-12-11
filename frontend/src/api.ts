import type { LayoutSettings } from "./layout";
import type {
  AppConfig,
  Bill,
  BillSummary,
  CatalogueItem,
  Customer,
  CustomerRecord,
  UtteranceResult,
  WhatsAppOrdersResponse,
} from "./types";

let currentLang = "";

/** On-screen language. The server uses it for text on the bill, not for the microphone. */
export function setApiLang(lang: string) {
  currentLang = lang;
}

async function parseError(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    /* ignore */
  }
  return currentLang === "hinglish"
    ? "Kuch gadbad ho gayi. Dobara koshish karein."
    : currentLang === "hi"
      ? "कुछ गड़बड़ हो गई। दोबारा कोशिश करें।"
      : "Something went wrong. Please try again.";
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (currentLang) headers.set("X-Bill-Lang", currentLang);
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json() as Promise<T>;
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export const api = {
  config: () => send<AppConfig>("/api/config"),
  authConfig: () => send<{ google: boolean; demo: boolean }>("/api/auth/config"),
  me: () => send<{ id: number; email: string; name: string; picture: string; plan: string; demo: boolean }>("/api/auth/me"),
  demoSignIn: () =>
    send<{ id: number; email: string; name: string; picture: string; plan: string; demo: boolean }>("/api/auth/demo", {
      method: "POST",
    }),
  choosePlan: (plan: "free" | "pro") =>
    send<{ id: number; email: string; name: string; picture: string; plan: string; demo: boolean }>(
      "/api/auth/plan",
      json("POST", { plan }),
    ),
  logout: () => send<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  layout: () => send<Omit<LayoutSettings, "logoDataUrl">>("/api/settings/layout"),
  saveLayout: (body: Omit<LayoutSettings, "logoDataUrl">) =>
    send<Omit<LayoutSettings, "logoDataUrl">>("/api/settings/layout", json("PUT", body)),
  bill: () => send<Bill>("/api/bill"),
  setCustomer: (body: Partial<Customer>) => send<Bill>("/api/bill/customer", json("PATCH", body)),
  say: (text: string, context?: Record<string, unknown> | null) =>
    send<UtteranceResult>("/api/bill/utterance", json("POST", context ? { text, context } : { text })),
  setRate: (
    id: number,
    body: {
      unit_price?: string;
      gst_rate?: string;
      qty?: string;
      save_to_catalogue?: boolean;
      discount_kind?: string;
      discount_value?: string;
    },
  ) => send<Bill>(`/api/bill/lines/${id}`, json("PATCH", body)),
  setAdjustments: (body: {
    discount_kind?: string;
    discount_value?: string;
    gst_mode?: string;
    tax_split?: string;
    shop_state?: string;
  }) => send<Bill>("/api/bill/adjustments", json("PATCH", body)),
  choose: (body: { item_id: number; qty: string; unit?: string | null; heard: string }) =>
    send<Bill>("/api/bill/choose", json("POST", body)),
  addNew: (body: {
    name: string;
    name_hi: string;
    aliases: string[];
    unit: string;
    price: string;
    gst_rate: string;
    category: string;
    qty: string;
    heard: string;
  }) => send<Bill>("/api/bill/add-new", json("POST", body)),
  removeLine: (id: number) => send<Bill>(`/api/bill/lines/${id}`, { method: "DELETE" }),
  newBill: () => send<Bill>("/api/bill/new", { method: "POST" }),
  catalogue: () => send<CatalogueItem[]>("/api/catalogue"),
  saveItem: (body: Omit<CatalogueItem, "id" | "slug">, id?: number) =>
    send<CatalogueItem>(id ? `/api/catalogue/${id}` : "/api/catalogue", json(id ? "PUT" : "POST", body)),
  archiveItem: (id: number) => send<{ ok: boolean }>(`/api/catalogue/${id}`, { method: "DELETE" }),
  customers: (q = "") => send<CustomerRecord[]>(`/api/customers${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`),
  whatsappOrders: () => send<WhatsAppOrdersResponse>("/api/whatsapp/orders?limit=30", { cache: "no-store" }),
  history: () => send<BillSummary[]>("/api/bills"),
  billById: (id: number) => send<Bill>(`/api/bills/${id}`),
  reopen: (id: number) => send<Bill>(`/api/bills/${id}/reopen`, { method: "POST" }),
  tts: async (text: string, lang?: string) => {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (currentLang) headers.set("X-Bill-Lang", currentLang);
    const body = JSON.stringify(lang ? { text, lang } : { text });
    const res = await fetch("/api/tts", { method: "POST", headers, body });
    if (!res.ok) throw new Error(await parseError(res));
    return res.blob();
  },
  transcribe: async (blob: Blob) => {
    const form = new FormData();
    const ext = blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm";
    form.append("file", blob, `speech.${ext}`);
    return send<{ text: string }>("/api/stt", { method: "POST", body: form });
  },
};
