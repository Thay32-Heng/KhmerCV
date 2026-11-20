/**
 * Build-time environment facts shared by the app and its components.
 *
 * `VITE_STORAGE_MODE` is a deploy-time decision, not a user preference: a hosted
 * build must never fall back to a browser-only library. Anything other than
 * "server" / "browser" is treated as a configuration error and fails loudly.
 */

import { LOCAL_API } from "./api";

export { LOCAL_API };

const DEFINED_MODE = import.meta.env.VITE_STORAGE_MODE as string | undefined;
const RAW_MODE = DEFINED_MODE?.trim().toLowerCase();

if (DEFINED_MODE !== undefined && RAW_MODE !== "server" && RAW_MODE !== "browser") {
  const message =
    `VITE_STORAGE_MODE must be "server" or "browser" (received "${DEFINED_MODE}"). ` +
    "Fix the deployment environment variables and redeploy.";
  // A blank screen with no explanation is a terrible failure mode for the
  // operator, so put the reason on the page before the module throws.
  const root = document.getElementById("root");
  if (root) {
    root.innerHTML = `<pre style="padding:24px;font:13px/1.6 ui-monospace,monospace;color:#9b2424">${message}</pre>`;
  }
  throw new Error(message);
}

/** Set when the deployment decides the storage mode; null for local development. */
export const LOCKED_STORAGE_MODE: "server" | "browser" | null =
  RAW_MODE === "server" || RAW_MODE === "browser" ? RAW_MODE : null;

/** True when the API is on this machine, so copy can say where data lives. */
export const IS_HOSTED = LOCKED_STORAGE_MODE === "server" && !LOCAL_API;

/** For tests/debugging only; not shown in the UI. */
export const MODE_IS_LOCKED = LOCKED_STORAGE_MODE !== null;
