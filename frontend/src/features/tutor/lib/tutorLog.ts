/**
 * Concise, opt-in console tracing for the AI Tutor realtime loop — so a stuck turn is debuggable
 * without copying the raw WS payload (which is mostly huge base64 audio). Prints frame TYPES +
 * short summaries (never the base64), mic chunk counts, and status transitions.
 *
 * On automatically in dev; in prod enable with `localStorage.tutorDebug = "1"` then reload
 * (disable with `localStorage.tutorDebug = "0"`).
 */
const FORCED =
  typeof localStorage !== "undefined" ? localStorage.getItem("tutorDebug") : null;

export const tutorDebugOn: boolean = FORCED === "1" || (import.meta.env.DEV && FORCED !== "0");

export function tlog(...args: unknown[]): void {
  if (tutorDebugOn) {
    // eslint-disable-next-line no-console
    console.debug("%c[tutor]", "color:#8b5cf6;font-weight:bold", ...args);
  }
}
