import { History as HistoryIcon } from "lucide-react";
import { fmtTime, get } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { EmptyState, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { Pager, useListView } from "../list/ListTools";
import { entryNames, parseHistory, type HistoryEntry } from "./model";

export const HIST_PAGE = 5;

function names(e: HistoryEntry, more: (n: number) => string): string {
  const all = entryNames(e.ids);
  return all.length > 3 ? `${all.slice(0, 3).join(", ")} ${more(all.length - 3)}` : all.join(", ");
}

/** History of real cleanups. Read-only. `tick` goes up after each cleanup.
 *  The total is called "cleaned", not "freed": what was moved to the Trash is counted too and still uses space. */
export function CleanHistory({ tick = 0 }: { tick?: number }) {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/clean/history"), [tick]);
  const h = parseHistory(q.data);
  const lv = useListView(h?.entries ?? [], () => "", HIST_PAGE);
  return (
    <Fold title={t("system.cl.hist.title")} meta={h && h.runs > 0 ? t("system.cl.hist.freed", { size: fmtBytes(h.total_freed) }) : undefined}>
      <p className="small muted">{t("system.cl.hist.hint")}</p>
      <State loading={q.loading && !q.data} error={q.error || (q.data !== null && !h) ? t("system.cl.hist.bad") : ""} stale={!!h} onRetry={q.reload} skeleton="rows">
        {!h || h.entries.length === 0 ? (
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
                const done = e.items.length - failed;
                const skipped = e.skipped.length;
                // Skipped and failed are mentioned only when there are any; "0 skipped, 0 failed" in every row hides the ones with a real problem.
                const counts = skipped + failed > 0 ? t("system.cl.hist.counts", { done, skipped, failed }) : t("system.cl.hist.done", { done });
                return (
                  <li key={`${e.at}-${e.ids.join(",")}`} className="crow">
                    <div>
                      <p className="clean-name">{names(e, (n) => t("system.cl.hist.more", { n }))}</p>
                      <p className="small muted">{fmtTime(e.at)} · {counts}</p>
                    </div>
                    <span className="mono csize">{fmtBytes(e.bytes)}</span>
                  </li>
                );
              })}
            </ul>
            <Pager lv={lv} />
          </>
        )}
      </State>
    </Fold>
  );
}
