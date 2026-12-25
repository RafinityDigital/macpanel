import { useCallback, useRef, useState } from "react";
import { isActive, useTrackedJobs } from "../../jobs";

/**
 * Buttons that are busy, per key. A single "busy" string is not enough: a second action overwrites the first, so the first button becomes active again
 * although its request has not finished. Duplicate calls with the same key are ignored.
 */
export function useBusy() {
  const [keys, setKeys] = useState<ReadonlySet<string>>(new Set());
  const live = useRef(new Set<string>());
  const run = useCallback(async (key: string, fn: () => Promise<unknown>) => {
    if (live.current.has(key)) return;
    live.current.add(key);
    setKeys(new Set(live.current));
    try {
      await fn();
    } finally {
      live.current.delete(key);
      setKeys(new Set(live.current));
    }
  }, []);
  return { has: (key: string) => keys.has(key), run };
}

/** Whether a job with this label is still queued/running. Stays right after moving to another page, because the app holds the job list. */
export function useJobActive() {
  const jobs = useTrackedJobs();
  return (label: string) => jobs.some((j) => j.label === label && isActive(j.status));
}
