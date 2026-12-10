import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "./api";
import { useLang } from "./i18n";
import { layoutPayload, paperWidth, writeLayout, type LayoutField, type LayoutSettings, type Paper } from "./layout";
import { Receipt } from "./Receipt";
import type { Bill } from "./types";

const PAPERS: { id: Paper; label: string }[] = [
  { id: "58", label: "Thermal 58mm" },
  { id: "80", label: "Thermal 80mm" },
  { id: "a4", label: "A4" },
];

export function LayoutEditor({
  layout,
  bill,
  onChange,
}: {
  layout: LayoutSettings;
  bill: Bill | null;
  onChange: (next: LayoutSettings) => void;
}) {
  const { t } = useLang();
  const [saved, setSaved] = useState(true);
  const skipSave = useRef(true);
  const refs = {
    businessName: useRef<HTMLInputElement>(null),
    address: useRef<HTMLTextAreaElement>(null),
    phone: useRef<HTMLInputElement>(null),
    gstin: useRef<HTMLInputElement>(null),
    footer: useRef<HTMLInputElement>(null),
  };
  const preview = bill && bill.lines.length > 0 ? bill : sampleBill();
  const sample = !bill || bill.lines.length === 0;

  useEffect(() => {
    if (skipSave.current) {
      skipSave.current = false;
      return;
    }
    writeLayout(layout);
    const timer = window.setTimeout(() => {
      void api
        .saveLayout(layoutPayload(layout))
        .then(() => setSaved(true))
        .catch(() => setSaved(false));
    }, 350);
    return () => window.clearTimeout(timer);
  }, [layout]);

  function patch(partial: Partial<LayoutSettings>) {
    setSaved(false);
    onChange({ ...layout, ...partial });
  }

  function focus(field: LayoutField) {
    refs[field].current?.focus();
  }

  async function onLogo(file: File | undefined) {
    if (!file) return;
    const url = await shrinkImage(file);
    patch({ logoDataUrl: url, showLogo: true });
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-28 md:px-6 lg:px-8" data-testid="layout-editor">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-ink-soft">{t.layoutKicker}</p>
          <h2 className="text-[22px] font-semibold">{t.layoutTitle}</h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[13px] text-ink-soft" data-testid="layout-saved">
            <span className={`mr-1 inline-block h-2 w-2 rounded-full ${saved ? "bg-[#0E6B4E]" : "bg-marigold"}`} />
            {saved ? t.layoutSaved : t.layoutSaving}
          </span>
          <button
            type="button"
            onClick={() => window.print()}
            disabled={sample}
            className="h-11 rounded-full bg-ink px-4 text-[14px] font-semibold text-cream disabled:opacity-40"
          >
            {t.print}
          </button>
        </div>
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(280px,380px)_minmax(0,1fr)]">
        <form className="space-y-4 rounded-[28px] bg-white p-4 shadow-paper" onSubmit={(event) => event.preventDefault()}>
          <fieldset>
            <legend className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{t.branding}</legend>
            <div className="mt-2 flex items-center gap-3">
              <div className="grid h-16 w-16 place-items-center overflow-hidden rounded-2xl bg-[#FFF4E2]">
                {layout.logoDataUrl ? <img src={layout.logoDataUrl} alt="" className="h-full w-full object-contain" /> : <span className="text-[22px]">⌂</span>}
              </div>
              <div className="flex gap-2">
                <label className="grid h-11 cursor-pointer place-items-center rounded-full bg-ink px-4 text-[14px] font-semibold text-cream">
                  {t.replaceLogo}
                  <input
                    type="file"
                    accept="image/*"
                    className="sr-only"
                    onChange={(event) => void onLogo(event.target.files?.[0])}
                  />
                </label>
                {layout.logoDataUrl ? (
                  <button type="button" onClick={() => patch({ logoDataUrl: "" })} className="h-11 rounded-full px-3 text-[14px] font-semibold text-ink-soft">
                    {t.removeLogo}
                  </button>
                ) : null}
              </div>
            </div>
          </fieldset>
          <Field label={t.businessName}>
            <input ref={refs.businessName} value={layout.businessName} onChange={(event) => patch({ businessName: event.target.value })} className={inputClass} data-testid="layout-name" />
          </Field>
          <Field label={t.address}>
            <textarea ref={refs.address} value={layout.address} onChange={(event) => patch({ address: event.target.value })} rows={2} className={`${inputClass} h-auto py-2`} />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label={t.customerPhone}>
              <input ref={refs.phone} value={layout.phone} onChange={(event) => patch({ phone: event.target.value })} inputMode="tel" className={inputClass} />
            </Field>
            <Field label={t.customerGstin}>
              <input
                ref={refs.gstin}
                value={layout.gstin}
                onChange={(event) => patch({ gstin: event.target.value.toUpperCase() })}
                className={inputClass}
                spellCheck={false}
              />
            </Field>
          </div>
          <Field label={t.footerNote}>
            <input ref={refs.footer} value={layout.footer} onChange={(event) => patch({ footer: event.target.value })} className={inputClass} />
          </Field>
          <fieldset>
            <legend className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{t.showOnBill}</legend>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Toggle label={t.logo} checked={layout.showLogo} onChange={(showLogo) => patch({ showLogo })} />
              <Toggle label={t.address} checked={layout.showAddress} onChange={(showAddress) => patch({ showAddress })} />
              <Toggle label={t.customerPhone} checked={layout.showPhone} onChange={(showPhone) => patch({ showPhone })} />
              <Toggle label={t.customerGstin} checked={layout.showGstin} onChange={(showGstin) => patch({ showGstin })} />
              <Toggle label={t.footerNote} checked={layout.showFooter} onChange={(showFooter) => patch({ showFooter })} />
            </div>
          </fieldset>
          <fieldset>
            <legend className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-soft">{t.paper}</legend>
            <div className="mt-2 grid grid-cols-3 gap-1 rounded-full bg-cream p-1">
              {PAPERS.map((paper) => (
                <button
                  key={paper.id}
                  type="button"
                  onClick={() => patch({ paper: paper.id })}
                  className={`h-11 rounded-full px-1 text-[12px] font-semibold ${layout.paper === paper.id ? "bg-ink text-cream" : "text-ink-soft"}`}
                  data-testid={`paper-${paper.id}`}
                >
                  {paper.label}
                </button>
              ))}
            </div>
          </fieldset>
        </form>
        <div className="rounded-[28px] bg-[#F3EBDD] p-4 md:p-6">
          <p className="mb-3 text-center text-[12px] font-semibold uppercase tracking-[0.14em] text-ink-soft">
            {sample ? t.samplePreview : t.livePreview}
          </p>
          <div className="mx-auto overflow-x-auto">
            <div
              className="mx-auto rounded-lg bg-white p-4 shadow-paper"
              style={{ width: `min(100%, ${paperWidth(layout.paper)})` }}
              data-testid="layout-preview"
            >
              <Receipt bill={preview} layout={layout} onEdit={focus} />
            </div>
          </div>
          <p className="mt-3 text-center text-[12px] text-ink-soft">{t.clickToEdit}</p>
        </div>
      </div>
    </div>
  );
}

