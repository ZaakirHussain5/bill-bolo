import { useState, type FormEvent } from "react";
import { PRODUCT_NAME } from "./brand";
import { MicIcon } from "./icons";

type Mode = "signin" | "signup";

export function AuthScreen({ mode }: { mode: Mode }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shopName, setShopName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const path = mode === "signup" ? "/api/auth/signup" : "/api/auth/login";
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, shop_name: shopName, name: shopName }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Could not sign in");
      window.location.href = body.onboarded ? "/app" : "/setup";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-dvh place-items-center px-5 py-10">
      <form onSubmit={(event) => void submit(event)} className="w-full max-w-md rounded-[32px] bg-white p-6 shadow-paper">
        <a href="/" className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-2xl bg-marigold text-ink shadow-mic">
            <MicIcon />
          </span>
          <span className="text-[18px] font-semibold">{PRODUCT_NAME}</span>
        </a>
        <h1 className="mt-5 text-[32px] font-semibold tracking-tight">{mode === "signup" ? "Open your shop" : "Sign in"}</h1>
        <p className="mt-2 text-[15px] leading-relaxed text-ink-soft">
          Each shop keeps its own orders, bills and catalogue.
        </p>
        <div className="mt-5 space-y-3">
          {mode === "signup" ? (
            <label className="block text-[14px] font-semibold">
              Shop name
              <input
                value={shopName}
                onChange={(event) => setShopName(event.target.value)}
                className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal"
                required
              />
            </label>
          ) : null}
          <label className="block text-[14px] font-semibold">
            Email
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal"
              required
              autoComplete="email"
            />
          </label>
          <label className="block text-[14px] font-semibold">
            Password
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal"
              required
              minLength={8}
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
            />
          </label>
          {error ? <p className="text-[14px] text-[#8C2F28]">{error}</p> : null}
          <button type="submit" disabled={busy} className="h-12 w-full rounded-full bg-marigold text-[16px] font-semibold text-ink disabled:opacity-50">
            {busy ? "Please wait…" : mode === "signup" ? "Create shop" : "Sign in"}
          </button>
        </div>
        <p className="mt-4 text-[14px] text-ink-soft">
          {mode === "signup" ? (
            <>
              Already have a shop? <a href="/signin" className="font-semibold text-ink underline">Sign in</a>
            </>
          ) : (
            <>
              New shop? <a href="/signup" className="font-semibold text-ink underline">Open one</a>
            </>
          )}
        </p>
      </form>
    </div>
  );
}
