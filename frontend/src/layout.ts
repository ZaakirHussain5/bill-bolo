/** Shop bill layout. The logo stays on the device; the text is also stored by the API. */

export type Paper = "58" | "80" | "a4";
export type LayoutField = "businessName" | "address" | "phone" | "gstin" | "footer";

export type LayoutSettings = {
  businessName: string;
  address: string;
  phone: string;
  gstin: string;
  footer: string;
  showLogo: boolean;
  showAddress: boolean;
  showPhone: boolean;
  showGstin: boolean;
  showFooter: boolean;
  paper: Paper;
  logoDataUrl: string;
};

export const LAYOUT_KEY = "billbolo.layout.v1";

export const defaultLayout = (): LayoutSettings => ({
  businessName: "",
  address: "",
  phone: "",
  gstin: "",
  footer: "Thank you, visit again",
  showLogo: true,
  showAddress: true,
  showPhone: true,
  showGstin: true,
  showFooter: true,
  paper: "a4",
  logoDataUrl: "",
});

export function paperClass(paper: Paper): string {
  if (paper === "58") return "paper-58";
  if (paper === "80") return "paper-80";
  return "paper-a4";
}

export function paperWidth(paper: Paper): string {
  if (paper === "58") return "58mm";
  if (paper === "80") return "80mm";
  return "210mm";
}

function asBool(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}

export function layoutFrom(raw: unknown, base: LayoutSettings = defaultLayout()): LayoutSettings {
  const data = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const paper = data.paper === "58" || data.paper === "80" || data.paper === "a4" ? data.paper : base.paper;
  const text = (key: keyof LayoutSettings, limit: number, fallback: string) => {
    const value = data[key];
    if (typeof value !== "string") return fallback;
    return value.slice(0, limit);
  };
  return {
    businessName: text("businessName", 80, base.businessName),
    address: text("address", 240, base.address),
    phone: text("phone", 20, base.phone),
    gstin: text("gstin", 15, base.gstin).toUpperCase(),
    footer: text("footer", 160, base.footer),
    showLogo: asBool(data.showLogo, base.showLogo),
    showAddress: asBool(data.showAddress, base.showAddress),
    showPhone: asBool(data.showPhone, base.showPhone),
    showGstin: asBool(data.showGstin, base.showGstin),
    showFooter: asBool(data.showFooter, base.showFooter),
    paper,
    logoDataUrl: typeof data.logoDataUrl === "string" ? data.logoDataUrl : base.logoDataUrl,
  };
}

export function readLayout(): LayoutSettings {
  try {
    const raw = localStorage.getItem(LAYOUT_KEY);
    if (!raw) return defaultLayout();
    return layoutFrom(JSON.parse(raw));
  } catch {
    return defaultLayout();
  }
}

export function writeLayout(layout: LayoutSettings): void {
  try {
    localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
  } catch {
    /* a large logo can exceed the quota; the preview still holds it */
  }
}

/** Text fields the server can keep. The logo never leaves the device. */
export function layoutPayload(layout: LayoutSettings): Omit<LayoutSettings, "logoDataUrl"> {
  const { logoDataUrl: _logo, ...rest } = layout;
  return rest;
}
