import { PRODUCT_NAME } from "./brand";

const plans = [
  { name: "Free", price: "₹0", points: ["Counter billing", "Catalogue and history", "CSV export"] },
  { name: "Shop", price: "₹499 / month", points: ["WhatsApp orders and bill replies", "Pending-order editing", "Reports and print layouts"] },
  { name: "Counter", price: "₹999 / month", points: ["Everything in Shop", "Talk to your sales", "Accounting export"] },
];

export function Pricing() {
  return (
    <div className="min-h-dvh px-5 py-10 text-ink">
      <div className="mx-auto max-w-5xl">
        <a href="/" className="text-[14px] font-semibold underline">{PRODUCT_NAME}</a>
        <h1 className="mt-4 text-[36px] font-semibold tracking-tight">Plans</h1>
        <p className="mt-3 max-w-2xl rounded-2xl bg-[#FFF4E2] px-4 py-3 text-[15px] leading-relaxed">
          Prices are for planning. This build does not take a payment. A new shop starts on a 14-day trial.
        </p>
        <div className="mt-6 grid gap-3 md:grid-cols-3">
          {plans.map((plan) => (
            <article key={plan.name} className="rounded-[28px] bg-white p-5 shadow-paper">
              <h2 className="text-[22px] font-semibold">{plan.name}</h2>
              <p className="mt-1 text-[28px] font-semibold text-marigold">{plan.price}</p>
              <ul className="mt-3 space-y-2 text-[15px] text-ink-soft">
                {plan.points.map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
            </article>
          ))}
        </div>
        <a href="/signup" className="mt-6 inline-grid h-12 place-items-center rounded-full bg-ink px-6 text-[16px] font-semibold text-cream">
          Start the trial
        </a>
      </div>
    </div>
  );
}
