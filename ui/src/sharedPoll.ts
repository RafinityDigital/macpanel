import { useCallback, useEffect, useReducer } from "react";
import { errText } from "./api";
import { registerRefresh } from "./refresh";

/**
 * Polling shared per key: pages and the header that read the same data (services, alerts, system) use ONE request and ONE timer, and the last data stays when
 * the page changes (shown at once, then refreshed in the background if it is stale).
 */
interface Entry<T> {
  data: T | null;
  error: string;
  loading: boolean;
  at: number;
  inflight: Promise<void> | null;
  /** The follow-up request that was already promised (see reloadAfter). */
  again: Promise<void> | null;
  subs: Set<() => void>;
  timer: ReturnType<typeof setInterval> | null;
  every: number;
  fn: () => Promise<T>;
}

/** Data younger than this counts as fresh when a component has just been mounted (no new request). */
export const FRESH_MS = 5000;
const store = new Map<string, Entry<unknown>>();

function entry<T>(key: string, fn: () => Promise<T>, every: number): Entry<T> {
  let e = store.get(key) as Entry<T> | undefined;
  if (!e) {
    e = { data: null, error: "", loading: true, at: 0, inflight: null, again: null, subs: new Set(), timer: null, every, fn };
    store.set(key, e as Entry<unknown>);
  }
  e.fn = fn;
  return e;
}

function load<T>(e: Entry<T>): Promise<void> {
  if (e.inflight) return e.inflight;
  e.inflight = (async () => {
    try {
      e.data = await e.fn();
      e.error = "";
      e.at = Date.now();
    } catch (x) {
      e.error = errText(x);
    } finally {
      e.loading = false;
      e.inflight = null;
      e.subs.forEach((f) => f());
    }
  })();
  return e.inflight;
}

/** Reload after an action. The server may have read a request already on its way BEFORE that action, so its result is not enough: one more request follows
 *  after it. Simultaneous calls still share one follow-up request. */
function reloadAfter<T>(e: Entry<T>): Promise<void> {
  if (!e.inflight) return load(e);
  e.again ??= e.inflight.then(() => {
    e.again = null;
    return load(e);
  });
  return e.again;
}

/** Deletes all stored data (called on sign-out/an expired session, so that data of another account is not shown). */
export function clearSharedPolls() {
  for (const e of store.values()) if (e.timer) clearInterval(e.timer);
  store.clear();
}

export function useSharedPoll<T>(key: string, fn: () => Promise<T>, everyMs: number) {
  const [, force] = useReducer((n: number) => n + 1, 0);
  const e = entry(key, fn, everyMs);
  useEffect(() => {
    const cur = entry(key, fn, everyMs);
    cur.every = Math.min(cur.every, everyMs);
    cur.subs.add(force);
    const unreg = registerRefresh(() => load(cur)); // the Reload button of the navbar; the same inflight request is shared
    if (Date.now() - cur.at > FRESH_MS) void load(cur);
    if (!cur.timer) {
      cur.timer = setInterval(() => {
        if (document.visibilityState === "visible" && cur.subs.size) void load(cur);
      }, cur.every);
    }
    return () => {
      unreg();
      cur.subs.delete(force);
      if (!cur.subs.size && cur.timer) {
        clearInterval(cur.timer);
        cur.timer = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, everyMs]);
  const reload = useCallback(() => reloadAfter(entry(key, fn, everyMs)), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return { data: e.data, error: e.error, loading: e.loading, reload };
}
