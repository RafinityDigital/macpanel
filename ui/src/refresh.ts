import { useEffect, useSyncExternalStore } from "react";

/**
 * Reloads the page data without refreshing the browser.
 * Every mounted data hook (useLoad, usePoll, useSharedPoll) registers its reload function here; the navbar button and the shortcut Shift+R call all of them
 * at once. Only repeats GETs that already exist: heavy actions such as a new du count or a disk scan are not included (they have their own buttons).
 */
type Task = () => Promise<unknown>;

const tasks = new Set<Task>();
/** One stuck source (e.g. a USB disk that does not answer) must not keep the button spinning forever; its data is still replaced when it arrives. */
export const LIMIT_MS = 20000;
const wait = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
let state = { busy: false, at: 0 };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((f) => f());

export function registerRefresh(f: Task): () => void {
  tasks.add(f);
  return () => {
    tasks.delete(f);
  };
}

/** Registers a reload function while the component is mounted. */
export function useRefreshable(f: Task) {
  useEffect(() => {
    const off = registerRefresh(f);
    return off;
  }, [f]);
}

/** Runs all registered reloads. A second call while they are still running is ignored. Returns the number of data sources. */
export async function refreshAll(): Promise<number> {
  if (state.busy) return 0;
  const list = [...tasks];
  state = { ...state, busy: true };
  emit();
  try {
    await Promise.all(
      list.map((f) =>
        Promise.race([
          Promise.resolve()
            .then(f)
            .catch(() => undefined),
          wait(LIMIT_MS),
        ]),
      ),
    );
  } finally {
    state = { busy: false, at: Date.now() };
    emit();
  }
  return list.length;
}

export function useRefreshState() {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => listeners.delete(f);
    },
    () => state,
  );
}

/** For tests. */
export const refreshCount = () => tasks.size;
