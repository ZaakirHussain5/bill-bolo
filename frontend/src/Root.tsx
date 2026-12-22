import { useEffect, useState } from "react";
import { App } from "./App";
import { AuthScreen } from "./Auth";
import { Landing } from "./Landing";
import { Pricing } from "./Pricing";
import { Privacy } from "./Privacy";
import { Setup } from "./Setup";
import { Terms } from "./Terms";

/** Marketing pages are public. The shop, after sign-in, lives at /app. */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return <Landing />;
  if (path === "/pricing") return <Pricing />;
  if (path === "/signin") return <AuthScreen mode="signin" />;
  if (path === "/signup") return <AuthScreen mode="signup" />;
  if (path === "/privacy") return <Privacy />;
  if (path === "/terms") return <Terms />;
  if (path === "/setup") return <Setup />;
  return <Gate />;
}

function Gate() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    void fetch("/api/auth/me")
      .then((res) => {
        if (res.status === 401) {
          window.location.replace("/signin");
          return;
        }
        setReady(true);
      })
      .catch(() => window.location.replace("/signin"));
  }, []);
  if (!ready) return <p className="grid min-h-dvh place-items-center text-ink-soft">Opening the shop…</p>;
  return <App />;
}
