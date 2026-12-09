import { MicIcon } from "./icons";

const features = [
  {
    title: "Voice billing",
    body: "Speak a sale in English, Hinglish or Hindi. The bill is built from the catalogue, and the recognised words are not shown on screen.",
  },
  {
    title: "GST the way the counter works",
    body: "Prices include GST unless you switch a bill to exclusive. CGST and SGST split the tax. IGST is used when the customer is in another state, or when you choose it.",
  },
  {
    title: "Discounts before tax",
    body: "A percent or a flat rupee amount comes off the bill before GST. A line can take its own percent. Say “paanch percent discount” or “20 rupaye discount”.",
  },
  {
    title: "Touch, when voice fails",
    body: "If the microphone is blocked, the browser has no speech recognition, or the result is empty or uncertain, search the catalogue or tap a chip. Correct the words only after voice fails.",
  },
  {
    title: "Layouts and printing",
    body: "Set the shop name, address, GSTIN and footer. Print on thermal 58mm, thermal 80mm or A4. The preview is the page that prints.",
  },
  {
    title: "On the counter",
    body: "Quantity steppers, a tap to change a rate, and swipe to remove a line. If the network drops, the open bill stays on the device.",
  },
];

const steps = [
  { n: "1", title: "Speak", body: "Tap the mic and say the items, in English, Hinglish or Hindi. Pause, and the line is added." },
  { n: "2", title: "Check", body: "Fix a quantity by voice, or by hand. Add a customer, a discount and the tax treatment if you need them." },
  { n: "3", title: "Send", body: "Share on WhatsApp, show a UPI QR, or print. The payable is the grand total rounded to the rupee." },
];

export function Landing() {
  return (
    <div className="min-h-dvh text-ink">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-4">
        <a href="/" className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold tracking-tight">Bill Bolo</span>
        </a>
        <a href="/app" className="grid h-11 place-items-center rounded-full bg-ink px-5 text-[14px] font-semibold text-cream">
          Open the app
        </a>
      </header>

      <main>
        <section className="mx-auto max-w-3xl px-5 pb-16 pt-10 text-center md:pt-16">
          <p className="text-[12px] font-semibold uppercase tracking-[0.18em] text-marigold">For Indian shopkeepers</p>
          <h1 className="mt-3 text-[40px] font-semibold leading-[1.05] tracking-tight md:text-[64px]">
            Speak the sale.
            <br />
            The GST bill is ready.
          </h1>
          <p className="mx-auto mt-5 max-w-xl text-[18px] leading-relaxed text-ink-soft">
            Bill Bolo turns a spoken kirana sale into an itemised bill. It works in English, Hinglish and Hindi, and it stays usable when the microphone does not.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <a href="/app" className="grid h-12 place-items-center rounded-full bg-marigold px-6 text-[16px] font-semibold text-ink shadow-mic">
              Start a bill
            </a>
            <a href="#how" className="grid h-12 place-items-center rounded-full bg-white px-6 text-[16px] font-semibold shadow-paper">
              How it works
            </a>
          </div>
        </section>

        <section className="mx-auto grid max-w-6xl gap-3 px-5 pb-16 sm:grid-cols-2 lg:grid-cols-3" aria-label="Features">
          {features.map((feature) => (
            <article key={feature.title} className="rounded-[28px] bg-white p-5 shadow-paper">
              <h2 className="text-[18px] font-semibold">{feature.title}</h2>
              <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">{feature.body}</p>
            </article>
          ))}
        </section>

        <section id="how" className="mx-auto max-w-6xl px-5 pb-16">
          <h2 className="text-[28px] font-semibold tracking-tight">How it works</h2>
          <ol className="mt-4 grid gap-3 md:grid-cols-3">
            {steps.map((step) => (
              <li key={step.n} className="rounded-[28px] bg-ink p-5 text-cream">
                <p className="text-[13px] font-semibold text-marigold">Step {step.n}</p>
                <p className="mt-2 text-[22px] font-semibold">{step.title}</p>
                <p className="mt-2 text-[15px] leading-relaxed text-cream/80">{step.body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="mx-auto max-w-6xl px-5 pb-16">
          <div className="rounded-[32px] bg-ink p-6 text-cream md:p-8">
            <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">On WhatsApp</p>
            <h2 className="mt-2 text-[26px] font-semibold tracking-tight">Voice-note billing works</h2>
            <p className="mt-2 max-w-2xl text-[16px] leading-relaxed text-cream/80">
              Send a voice note to the Bill Bolo number. It is transcribed, priced with the shop catalogue and GST, and sent back as a message and a PDF. If a quantity or a price is missing, it asks once or twice, in English, Hinglish or Hindi. A customer or a discount is added when you say it.
            </p>
          </div>
        </section>

        <section className="mx-auto max-w-3xl px-5 pb-20 text-center">
          <h2 className="text-[32px] font-semibold tracking-tight">Open the counter.</h2>
          <p className="mt-2 text-[16px] text-ink-soft">
            Demo sign-in opens the counter without a Google account. No payment is taken. The catalogue is a kirana sample.
          </p>
          <a href="/app" className="mt-6 inline-grid h-12 place-items-center rounded-full bg-ink px-6 text-[16px] font-semibold text-cream">
            Open Bill Bolo
          </a>
        </section>
      </main>

      <footer className="border-t border-ink/10 px-5 py-6 text-center text-[13px] text-ink-soft">
        <p>Bill Bolo · voice billing for a shop counter</p>
        <p className="mt-2 flex flex-wrap items-center justify-center gap-x-4 gap-y-1">
          <a className="underline" href="/privacy">
            Privacy
          </a>
          <a className="underline" href="/terms">
            Terms
          </a>
        </p>
      </footer>
    </div>
  );
}
