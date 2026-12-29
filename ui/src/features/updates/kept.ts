import { useEffect, useRef } from "react";
import { get } from "../../api";
import { useLoad } from "../../ui";

/** An answer that the server keeps (internal/updates/kept.go): the last one comes at once. */
export interface Kept {
  /** When it was read. */
  checked: number;
  /** A newer one is on its way. */
  checking?: boolean;
  /** The newest check gave nothing, so this is an older answer. */
  failed?: boolean;
}

const EVERY = 3000;

/** Shows the last answer and takes over the newer one as soon as it is there. `recheck` (the Check again button) waits for a new one. */
export function useKept<T extends Kept>(path: "/api/updates" | "/api/updates/inventory") {
  const fresh = useRef(false);
  const { data, error, loading, reload } = useLoad(() => {
    const f = fresh.current;
    fresh.current = false;
    return get<T>(f ? `${path}?fresh=1` : path);
  });
  const checking = !!data?.checking;
  useEffect(() => {
    if (!checking) return;
    const id = setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, EVERY);
    return () => clearInterval(id);
  }, [checking, reload]);
  const recheck = () => {
    fresh.current = true;
    void reload();
  };
  return { data, error, busy: loading || checking, reload, recheck };
}