const inputClass = "mt-1 h-11 w-full rounded-xl border border-ink/15 bg-cream px-3 text-[16px] outline-none focus:border-marigold";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-[12px] font-semibold text-ink-soft">
      {label}
      {children}
    </label>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className="flex min-h-11 items-center gap-2 text-[14px] font-medium text-ink">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} className="h-4 w-4 accent-[#1F2A4D]" />
      {label}
    </label>
  );
}

function shrinkImage(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("logo"));
    reader.onload = () => {
      const image = new Image();
      image.onload = () => {
        const scale = Math.min(1, 256 / Math.max(image.width, image.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(image.width * scale));
        canvas.height = Math.max(1, Math.round(image.height * scale));
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve(String(reader.result || ""));
          return;
        }
        ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      image.onerror = () => reject(new Error("logo"));
      image.src = String(reader.result || "");
    };
    reader.readAsDataURL(file);
  });
}

function sampleBill(): Bill {
  return {
    id: 2,
    created_at: "",
    day_label: "9 Dec 2026",
    time_label: "10:00 AM",
    status: "open",
    customer: { name: "", phone: "", gstin: "", state: "" },
    lines: [
      line(1, "Aashirvaad Atta", "आटा", "2", "kg", "42.00", "5", "84.00"),
      line(2, "Parle-G", "", "1", "packet", "10.00", "18", "10.00"),
      line(3, "Amul Taaza Milk", "अमूल दूध", "3", "packet", "28.00", "5", "84.00"),
    ],
    subtotal: "178.00",
    discount_total: "0.00",
    discount_kind: "",
    discount_value: "0",
    gst_mode: "inclusive",
    tax_split: "auto",
    tax_split_applied: "cgst_sgst",
    shop_state: "",
    taxable_total: "168.47",
    cgst_total: "4.77",
    sgst_total: "4.76",
    igst_total: "0.00",
    gross_total: "178.00",
    round_off: "0.00",
    payable: "178.00",
    payable_rupees: 178,
    breakup: [],
    upi_uri: null,
    qr_svg: null,
    whatsapp_url: null,
    missing_rates: 0,
    missing_names: [],
    ready: true,
    whatsapp_text: "",
    speech_total: "",
  };
}

function line(
  id: number,
  name: string,
  nameHi: string,
  qty: string,
  unit: string,
  price: string,
  gst: string,
  gross: string,
): Bill["lines"][number] {
  return {
    id,
    item_id: id,
    name,
    name_hi: nameHi,
    qty,
    unit,
    unit_price: price,
    gst_rate: gst,
    heard: "",
    needs_rate: false,
    discount_kind: "",
    discount_value: "0",
    gross,
  };
}
