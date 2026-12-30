import { useState } from "react";
import { History } from "lucide-react";
import { fmtTime, get } from "../../api";
import { useT } from "../../i18n";
import { Card, Modal, State, usePoll } from "../../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { FACETS, eventDetail, eventTitle, type EventKind, type GuardEvent, type GuardEvents } from "./guard";
import type { Period } from "./model";
import { SignList } from "./SignList";

// Icon: History = what happened before.

/** What the panel does by itself; anything else without a name was typed in the Terminal. */
const ALONE: readonly EventKind[] = ["block", "again", "expire"];

/** Who was blocked, and what was changed: one line per event. Single requests are on the Summary tab. */
export function HistoryCard({ days }: { days: Period }) {
  const t = useT();
  const q = usePoll(() => get<GuardEvents>(`/api/waf/events?days=${days}`), 30000, [days]);
  // Not the events of the period before while the new ones are on their way.
  const d = q.data?.days === days ? q.data : null;
  return (
    <Card title={t("guard.hist.title")}>
      <div className="stack">
        <p className="small muted">{t("guard.hist.help")}</p>
        <State loading={!d} error={q.error} stale={!!d} empty={d?.events.length === 0} emptyState={{ kind: "start", compact: true, icon: History, title: t("guard.hist.none.t"), desc: t("guard.hist.none.d") }} onRetry={q.reload}>
          {d && <Rows rows={d.events} />}
          {d?.more && <p className="small muted">{t("guard.hist.more", { n: d.events.length })}</p>}
        </State>
      </div>
    </Card>
  );
}

function Rows({ rows }: { rows: GuardEvent[] }) {
  const t = useT();
  const alone = (e: GuardEvent) => ALONE.includes(e.kind) || (e.kind === "release" && e.why === "home");
  const who = (e: GuardEvent) => e.user || t(alone(e) ? "guard.hist.self" : "guard.hist.terminal");
  const lv = useListView<GuardEvent>(rows, (e) => `${eventTitle(e)} ${eventDetail(e)} ${(e.sites ?? []).join(" ")} ${who(e)}`, 15, FACETS.map((f) => ({ id: f.id, label: t(f.label), test: (e) => f.kinds.includes(e.kind) })));
  const [open, setOpen] = useState<GuardEvent | null>(null);
  return (
    <>
      <FilterTabs lv={lv} label={t("list.filter")} />
      <ListSearch lv={lv} label={t("guard.hist.search")} />
      {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
        <div className="tbl-wrap">
          <table className="tbl tbl-stack waf-tbl">
            <caption className="sr">{t("guard.hist.title")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("guard.col.event")}</th>
                <th scope="col">{t("waf.col.sites")}</th>
                <th scope="col">{t("guard.col.by")}</th>
                <th scope="col">{t("waf.no.time")}</th>
                <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {lv.view.rows.map((e) => (
                <tr key={e.id}>
                  <th scope="row" className="wrap-any">{eventTitle(e)}{eventDetail(e) && <span className="small muted block">{eventDetail(e)}</span>}</th>
                  <td data-label={t("waf.col.sites")} className="wrap-any">{(e.sites ?? []).join(", ") || "-"}</td>
                  <td data-label={t("guard.col.by")} className="wrap-any">{who(e)}</td>
                  <td data-label={t("waf.no.time")}>{fmtTime(e.t)}</td>
                  <td className="cell-end">{!!e.signs?.length && <button data-read type="button" className="btn btn-sm" onClick={() => setOpen(e)}>{t("guard.hist.signs")}<span className="sr"> {e.ip}</span></button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager lv={lv} />
      {open && (
        <Modal title={t("guard.hist.signsOf", { ip: open.ip ?? "" })} onClose={() => setOpen(null)} wide>
          <div className="stack">
            <p className="small muted">{eventTitle(open)}, {fmtTime(open.t)}.</p>
            <SignList signs={open.signs ?? []} />
            <div className="row-end"><button data-read type="button" className="btn" onClick={() => setOpen(null)}>{t("common.close")}</button></div>
          </div>
        </Modal>
      )}
    </>
  );
}
