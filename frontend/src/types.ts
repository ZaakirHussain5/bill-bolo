export type Line = {
  id: number;
  item_id: number | null;
  name: string;
  name_hi: string;
  qty: string;
  unit: string;
  unit_price: string;
  gst_rate: string;
  heard: string;
  needs_rate: boolean;
  discount_kind: string;
  discount_value: string;
  gross: string | null;
};

export type Breakup = {
  rate: string;
  taxable: string;
  cgst: string;
  sgst: string;
  igst: string;
  gross: string;
};

export type Customer = {
  name: string;
  phone: string;
  gstin: string;
  state: string;
};

export type CustomerRecord = Customer & {
  bill_count: number;
  last_bill_id: number | null;
  last_at: string;
  last_day_label: string;
  last_time_label: string;
  last_payable: string;
};

export type Bill = {
  id: number;
  created_at: string;
  day_label: string;
  time_label: string;
  status: string;
  customer: Customer;
  lines: Line[];
  subtotal: string;
  discount_total: string;
  discount_kind: string;
  discount_value: string;
  gst_mode: string;
  tax_split: string;
  tax_split_applied: string;
  shop_state: string;
  taxable_total: string;
  cgst_total: string;
  sgst_total: string;
  igst_total: string;
  gross_total: string;
  round_off: string;
  payable: string;
  payable_rupees: number;
  breakup: Breakup[];
  upi_uri: string | null;
  qr_svg: string | null;
  whatsapp_url: string | null;
  missing_rates: number;
  missing_names: string[];
  ready: boolean;
  whatsapp_text: string;
  speech_total: string;
};

export type Candidate = {
  item_id: number;
  slug: string;
  name: string;
  name_hi: string;
  unit: string;
  price: string;
  gst_rate: string;
  score: number;
};

export type Effect = {
  type: string;
  name?: string;
  qty?: string;
  unit?: string | null;
  heard?: string;
  line_id?: number;
  item_id?: number;
  candidates?: Candidate[];
  speech?: string;
  kind?: string;
  question?: string;
  context?: Record<string, unknown>;
};

export type UtteranceResult = {
  transcript: string;
  parsed: { action: string; items: { name: string; qty: number | null; unit: string | null; heard?: string }[] };
  parser: string;
  effects: Effect[];
  /** On-screen reply, in the dropdown language. */
  speech: string;
  /** Same reply, in the language of this utterance. This is what is spoken. */
  spoken?: string;
  speech_lang?: "en" | "hinglish" | "hi";
  clarify: Effect | null;
  bill: Bill;
};

export type CatalogueItem = {
  id: number;
  slug: string;
  name: string;
  name_hi: string;
  aliases: string[];
  unit: string;
  price: string;
  gst_rate: string;
  category: string;
};

export type BillSummary = {
  id: number;
  day_label: string;
  time_label: string;
  status: string;
  is_active: boolean;
  item_count: number;
  names: string[];
  customer_name: string;
  payable: string;
  payable_rupees: number;
};

export type AppConfig = {
  stt_provider: "browser" | "sarvam" | "openai" | string;
  llm_provider: string;
  upi_vpa: string;
  upi_payee: string;
  language?: "en" | "hinglish" | "hi";
  languages?: string[];
};

export type Screen = "billing" | "catalogue" | "customers" | "history" | "whatsapp" | "reports" | "layout";

export type ReportPreset = "today" | "week" | "last_month";

export type ReportBucket = { label: string; payable: string; paise: number };

export type ReportCustomer = { name: string; bills: number; payable: string; kind: "repeat" | "walk" | "once" };

export type ReportItem = { name: string; unit: string; qty: string; amount: string; paise: number };

