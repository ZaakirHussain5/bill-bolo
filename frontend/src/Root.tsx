import { App } from "./App";
import { Privacy } from "./Privacy";
import { Terms } from "./Terms";

/** The counter is the app. Privacy and terms stay on their own paths. */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/privacy") return <Privacy />;
  if (path === "/terms") return <Terms />;
  return <App />;
}
