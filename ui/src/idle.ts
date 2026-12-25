// The last touch of the panel (in any tab) and the time left in the session.
//
// Pages refresh their data on their own every few seconds, so the server cannot work out the limit from the last request. Every request says how many seconds
// the panel has not been touched (X-Idle), and every response says the limit in effect now (X-Idle-Limit) and what remains until the absolute limit of 12 hours
// (X-Session-Left). The server still ends the session; the count here only gives notice before that happens.

/** The warning is shown during the last minute. */
export const WARN_SEC = 60;
const KEY = "panel-touched";
const SHARE_MS = 1000; // pointermove fires dozens of times per second; for other tabs once per second is enough

let mine = Date.now();
let sharedAt = 0;
let held = false;
let limit = 0; // seconds; 0 = not signed in yet, or the server did not say
let ends = 0;

function share() {
  sharedAt = mine;
  try {
    localStorage.setItem(KEY, String(mine));
  } catch {
    /* storage is blocked: this tab counts on its own */
  }
}

function touch() {
  if (held) return;
  mine = Date.now();
  if (Math.abs(mine - sharedAt) >= SHARE_MS) share();
}

if (typeof window !== "undefined") {
  for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) window.addEventListener(ev, touch, { capture: true, passive: true });
}

/** The last touch in any tab. A value from the future (the computer clock was set back) is ignored. */
function lastTouch(): number {
  const now = Date.now();
  mine = Math.min(mine, now);
  let other = 0;
  try {
    other = Number(localStorage.getItem(KEY)) || 0;
  } catch {
    /* see share() */
  }
  return other <= now ? Math.max(mine, other) : mine;
}

export const idleSeconds = (): number => Math.floor((Date.now() - lastTouch()) / 1000);

/** While the warning is shown, a mouse moving toward its button is not an answer: only that button, or use in another tab, extends the session. */
export const holdTouch = (on: boolean) => {
  held = on;
};

/** The user chose to stay signed in. */
export function stay() {
  held = false;
  mine = Date.now();
  share();
}

/** Called for every server response. */
export function noteSession(h: Headers | undefined) {
  const l = Number(h?.get("X-Idle-Limit"));
  const left = Number(h?.get("X-Session-Left"));
  if (!(l > 0) || !(left > 0)) return;
  limit = l;
  ends = Date.now() + left * 1000;
}

export function forgetSession() {
  limit = 0;
  held = false;
}

/** max = the absolute limit since sign-in; cannot be extended. */
export interface TimeLeft {
  sec: number;
  why: "idle" | "max";
  /** The idle limit in effect, in seconds. */
  limit: number;
}

export function timeLeft(): TimeLeft | null {
  if (!limit) return null;
  const now = Date.now();
  const idle = (lastTouch() - now) / 1000 + limit;
  const max = (ends - now) / 1000;
  // Staying signed in is of no use when the absolute limit follows within the same minute.
  return { sec: Math.ceil(Math.min(idle, max)), why: max - idle > WARN_SEC ? "idle" : "max", limit };
}
