import { Admin } from "./Admin";
import { Home } from "./Home";
import { Privacy } from "./Privacy";
import { Terms } from "./Terms";

/** Shop owners use WhatsApp. The website is the admin screen and the legal pages. */
export function Root() {
  const path = window.location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/privacy") return <Privacy />;
  if (path === "/terms") return <Terms />;
  if (path === "/admin") return <Admin />;
  return <Home />;
}
