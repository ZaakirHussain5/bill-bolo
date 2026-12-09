import { App } from "./App";
import { Landing } from "./Landing";

/** The marketing page is /. The counter lives at /app (and any other path, so old links still open it). */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/") return <Landing />;
  return <App />;
}
