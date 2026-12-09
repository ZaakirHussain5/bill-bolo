import { AuthGate } from "./Auth";
import { Landing } from "./Landing";

/** The marketing page is /. The counter, after sign-in, lives at /app. */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return <Landing />;
  return <AuthGate />;
}
