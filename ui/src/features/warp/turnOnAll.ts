import { useSyncExternalStore } from "react";
import { errText, get, post } from "../../api";
import { hasStarted, isOff, moving } from "./moving";
import type { TunStatus } from "./tunModel";

/** The pause between checks; an object so that tests can set it to zero. */
export const pace = { ms: 4000, times: 3 };

// The check keeps running even when the user goes to another page of the panel, so its state is kept here, not in the component.
let running: Promise<void> | null = null;
let missed = "";
let watchers = 0;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

/** Turning on and checking right now, from whatever page it was started. */
export const useTurningOn = () =>
  useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => running !== null,
  );

/** Attached by the Status card: joins the wait for a check that is still running, or reports a failure that happened while its page was not open. */
export function watchTurnOn(onRunning: (p: Promise<void>) => void, onMissed: (text: string) => void): () => void {
  watchers++;
  if (running) onRunning(running);
  else if (missed) onMissed(missed);
  missed = "";
  return () => {
    watchers--;
  };
}

/** Turn on All apps until it stays on. A second call while the first is still running waits for that one. */
export function turnOnAll(notAnswering: string): Promise<void> {
  if (running) return running;
  missed = "";
  running = check(notAnswering)
    .catch((e) => {
      if (!watchers) missed = errText(e);
      throw e;
    })
    .finally(() => {
      running = null;
      emit();
    });
  emit();
  return running;
}

/** The service on the Mac always starts with a trial that turns itself off; this browser confirms it, after it has read the panel several times THROUGH the
 *  new network. If the panel can no longer be reached, nobody confirms, and the network goes back on its own. */
async function check(notAnswering: string) {
  await moving(() => post("/api/tun/trial", {}), hasStarted);
  // One or two failed reads are normal right after the network has moved; only the successful ones count.
  for (let seen = 0, tries = 0; seen < pace.times; tries++) {
    await new Promise((r) => setTimeout(r, pace.ms));
    let s: TunStatus;
    try {
      s = await get<TunStatus>("/api/tun");
    } catch (e) {
      if (tries >= pace.times * 3) throw e;
      continue;
    }
    seen++;
    if (s.state === "on") return;
    if (s.state !== "trial" || s.answers === false) {
      if (s.state === "trial") await moving(() => post("/api/tun/off", {}), isOff);
      throw new Error(notAnswering);
    }
  }
  await post("/api/tun/keep", {});
}
