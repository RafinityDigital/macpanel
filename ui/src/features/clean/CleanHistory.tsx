import { History as HistoryIcon } from "lucide-react";
import { fmtTime, get } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { Card, EmptyState, State, useLoad } from "../../ui";
import { Pager, useListView } from "../list/ListTools";
import { parseHistory, type HistoryEntry } from "./model";

export const HIST_PAGE = 5;

const shortId = (id: string) => id.replace(/^(bk|cx):/, "");

function names(e: HistoryEntry, more: (n: number) => string): string {
  const ids = e.ids.map(shortId);
  return ids.length > 3 ? `${ids.slice(0, 3).join(", ")} ${more(ids.length - 3)}` : ids.join(", ");
}

/** Riwayat pembersihan nyata dan total ruang yang dibebaskan. Hanya membaca. */
export function CleanHistory() {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/clean/history"));
  const h = parseHistory(q.data);
  const lv = useListView(h?.entries ?? [], () => "", HIST_PAGE);
  return (
    <Card
      title={
        <span className="with-icon">
          <HistoryIcon aria-hidden="true" size={18} /> {t("system.cl.hist.title")}
        </span>
      }
    >
      <p className="small muted">{t("system.cl.hist.hint")}</p>
      <State loading={q.loading && !q.data} error="" skeleton="rows">
        {q.error || (q.data !== null && !h) ? (
          <p className="small muted">{t("system.cl.hist.bad")}</p>
        ) : !h || h.entries.length === 0 ? (
          <EmptyState kind="start" compact icon={HistoryIcon} title={t("system.cl.hist.none")} desc={t("empty.cleanhist.d")} />
        ) : (
          <>
            <ul className="list">
              <li className="list-row"><span>{t("system.cl.hist.total")}</span><span className="mono">{fmtBytes(h.total_freed)}</span></li>
              <li className="list-row"><span>{t("system.cl.hist.runs")}</span><span className="mono">{h.runs}</span></li>
            </ul>
            <ul className="cgrid">
              {lv.view.rows.map((e) => {
                const failed = e.items.filter((i) => i.error).length;
                return (
                  <li key={e.at + names(e, String)} className="crow">
                    <div>
                      <p className="clean-name mono">{names(e, (n) => t("system.cl.hist.more", { n }))}</p>
                      <p className="small muted">{fmtTime(e.at)} · {t("system.cl.hist.counts", { done: e.items.length - failed, skipped: e.skipped.length, failed })}</p>
                    </div>
                    <span className="mono csize">{t("system.cl.hist.freed", { size: fmtBytes(e.bytes) })}</span>
                  </li>
                );
              })}
            </ul>
            <Pager lv={lv} />
          </>
        )}
      </State>
    </Card>
  );
}
