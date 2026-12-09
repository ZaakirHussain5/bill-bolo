import { useEffect, useState } from "react";
import { App } from "./App";
import { api } from "./api";

type AuthUser = {
  id: number;
  email: string;
  name: string;
  picture: string;
  plan: string;
  demo: boolean;
};

export function AuthGate() {
  const [user, setUser] = useState<AuthUser | null | undefined>(undefined);
  const [google, setGoogle] = useState(false);

  useEffect(() => {
    void api
      .authConfig()
      .then((config) => setGoogle(config.google))
      .catch(() => setGoogle(false));
    void api
      .me()
      .then(setUser)
      .catch(() => setUser(null));
  }, []);

  if (user === undefined) {
    return <p className="grid min-h-dvh place-items-center text-ink-soft">Opening Bill Bolo…</p>;
  }
  if (!user) return <SignIn google={google} onSignedIn={setUser} />;
  if (!user.plan) return <Pricing onChosen={setUser} />;
  return <App />;
}

function SignIn({ google, onSignedIn }: { google: boolean; onSignedIn: (user: AuthUser) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function demo() {
    setBusy(true);
    setError("");
    try {
      onSignedIn(await api.demoSignIn());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh place-items-center px-5 py-10">
      <div className="w-full max-w-md rounded-[32px] bg-white p-6 shadow-paper">
        <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">Bill Bolo</p>
        <h1 className="mt-2 text-[32px] font-semibold leading-tight tracking-tight">Sign in</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">
          Then pick a plan. The plans are labels only. Nothing is charged.
        </p>
        <div className="mt-6 space-y-3">
          {google ? (
            <a href="/api/auth/google" className="grid h-12 place-items-center rounded-full bg-ink text-[16px] font-semibold text-cream">
              Sign in with Google
            </a>
          ) : (
            <p className="rounded-2xl bg-[#FFF4E2] px-4 py-3 text-[14px] leading-relaxed text-ink" data-testid="google-unconfigured">
              Google sign-in is not set up on this server. The button stays hidden until GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set.
            </p>
          )}
          <button
            type="button"
            onClick={() => void demo()}
            disabled={busy}
            data-testid="demo-signin"
            className="h-12 w-full rounded-full bg-marigold text-[16px] font-semibold text-ink disabled:opacity-50"
          >
            Demo sign-in
          </button>
          <p className="text-[13px] leading-relaxed text-ink-soft">
            Demo sign-in does not use a Google account. It opens a shop called Demo shop on this server.
          </p>
          {error ? <p className="text-[14px] text-[#8C2F28]">{error}</p> : null}
        </div>
        <a href="/" className="mt-6 inline-block text-[14px] font-semibold text-ink-soft">
          Back
        </a>
      </div>
    </div>
  );
}

const plans = [
  {
    id: "free" as const,
    name: "Free",
    price: "₹0",
    points: ["Voice billing in English, Hinglish and Hindi", "GST bill and touch fallback", "Saved on this server while it is awake"],
  },
  {
    id: "pro" as const,
    name: "Pro",
    price: "₹499 / month",
    points: ["Everything in Free", "Bill layouts and 58mm, 80mm and A4 printing", "Discounts and IGST"],
  },
];

function Pricing({ onChosen }: { onChosen: (user: AuthUser) => void }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  async function choose(plan: "free" | "pro") {
    setBusy(plan);
    setError("");
    try {
      onChosen(await api.choosePlan(plan));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the plan");
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="min-h-dvh px-5 py-10">
      <div className="mx-auto max-w-3xl">
        <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">Signup</p>
        <h1 className="mt-2 text-[36px] font-semibold tracking-tight">Pick a plan</h1>
        <p className="mt-3 max-w-xl rounded-2xl bg-[#FFF4E2] px-4 py-3 text-[15px] leading-relaxed" data-testid="pricing-notice">
          Display only. No payment is taken, and both plans open the full demo. The choice is saved so this signup step can be shown.
        </p>
        <div className="mt-6 grid gap-3 md:grid-cols-2">
          {plans.map((plan) => (
            <article key={plan.id} className="flex flex-col rounded-[28px] bg-white p-5 shadow-paper">
              <h2 className="text-[22px] font-semibold">{plan.name}</h2>
              <p className="mt-1 text-[28px] font-semibold text-marigold">{plan.price}</p>
              <ul className="mt-3 flex-1 space-y-2 text-[15px] text-ink-soft">
                {plan.points.map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
              <button
                type="button"
                disabled={busy !== ""}
                onClick={() => void choose(plan.id)}
                data-testid={`plan-${plan.id}`}
                className={`mt-5 h-12 rounded-full text-[16px] font-semibold ${plan.id === "pro" ? "bg-ink text-cream" : "bg-marigold text-ink"}`}
              >
                {busy === plan.id ? "Saving…" : `Continue with ${plan.name}`}
              </button>
            </article>
          ))}
        </div>
        {error ? <p className="mt-4 text-[14px] text-[#8C2F28]">{error}</p> : null}
      </div>
    </div>
  );
}
