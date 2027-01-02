import { useCallback, useEffect, useRef, useState } from "react";
import { LogIn } from "lucide-react";
import { errText, fmtTime, get } from "../../api";
import { FacetBar } from "../list/ListTools";
import { appendPage, emptyCursor, type CursorPage, type CursorState } from "../list/paging";
import { useRefreshable } from "../../refresh";
import { can } from "../../role";
import { Card, Chip, State, searchEmpty } from "../../ui";
import { useT } from "../../i18n";
import { Where } from "./SessionsCard";
import { LOGIN_FILTERS, resultLabel, resultTone, uaText, type LoginFilter, type LoginRow } from "./model";

const PAGE = 25;

interface Resp extends CursorPage<LoginRow> {
  days: number;
  all_users: boolean;
}

/** Paged sign-in history (cursor) with the result filter on the server. A stale response (the filter changed while waiting) is ignored. */
function useLogins(filter: LoginFilter) {
  const [st, setSt] = useState<CursorState<LoginRow>>(emptyCursor<LoginRow>());
  const [meta, setMeta] = useState<{ days: number; all: boolean }>({ days: 90, all: can("logins") });
  const [loading, setLoading] = useState(true);
  const [more, setMore] = useState(false);
  const [error, setError] = useState("");
  const gen = useRef(0);
  const path = (cursor?: number) => {
    const p = new URLSearchParams({ limit: String(PAGE) });
    if (filter !== "all") p.set("result", filter);
    if (cursor) p.set("cursor", String(cursor));
    return `/api/security/logins?${p.toString()}` as const;
  };
  const first = useCallback(async () => {
    const my = ++gen.current;
    setLoading(true);
    try {
      const r = await get<Resp>(path());
      if (my !== gen.current) return;
      setSt(appendPage(emptyCursor<LoginRow>(), r));
      setMeta({ days: r.days, all: r.all_users });
      setError("");
    } catch (e) {
      if (my === gen.current) setError(errText(e));
    } finally {
      if (my === gen.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);
  useEffect(() => {
    void first();
  }, [first]);
  useRefreshable(first);
  const loadMore = async () => {
    if (!st.next || more) return;
    const my = gen.current;
    setMore(true);
    try {
      const r = await get<Resp>(path(st.next));
      if (my === gen.current) setSt((cur) => appendPage(cur, r));
    } catch (e) {
      if (my === gen.current) setError(errText(e));
    } finally {
      setMore(false);
    }
  };
  return { ...st, ...meta, loading, more, error, reload: first, loadMore };
}

export default function LoginHistoryCard() {
  const t = useT();
  const [filter, setFilter] = useState<LoginFilter>("all");
  const q = useLogins(filter);
  const label: Record<LoginFilter, string> = { all: t("list.all"), ok: t("sec.f.ok"), fail: t("sec.f.fail"), locked: t("sec.f.locked"), logout: t("sec.f.logout") };
  return (
    <Card title={t("sec.log.title")}>
      <div className="stack">
        <p className="small muted">{q.all ? t("sec.log.helpAdmin", { days: q.days }) : t("sec.log.help", { days: q.days })}</p>
        <FacetBar label={t("sec.log.filter")} value={filter} onChange={(id) => setFilter(id as LoginFilter)} facets={LOGIN_FILTERS.map((id) => ({ id, label: label[id], count: 0 }))} counts={false} />
        <p className="small muted" role="status" aria-live="polite">
          {q.loading && q.rows.length === 0 ? "" : q.total === 0 ? "" : q.rows.length >= q.total ? t("sec.log.count", { n: q.total }) : t("sec.log.showing", { shown: q.rows.length, total: q.total })}
        </p>
        <State loading={q.loading && q.rows.length === 0} error={q.error} stale={q.rows.length > 0} onRetry={q.reload} empty={!q.loading && q.rows.length === 0} emptyState={filter === "all" ? { kind: "start", compact: true, icon: LogIn, title: t("empty.login.t", { days: q.days }), desc: t("empty.login.d") } : searchEmpty(t, "", () => setFilter("all"))}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack sec-tbl">
              <caption className="sr">{t("sec.log.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("sec.col.time")}</th>
                  <th scope="col">{t("sec.col.result")}</th>
                  <th scope="col">{t("sec.col.account")}</th>
                  <th scope="col">{t("sec.col.where")}</th>
                  <th scope="col">{t("sec.col.browser")}</th>
                </tr>
              </thead>
              <tbody>
                {q.rows.map((r) => (
                  <tr key={r.id}>
                    <td data-label={t("sec.col.time")} className="nowrap">{fmtTime(r.at)}</td>
                    <td data-label={t("sec.col.result")}><Chip tone={resultTone(r.result)}>{resultLabel(r.result)}</Chip></td>
                    <td data-label={t("sec.col.account")} className="mono">{r.user || "-"}</td>
                    <td data-label={t("sec.col.where")}><Where device={r.device} ip={r.ip} /></td>
                    <td data-label={t("sec.col.browser")}>{uaText(r.browser, r.os)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {q.next > 0 && (
            <div className="pager">
              <button data-read type="button" className="btn" disabled={q.more} onClick={() => void q.loadMore()}>
                {q.more ? t("state.loading") : t("sec.log.more")}
              </button>
            </div>
          )}
        </State>
      </div>
    </Card>
  );
}
