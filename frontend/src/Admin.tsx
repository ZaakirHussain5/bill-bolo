import { useEffect, useState, type FormEvent } from "react";
import { PRODUCT_NAME } from "./brand";

type Customer = {
  phone: string;
  name: string;
  lang: string;
  joined_at: string;
  bills_used: number;
  free_limit: number;
  trial: string;
};

type Activity = { id: number; phone: string; created_at: string; kind: string; detail: string };

export function Admin() {
  const [ready, setReady] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [grantPhone, setGrantPhone] = useState("");

  async function load() {
    const people = await fetch("/api/admin/customers");
    if (people.status === 401) {
      setReady(false);
      return;
    }
    if (!people.ok) {
      setError("Could not load customers.");
      return;
    }
    setCustomers((await people.json()).customers || []);
    const log = await fetch("/api/admin/activity");
    if (log.ok) setActivity((await log.json()).activity || []);
    setReady(true);
  }

  useEffect(() => {
    void load();
  }, []);

  async function login(event: FormEvent) {
    event.preventDefault();
    setError("");
    const res = await fetch("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(typeof body.detail === "string" ? body.detail : "Could not sign in");
      return;
    }
    await load();
  }

  async function grant(phone: string) {
    const res = await fetch("/api/admin/grant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone, extra: 5 }),
    });
    if (!res.ok) {
      setError("Could not grant more bills.");
      return;
    }
    await load();
  }

  if (!ready) {
    return (
      <div className="grid min-h-dvh place-items-center px-5">
        <form onSubmit={(event) => void login(event)} className="w-full max-w-md rounded-[32px] bg-white p-6 shadow-paper">
          <p className="text-[12px] font-semibold uppercase tracking-[0.16em] text-marigold">{PRODUCT_NAME}</p>
          <h1 className="mt-2 text-[32px] font-semibold tracking-tight">Admin</h1>
          <p className="mt-2 text-[15px] text-ink-soft">Beta customers and chat activity. Shop owners do not use this screen.</p>
          <label className="mt-5 block text-[14px] font-semibold">
            Email
            <input value={email} onChange={(event) => setEmail(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          <label className="mt-3 block text-[14px] font-semibold">
            Password
            <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} className="mt-1 h-12 w-full rounded-2xl bg-[#F6F1E8] px-4 text-[16px] font-normal" />
          </label>
          {error ? <p className="mt-3 text-[14px] text-[#8C2F28]">{error}</p> : null}
          <button type="submit" className="mt-4 h-12 w-full rounded-full bg-ink text-[16px] font-semibold text-cream">Sign in</button>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-dvh px-5 py-8 text-ink">
      <div className="mx-auto max-w-6xl">
        <h1 className="text-[32px] font-semibold tracking-tight">Beta customers</h1>
        <p className="mt-2 text-[15px] text-ink-soft">Each row is one WhatsApp phone. The first 5 confirmed bills are free.</p>
        {error ? <p className="mt-3 text-[14px] text-[#8C2F28]">{error}</p> : null}
        <div className="mt-5 overflow-x-auto rounded-[28px] bg-white shadow-paper">
          <table className="w-full text-left text-[14px]">
            <thead className="text-ink-soft">
              <tr>
                <th className="px-4 py-3 font-semibold">Phone</th>
                <th className="px-4 py-3 font-semibold">Name</th>
                <th className="px-4 py-3 font-semibold">Language</th>
                <th className="px-4 py-3 font-semibold">Joined</th>
                <th className="px-4 py-3 font-semibold">Bills</th>
                <th className="px-4 py-3 font-semibold">Trial</th>
                <th className="px-4 py-3 font-semibold"></th>
              </tr>
            </thead>
            <tbody>
              {customers.length === 0 ? (
                <tr>
                  <td className="px-4 py-6 text-ink-soft" colSpan={7}>No beta customers yet. They appear after someone sends hi on WhatsApp.</td>
                </tr>
              ) : null}
              {customers.map((row) => (
                <tr key={row.phone} className="border-t border-ink/5">
                  <td className="px-4 py-3">{row.phone}</td>
                  <td className="px-4 py-3">{row.name || "—"}</td>
                  <td className="px-4 py-3">{row.lang || "—"}</td>
                  <td className="px-4 py-3">{row.joined_at}</td>
                  <td className="px-4 py-3">{row.bills_used} / {row.free_limit}</td>
                  <td className="px-4 py-3">{row.trial === "open" ? "Open" : "Ended"}</td>
                  <td className="px-4 py-3">
                    <button type="button" onClick={() => void grant(row.phone)} className="h-10 rounded-full bg-[#F6F1E8] px-3 text-[13px] font-semibold">
                      Give 5 more
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 flex gap-2">
          <input value={grantPhone} onChange={(event) => setGrantPhone(event.target.value)} placeholder="Phone" className="h-12 flex-1 rounded-2xl bg-white px-4 shadow-paper" />
          <button type="button" onClick={() => void grant(grantPhone)} className="h-12 rounded-full bg-marigold px-4 font-semibold">Give 5 bills</button>
        </div>

        <h2 className="mt-10 text-[24px] font-semibold">Activity</h2>
        <ul className="mt-4 space-y-2">
          {activity.length === 0 ? <li className="rounded-2xl bg-white px-4 py-4 text-[14px] text-ink-soft shadow-paper">No chat activity yet.</li> : null}
          {activity.map((row) => (
            <li key={row.id} className="rounded-2xl bg-white px-4 py-3 shadow-paper">
              <p className="text-[12px] font-semibold uppercase tracking-wide text-ink-soft">{row.kind} · {row.phone} · {row.created_at}</p>
              <p className="mt-1 whitespace-pre-wrap text-[14px]">{row.detail}</p>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
