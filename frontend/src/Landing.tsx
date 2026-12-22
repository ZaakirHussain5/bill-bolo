import { MicIcon } from "./icons";
import { PRODUCT_NAME } from "./brand";

const features = [
  {
    title: "WhatsApp orders",
    body: "A customer sends a voice note or a text. The shop sees the order, fixes a quantity or a rate, and turns it into a bill.",
  },
  {
    title: "The bill goes back on WhatsApp",
    body: "The customer gets a text bill and a PDF. If the reply fails, the shop can send the same bill again.",
  },
  {
    title: "Voice at the counter",
    body: "Speak a sale in English, Hinglish or Hindi. GST, discounts and a UPI QR stay on the same bill.",
  },
  {
    title: "Books, when you want them",
    body: "Export bills as CSV or Tally XML. Zoho Books, QuickBooks and Odoo can be connected when the shop has its own credentials.",
  },
];

export function Landing() {
  return (
    <div className="min-h-dvh text-ink">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-4">
        <a href="/" className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold tracking-tight">{PRODUCT_NAME}</span>
        </a>
        <a href="/signin" className="grid h-11 place-items-center rounded-full bg-ink px-5 text-[14px] font-semibold text-cream">
          Sign in
        </a>
      </header>
      <main>
        <section className="mx-auto max-w-3xl px-5 pb-14 pt-10 text-center md:pt-16">
          <p className="text-[12px] font-semibold uppercase tracking-[0.18em] text-marigold">WhatsApp billing for Indian shops</p>
          <h1 className="mt-3 text-[40px] font-semibold leading-[1.05] tracking-tight md:text-[64px]">
            The order arrives
            <br />
            on WhatsApp.
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-[18px] leading-relaxed text-ink-soft">
            {PRODUCT_NAME} turns a customer voice note or text into a GST bill the shop can check, edit, and send back.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <a href="/signup" className="grid h-12 place-items-center rounded-full bg-marigold px-6 text-[16px] font-semibold text-ink shadow-mic">
              Open a shop
            </a>
            <a href="/pricing" className="grid h-12 place-items-center rounded-full bg-white px-6 text-[16px] font-semibold shadow-paper">
              See plans
            </a>
          </div>
        </section>
        <section className="mx-auto grid max-w-6xl gap-3 px-5 pb-16 sm:grid-cols-2" aria-label="Features">
          {features.map((feature) => (
            <article key={feature.title} className="rounded-[28px] bg-white p-5 shadow-paper">
              <h2 className="text-[18px] font-semibold">{feature.title}</h2>
              <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">{feature.body}</p>
            </article>
          ))}
        </section>
      </main>
      <footer className="mx-auto flex max-w-6xl gap-4 px-5 pb-10 text-[14px] text-ink-soft">
        <a href="/privacy" className="underline">Privacy</a>
        <a href="/terms" className="underline">Terms</a>
      </footer>
    </div>
  );
}
