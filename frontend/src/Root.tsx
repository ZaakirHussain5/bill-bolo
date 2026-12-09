import { AuthGate } from "./Auth";
import { Landing } from "./Landing";
import { Privacy } from "./Privacy";
import { Terms } from "./Terms";

/** The marketing page is /. The counter, after sign-in, lives at /app. */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return <Landing />;
  if (path === "/privacy") return <Privacy />;
  if (path === "/terms") return <Terms />;
  return <AuthGate />;
}
