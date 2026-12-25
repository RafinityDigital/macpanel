import { useCallback, useEffect, useRef, useState } from "react";
import { errText, get } from "../../api";
import type { GetPath } from "../../api.gen";
import { newOrder } from "../../order";
import { useRefreshable } from "../../refresh";
import { appendPage, emptyCursor, pagePath, refreshHead, type CursorPage, type CursorState } from "./paging";

/**
 * Paged list from the server (cursor). The search is sent to the server (`q`) after a delay of 300 ms.
 * A stale response (the query changed while waiting) is ignored through a generation counter, so an old result does not overwrite a new one.
 */
export function useCursorList<T extends { id: number }>(base: GetPath, limit: number) {
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const [st, setSt] = useState<CursorState<T>>(emptyCursor<T>());
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const gen = useRef(0);
  const [order] = useState(newOrder); // polls that overtake each other: an old status does not overwrite the new one

  useEffect(() => {
    const t = setTimeout(() => setApplied(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  const first = useCallback(async () => {
    const my = ++gen.current;
    setLoading(true);
    try {
      const pg = await get<CursorPage<T>>(pagePath(base, { limit, q: applied }));
      if (my !== gen.current) return;
      setSt(appendPage(emptyCursor<T>(), pg));
      setError("");
    } catch (e) {
      if (my === gen.current) setError(errText(e));
    } finally {
      if (my === gen.current) setLoading(false);
    }
  }, [base, limit, applied]);

  useEffect(() => {
    void first();
  }, [first]);

  /** Polling: the status of rows already shown keeps updating, but a list that has loaded more does not go back to the first page. */
  const refresh = useCallback(async () => {
    const my = gen.current;
    const n = order.next();
    try {
      const pg = await get<CursorPage<T>>(pagePath(base, { limit, q: applied }));
      if (my === gen.current && order.take(n)) setSt((cur) => refreshHead(cur, pg));
    } catch {
      /* the network dropped briefly: the next round tries again */
    }
  }, [base, limit, applied, order]);
  useRefreshable(first);

  const more = useCallback(async () => {
    if (!st.next || loadingMore) return;
    const my = gen.current;
    setLoadingMore(true);
    try {
      const pg = await get<CursorPage<T>>(pagePath(base, { limit, cursor: st.next, q: applied }));
      if (my !== gen.current) return;
      setSt((cur) => appendPage(cur, pg));
      setError("");
    } catch (e) {
      if (my === gen.current) setError(errText(e));
    } finally {
      setLoadingMore(false);
    }
  }, [base, limit, applied, st.next, loadingMore]);

  return { q, setQ, searching: applied !== "", rows: st.rows, total: st.total, hasMore: st.next > 0, loading, loadingMore, error, reload: first, refresh, more };
}
