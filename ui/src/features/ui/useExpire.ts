import { useEffect, useRef } from "react";

/** The result message of an action is not a state, so it disappears by itself: a success after a short while, a failure after long enough to read it.
 *  An ongoing state does not use this; it is written from its data. Messages in a dialog do not either, because the form is still being filled in. */
export const OK_MS = 10_000;
export const BAD_MS = 30_000;

/** The time only counts while the page is visible, so that a message does not expire before it can be read. */
export function useExpire(value: unknown, clear: () => void, ms: number = BAD_MS) {
  const ref = useRef(clear);
  ref.current = clear;
  useEffect(() => {
    if (!value) return;
    let h = 0;
    const arm = () => {
      window.clearTimeout(h);
      if (document.visibilityState !== "hidden") h = window.setTimeout(() => ref.current(), ms);
    };
    arm();
    document.addEventListener("visibilitychange", arm);
    return () => {
      window.clearTimeout(h);
      document.removeEventListener("visibilitychange", arm);
    };
  }, [value, ms]);
}

/** The common form { tone, text }: the duration follows the tone. */
export function useNoteExpire(note: { tone: string } | null, clear: () => void) {
  useExpire(note, clear, note?.tone === "ok" ? OK_MS : BAD_MS);
}
