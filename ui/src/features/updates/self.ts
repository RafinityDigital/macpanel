/** GET /api/updates/self (internal/updates/self.go). */
export interface SelfStatus {
  run: { state: "" | "running" | "ok" | "failed" | "undone" | "broken" | "cut"; step: string; from: string; to: string; error: string; started: number; ended: number };
  version: string;
  now: number;
  log: string;
}

/** The steps in the order of cli/labcli/updater/run.py; "undo" is not one of them. */
export const STEPS = ["build", "wait", "save", "install", "check"] as const;

export function stepMarks(step: string): ("done" | "now" | "todo")[] {
  const at = Math.max(0, (STEPS as readonly string[]).indexOf(step));
  return STEPS.map((_, i) => (i < at ? "done" : i === at ? "now" : "todo"));
}

const WEEK = 7 * 86_400;
const FAILED_SHOWN = 86_400;
const SEEN = "panel-version-seen";

type Run = SelfStatus["run"];

/** In this browser, somebody has opened or closed the message about this update. */
export const markSeen = (r: Run) => localStorage.setItem(SEEN, String(r.ended));
export const wasSeen = (r: Run) => localStorage.getItem(SEEN) === String(r.ended);

/** A result is news for a while, not forever. It also goes once another version is running than the one it is about (updated in Terminal afterwards). */
export function visible(s: SelfStatus): boolean {
  const { state, ended, started, from, to } = s.run;
  if (state === "") return false;
  if (state === "running") return true;
  if (state === "ok") return s.version === to && s.now - ended < WEEK && !wasSeen(s.run);
  if (state === "broken") return s.version !== to;
  return s.version === from && s.now - (ended || started) < FAILED_SHOWN;
}
