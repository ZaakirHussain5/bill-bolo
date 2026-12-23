import { useEffect, useState, type FormEvent } from "react";
import { PRODUCT_NAME } from "./brand";

type Provider = {
  id: string;
  name: string;
  status: string;
  summary: string;
  needs: string[];
  connected: boolean;
};

export function Setup() {
  const [shopName, setShopName] = useState("");
  const [phone, setPhone] = useState("");
  const [numberId, setNumberId] = useState("");
  const [display, setDisplay] = useState("");
  const [csv, setCsv] = useState("");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void fetch("/api/auth/me").then(async (res) => {
      if (res.status === 401) {
        window.location.href = "/signin";
        return;
      }
      const me = await res.json();
      setShopName(me.shop_name || "");
      setPhone(me.shop_phone || "");
    });
    void fetch("/api/shop/whatsapp").then(async (res) => {
      if (!res.ok) return;
      const body = await res.json();
      setNumberId(body.phone_number_id || "");
      setDisplay(body.display_number || "");
    });
    void fetch("/api/integrations").then(async (res) => {
      if (!res.ok) return;
      setProviders((await res.json()).providers || []);
    });
  }, []);

  async function saveShop(event: FormEvent) {
    event.preventDefault();
    setError("");
    const res = await fetch("/api/shop/onboard", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shop_name: shopName, shop_phone: phone }),
    });
    if (!res.ok) {
      setError("Could not save the shop.");
      return;
    }
    setNotice("Shop saved.");
  }

  async function linkWhatsApp(event: FormEvent) {
    event.preventDefault();
    setError("");
    const res = await fetch("/api/shop/whatsapp", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone_number_id: numberId, display_number: display }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(typeof body.detail === "string" ? body.detail : "Could not link WhatsApp.");
      return;
    }
    setNotice("WhatsApp number linked. Incoming orders for that number stay on this shop.");
  }

  async function importCsv(event: FormEvent) {
    event.preventDefault();
    setError("");
    const res = await fetch("/api/catalogue/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(typeof body.detail === "string" ? body.detail : "Could not import the catalogue.");
      return;
    }
    setNotice(`Catalogue updated: ${body.added} added, ${body.updated} updated.`);
  }

  return (
    <div className="min-h-dvh px-5 py-8 text-ink">
      <div className="mx-auto max-w-3xl space-y-4">
        <div className="flex items-center justify-between">
          <h1 className="text-[32px] font-semibold tracking-tight">Set up {PRODUCT_NAME}</h1>
          <a href="/app" className="text-[14px] font-semibold underline">Open the shop</a>
        </div>
        {notice ? <p className="rounded-2xl bg-[#E5F4EC] px-4 py-3 text-[14px]">{notice}</p> : null}
        {error ? <p className="rounded-2xl bg-[#F8E6E3] px-4 py-3 text-[14px] text-[#8C2F28]">{error}</p> : null}

        <form onSubmit={(event) => void saveShop(event)} className="rounded-[28px] bg-white p-5 shadow-paper">
          <h2 className="text-[20px] font-semibold">Shop</h2>
          <label className="mt-3 block text-[14px] font-semibold">
            Shop name
            <input value={shopName} onChange={(event) => setShopName(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          <label className="mt-3 block text-[14px] font-semibold">
            Shop phone
            <input value={phone} onChange={(event) => setPhone(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          <button type="submit" className="mt-4 h-12 rounded-full bg-marigold px-5 text-[15px] font-semibold">Save shop</button>
        </form>

        <form onSubmit={(event) => void linkWhatsApp(event)} className="rounded-[28px] bg-white p-5 shadow-paper">
          <h2 className="text-[20px] font-semibold">WhatsApp</h2>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">
            Customers order on the shop WhatsApp number. Paste the phone number ID from Meta, not the dialled number. The webhook path is /api/whatsapp/webhook. The owner sets the Meta app; this screen only records which shop owns the number.
          </p>
          <label className="mt-3 block text-[14px] font-semibold">
            Phone number ID
            <input value={numberId} onChange={(event) => setNumberId(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          <label className="mt-3 block text-[14px] font-semibold">
            Number customers dial
            <input value={display} onChange={(event) => setDisplay(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          <button type="submit" className="mt-4 h-12 rounded-full bg-ink px-5 text-[15px] font-semibold text-cream">Link WhatsApp</button>
        </form>

        <form onSubmit={(event) => void importCsv(event)} className="rounded-[28px] bg-white p-5 shadow-paper">
          <h2 className="text-[20px] font-semibold">Catalogue</h2>
          <p className="mt-2 text-[15px] text-ink-soft">A new shop starts with a kirana list. Paste a CSV with name and price to add your own.</p>
          <textarea value={csv} onChange={(event) => setCsv(event.target.value)} rows={5} className="mt-3 w-full rounded-2xl bg-[#F6F1E8] p-3 text-[16px]" placeholder="name,price,unit,gst_rate" />
          <button type="submit" className="mt-3 h-12 rounded-full bg-white px-5 text-[15px] font-semibold shadow-paper">Import CSV</button>
        </form>

        <section className="rounded-[28px] bg-white p-5 shadow-paper">
          <h2 className="text-[20px] font-semibold">Accounting</h2>
          <p className="mt-2 text-[15px] text-ink-soft">CSV and Tally XML download now. Other platforms wait until the shop has its own credentials. Nothing is sent to a live account from this setup.</p>
          <ul className="mt-4 space-y-3">
            {providers.map((provider) => (
              <li key={provider.id} className="rounded-2xl bg-[#F6F1E8] p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold">{provider.name}</p>
                    <p className="mt-1 text-[14px] text-ink-soft">{provider.summary}</p>
                  </div>
                  <span className="shrink-0 text-[12px] font-semibold uppercase tracking-wide text-ink-soft">
                    {provider.status === "ready" ? "Ready" : provider.status === "credentials" ? "Needs credentials" : "Coming soon"}
                  </span>
                </div>
                {provider.status === "ready" ? (
                  <a href={`/api/integrations/${provider.id}/export`} className="mt-3 inline-block text-[14px] font-semibold underline">
                    Download
                  </a>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
