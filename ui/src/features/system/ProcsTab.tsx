import { useMemo, useState } from "react";
import { Cpu, Square } from "lucide-react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtMem } from "../../lib";
import { Alert, Card, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { useNoteExpire } from "../ui/useExpire";
import { ageText, cpuText, procDetail, sortProcs, type Proc, type ProcSort } from "./procs";

// Icons: Cpu = process, Square = stop (same as Docker and Proxy).

const EMPTY: Proc[] = [];

export default function ProcsTab() {
  const t = useT();
  const q = useLoad(() => get<{ procs: Proc[]; total: number }>("/api/sys/procs"));
  const [by, setBy] = useState<ProcSort>("cpu");
  const [kill, setKill] = useState<Proc | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "warn" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const rows = useMemo(() => sortProcs(q.data?.procs ?? EMPTY, by), [q.data, by]);
  const lv = useListView(rows, (p) => `${p.name} ${procDetail(p)}`, 10, [{ id: "stoppable", label: t("system.proc.stoppable"), test: (p) => p.killable }]);
  const stoppable = lv.facets.find((f) => f.id === "stoppable")?.count ?? 0;
  const sort = (v: ProcSort) => {
    setBy(v);
    lv.setPage(1);
  };
  return (
    <Card title={t("system.tab.proc")} icon={Cpu}>
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} empty={!!q.data && rows.length === 0} emptyState={{ kind: "off", compact: true, icon: Cpu, title: t("system.proc.unread.t"), desc: t("system.proc.unread.d"), action: { label: t("common.reload"), onClick: q.reload } }} onRetry={q.reload}>
        <div className="row sec-link">
          <p className="small muted">{t("system.proc.note")}</p>
          <a className="btn btn-sm" href="#/aplikasi">{t("system.proc.toApps")}</a>
        </div>
        <div className="proc-tools">
          <div className="seg" role="group" aria-label={t("system.proc.sort")}>
            {(["cpu", "mem"] as const).map((v) => (
              <button key={v} type="button" className={by === v ? "on" : ""} aria-pressed={by === v} onClick={() => sort(v)}>{t(`system.proc.${v}`)}</button>
            ))}
          </div>
          <div className="seg" role="group" aria-label={t("list.filter")}>
            <button type="button" className={lv.facet === "all" ? "on" : ""} aria-pressed={lv.facet === "all"} onClick={() => lv.setFacet("all")}>{t("list.all")}</button>
            <button type="button" className={lv.facet === "stoppable" ? "on" : ""} aria-pressed={lv.facet === "stoppable"} onClick={() => lv.setFacet("stoppable")}>{t("system.proc.stoppable")} ({stoppable})</button>
          </div>
        </div>
        <ListSearch lv={lv} label={t("system.proc.search")} hint={t("system.proc.searchHint")} />
        {lv.filteredCount === 0 ? (
          lv.facet === "stoppable" && !lv.q.trim() ? (
            <EmptyState kind="ok" compact title={t("system.proc.idle.t")} desc={t("system.proc.idle.d")} action={{ label: t("system.proc.showAll"), onClick: lv.clear }} />
          ) : (
            <ListEmpty lv={lv} compact />
          )
        ) : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack proc-tbl">
              <caption className="sr">{t("system.tab.proc")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("system.name")}</th>
                  <th scope="col" className="num">{t("system.proc.cpu")}</th>
                  <th scope="col" className="num">{t("system.proc.mem")}</th>
                  <th scope="col" className="num">{t("system.proc.age")}</th>
                  <th scope="col"><span className="sr">{t("system.action")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((p) => (
                  <tr key={p.pid}>
                    <th scope="row" className="proc-name"><strong>{p.name}</strong><span className="small muted">{procDetail(p)}</span></th>
                    <td className="num proc-r" data-label={t("system.proc.cpu")}>{cpuText(p.cpu)}</td>
                    <td className="num" data-label={t("system.proc.mem")}>{fmtMem(p.rss_mb * 1048576)}</td>
                    <td className="num proc-r" data-label={t("system.proc.ageShort")}>{ageText(p.etime)}</td>
                    <td className="cell-end">
                      {p.killable && (
                        <button type="button" className="btn btn-danger-ghost btn-sm" onClick={() => setKill(p)}>
                          <Square size={16} aria-hidden="true" />{t("apps.stop")}<span className="sr"> {p.name} {p.pid}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager lv={lv} />
      </State>
      {kill && (
        <ConfirmDialog
          title={t("system.proc.stopTitle", { name: kill.name, pid: kill.pid })}
          word={kill.name}
          verb={t("system.proc.stopVerb")}
          body={<><p><strong>{kill.name}</strong> <span className="small muted">{procDetail(kill)}</span></p><p>{t("system.proc.stopBody")}</p></>}
          onConfirm={async () => {
            const r = await post<{ job?: number; output?: string }>("/api/sys/kill", { pid: kill.pid });
            // An answer without "OK:" means that the process has not stopped yet: that is a warning, not a success.
            const stuck = !!r.output && !/^OK:/m.test(r.output);
            setNote({ tone: stuck ? "warn" : "ok", text: !r.output ? t("system.proc.sent") : t(stuck ? "system.proc.slow" : "system.proc.done", { name: kill.name }) });
            setTimeout(q.reload, 800);
          }}
          onClose={() => setKill(null)}
        />
      )}
    </Card>
  );
}