export type ReportPayload = {
  preset: ReportPreset;
  from: string;
  to: string;
  label: string;
  sample: boolean;
  skipped_unpriced: number;
  stock: { available: boolean };
  sales: {
    payable: string;
    bills: number;
    average: string;
    gst: string;
    bucket: "day" | "week";
    buckets: ReportBucket[];
  };
  customers: {
    repeat_count: number;
    one_off_count: number;
    walk_in_bills: number;
    walk_in_payable: string;
    best: { name: string; bills: number; payable: string } | null;
    rows: ReportCustomer[];
  };
  items: {
    top: ReportItem | null;
    bottom: ReportItem | null;
    sold_count: number;
    never_sold: string;
    rows: ReportItem[];
  };
  gst: {
    taxable: string;
    cgst: string;
    sgst: string;
    igst: string;
    rows: { rate: string; taxable: string; cgst: string; sgst: string; igst: string; gross: string }[];
  };
};

export type AskStep = {
  id: string;
  status: "done" | "failed" | "retried";
  path?: string;
  views?: string[];
  rows?: number;
  tab?: string | null;
  retries?: number;
  count?: number;
  message?: string;
};

export type AskHighlight = {
  kind: "explanation" | "recommendation" | "suggestion";
  text: string;
  question: string;
};

export type AskFocus = {
  tab: "sales" | "customers" | "items" | "gst" | null;
  preset: ReportPreset | null;
  highlight: string[];
};

export type AskAnswer = {
  sample: boolean;
  path: "fast" | "sql" | "refused";
  range: { from: string; to: string; label: string };
  speech: string;
  /** Language of the question, which the answer and its spoken reply follow. */
  speech_lang?: "en" | "hinglish" | "hi";
  headline: string;
  table: { columns: string[]; rows: string[][] };
  chart: { kind: "bar"; points: { label: string; value: number; display: string }[] } | null;
  sql: string;
  row_count: number;
  refused: string | null;
  skipped_unpriced: number;
  steps: AskStep[];
  focus: AskFocus;
  highlights: AskHighlight[];
};

export type WhatsAppDelivery = "sending" | "accepted" | "sent" | "delivered" | "read" | "failed";

export type WhatsAppOrderItem = {
  name: string;
  name_hi: string;
  qty: string;
  unit: string;
  unit_price: string;
  amount: string;
};

/** A bill that came in on WhatsApp. The sender is masked; no transcript is sent. */
export type WhatsAppOrder = {
  id: string;
  source: "whatsapp";
  sender: string;
  kind: "voice" | "text";
  created_at: string;
  bill_number: number | null;
  items: WhatsAppOrderItem[];
  unpriced: string[];
  total: string;
  customer_name: string;
  delivery: { status: WhatsAppDelivery; error: string; updated_at: string };
  /** needs_info and pending are open for editing; billed is final. */
  status?: WhatsAppOrderStatus;
  question?: string;
  heard?: string;
  lines?: WhatsAppDraftLine[];
  choices?: WhatsAppChoice[];
  blockers?: { kind: "choice" | "price" | "empty"; index: number; name: string }[];
  totals?: { subtotal: string; discount: string; taxable: string; gst: string; round_off: string; payable: string };
  has_pdf?: boolean;
  share_text?: string;
  edited?: boolean;
  /** Revision of an open order. Sent back with each edit so a stale save is refused. */
  rev?: number;
  shop_edited?: boolean;
  customer_reply?: { count: number; text: string; at: string } | null;
  discount_kind?: string;
  discount_value?: string;
};

export type WhatsAppOrderStatus = "needs_info" | "pending" | "billing" | "billed";

export type WhatsAppDraftLine = {
  index: number;
  item_id: number | null;
  name: string;
  name_hi: string;
  qty: string;
  unit: string;
  unit_price: string;
  gst_rate: string;
  amount: string | null;
};

export type WhatsAppCandidate = {
  item_id: number;
  name: string;
  name_hi: string;
  unit: string;
  price: string;
  gst_rate: string;
};

export type WhatsAppChoice = {
  index: number;
  heard: string;
  qty: string;
  unit: string;
  candidates: WhatsAppCandidate[];
};

export type WhatsAppOrdersResponse = {
  orders: WhatsAppOrder[];
  storage: string;
  durable: boolean;
  replies_live: boolean;
  number: string;
};
