import { useEffect, useState } from "react";
import { ListChecks, ScrollText, Search, Trash2 } from "lucide-react";
import { fmtTime, getRole } from "../api";
import { failReason, isActive, jobLabel, type JobRowInfo } from "../jobs";
import { JobDetail, StatusChip, durationOf } from "../features/jobs/JobDetail";
import { FacetBar } from "../features/list/ListTools";
import { ActionNote } from "../features/ui/ActionNote";
import { OK_MS, useExpire } from "../features/ui/useExpire";
import { useRefocus } from "../features/ui/useRefocus";
import { useCursorList } from "../features/list/useCursorList";
import { auditLabel } from "../features/history/auditLabel";
import { HistoryStorage } from "../features/history/HistoryStorage";
import { auditDetail, auditUser } from "../serverText";
import { AuditPrune, JobDeleteDialog, JobsCleanup } from "../features/history/HistoryDelete";
import { Card, PageHead, State, searchEmpty } from "../ui";
import { localeTag, useT } from "../i18n";

interface Row {
  id: number;
  at: number;
  user: string;
  action: string;
  detail: string;
  ip: string;
}
type Job = JobRowInfo;

const PAGE = 25;

// Shortcuts for the search on the server (not a filter on the rows already loaded, which would be misleading in a paged list).
// No underscores: "_" is a wildcard in a LIKE search.
const JOB_SHORTCUTS = [
  { id: "gagal", label: "ops.act.failed" },
  { id: "antre", label: "tray.queued" },
  { id: "berjalan", label: "svc.state.running" },
  { id: "timeout", label: "ops.act.timeout" },
];
const AUDIT_SHORTCUTS = [
  { id: "login", label: "ops.act.login" },
  { id: "fail", label: "ops.act.failed" },
  { id: "backup", label: "nav.backup" },
  { id: "clean", label: "ops.act.cleanup" },
  { id: "token", label: "ops.act.token" },
];

/** Shortcuts send server codes ("gagal", "clean"), so the search field only shows what was typed: in an English panel "gagal" is not a word of the user. */
function useShortcut(list: { q: string; setQ: (s: string) => void }) {
  const [pick, setPick] = useState("");
  const go = (id: string, q: string) => { setPick(id); list.setQ(q); };
  return { pick, typed: pick ? "" : list.q, choose: (id: string) => go(id, id), type: (q: string) => go("", q), clear: () => go("", "") };
}
type Shortcut = ReturnType<typeof useShortcut>;

function Shortcuts({ items, s, label }: { items: { id: string; label: string }[]; s: Shortcut; label: string }) {
  const t = useT();
  return <FacetBar label={label} value={s.pick || "all"} onChange={(id) => (id === "all" ? s.clear() : s.choose(id))} facets={[{ id: "all", label: t("list.all"), count: 0 }, ...items.map((i) => ({ ...i, label: t(i.label), count: 0 }))]} counts={false} />;
}

function Tools({ id, label, hint, s, list }: { id: string; label: string; hint: string; s: Shortcut; list: { rows: unknown[]; total: number; searching: boolean; loading: boolean; error: string } }) {
  const t = useT();
  const { total, searching } = list;
  const shown = list.rows.length;
  const n = (v: number) => v.toLocaleString(localeTag());
  const known = shown > 0 || (!list.loading && !list.error); // while loading (or after a failure) the count is not known yet, so do not say "Empty"
  return (
    <div className="list-tools">
      <div className="field list-search">
        <label htmlFor={id}>{label}</label>
        <div className="search-wrap">
          <Search size={18} className="icon" aria-hidden="true" />
          <input id={id} type="search" value={s.typed} onChange={(e) => s.type(e.target.value)} maxLength={80} autoComplete="off" placeholder={hint} />
        </div>
      </div>
      <p className="small muted" role="status" aria-live="polite">
        {!known ? "" : total === 0 ? (searching ? t("ops.noMatch") : t("list.empty")) : shown >= total ? t(searching ? "ops.act.countMatch" : "ops.act.countRec", { n: total }) : t(searching ? "ops.act.showingMatch" : "ops.act.showing", { shown: n(shown), total: n(total) })}
      </p>
    </div>
  );
}

function More({ hasMore, busy, onMore, what }: { hasMore: boolean; busy: boolean; onMore: () => void; what: string }) {
  const t = useT();
  if (!hasMore) return null;
  return (
    <div className="pager">
      <button type="button" className="btn" disabled={busy} onClick={onMore}>
        {busy ? t("state.loading") : t(what)}
      </button>
    </div>
  );
}

export default function Activity() {
  const t = useT();
  const audit = useCursorList<Row>("/api/audit", PAGE);
  const jobs = useCursorList<Job>("/api/jobs", PAGE);
  const [open, setOpen] = useState<number | null>(null);
  const [del, setDel] = useState<Job | null>(null);
  // The message appears in the card whose button was pressed: the audit table alone can be several screens long.
  const [msg, setMsg] = useState<{ at: "audit" | "jobs"; text: string } | null>(null);
  useExpire(msg, () => setMsg(null), OK_MS);
  useRefocus();
  const auditPick = useShortcut(audit);
  const jobPick = useShortcut(jobs);
  const admin = getRole() === "admin";
  const done = (at: "audit" | "jobs") => (text: string) => {
    setMsg({ at, text });
    void jobs.reload();
    void audit.reload();
  };
  const said = (at: "audit" | "jobs") => <ActionNote note={msg?.at === at ? { tone: "ok", text: msg.text } : null} />;
  const anyActive = jobs.rows.some((j) => isActive(j.status));
  const reloadJobs = jobs.refresh;
  // While a process is queued/running, reload the list every 3 seconds so that status and duration keep moving.
  useEffect(() => {
    if (!anyActive) return;
    const h = setInterval(() => void reloadJobs(), 3000);
    return () => clearInterval(h);
  }, [anyActive, reloadJobs]);
  return (
    <>
      <PageHead title={t("nav.activity")} desc={t("ops.act.desc")} />
      <Card title={t("ops.act.audit")}>
        {said("audit")}
        <p className="small muted">{t("ops.act.auditNote")}</p>
        <Shortcuts items={AUDIT_SHORTCUTS} s={auditPick} label={t("ops.act.auditShortcuts")} />
        <Tools id="audit-q" label={t("ops.act.auditSearch")} hint={t("ops.act.auditHint")} s={auditPick} list={audit} />
        <State loading={audit.loading && audit.rows.length === 0} error={audit.error} stale={audit.rows.length > 0} empty={!audit.loading && audit.rows.length === 0} emptyState={audit.searching ? searchEmpty(t, auditPick.typed, auditPick.clear) : { kind: "start", icon: ScrollText, title: t("empty.audit.t"), desc: t("empty.audit.d") }} onRetry={audit.reload}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack audit-tbl">
              <thead>
                <tr>
                  <th scope="col">{t("ops.col.time")}</th>
                  <th scope="col">{t("ops.col.user")}</th>
                  <th scope="col">{t("ops.col.action")}</th>
                  <th scope="col">{t("ops.col.detail")}</th>
                  <th scope="col">IP</th>
                </tr>
              </thead>
              <tbody>
                {audit.rows.map((r) => (
                  <tr key={r.id}>
                    <td data-label={t("ops.col.time")} className="nowrap">{fmtTime(r.at)}</td>
                    <td data-label={t("ops.col.user")} className="mono">{r.user ? auditUser(r.user) : "-"}</td>
                    <td data-label={t("ops.col.action")}>
                      <span className="job-name">{auditLabel(r.action)}</span>
                      {auditLabel(r.action) !== r.action && <span className="mono small muted job-raw">{r.action}</span>}
                    </td>
                    <td data-label={t("ops.col.detail")} className="mono cell-trunc" title={auditDetail(r.detail)}>
                      {auditDetail(r.detail) || "-"}
                    </td>
                    <td data-label={"IP"} className="mono">{r.ip}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <More hasMore={audit.hasMore} busy={audit.loadingMore} onMore={audit.more} what="ops.act.moreRec" />
        </State>
        {admin && <AuditPrune nowSec={Math.floor(Date.now() / 1000)} onDone={done("audit")} />}
      </Card>
      <Card title={t("ops.act.jobs")} action={admin ? <JobsCleanup onDone={done("jobs")} /> : undefined}>
        {said("jobs")}
        <Shortcuts items={JOB_SHORTCUTS} s={jobPick} label={t("ops.act.jobShortcuts")} />
        <Tools id="jobs-q" label={t("ops.act.jobSearch")} hint={t("ops.act.jobHint")} s={jobPick} list={jobs} />
        <State loading={jobs.loading && jobs.rows.length === 0} error={jobs.error} stale={jobs.rows.length > 0} empty={!jobs.loading && jobs.rows.length === 0} emptyState={jobs.searching ? searchEmpty(t, jobPick.typed, jobPick.clear) : { kind: "start", icon: ListChecks, title: t("empty.jobs.t"), desc: t("empty.jobs.d") }} onRetry={jobs.reload}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack job-table">
              <thead>
                <tr>
                  <th scope="col">{t("ops.col.time")}</th>
                  <th scope="col">{t("ops.job.process")}</th>
                  <th scope="col">{t("apps.col.status")}</th>
                  <th scope="col" className="col-low">{t("ops.job.duration")}</th>
                  <th scope="col"><span className="sr">{t("ops.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {jobs.rows.map((j) => (
                  <tr key={j.id}>
                    <td data-label={t("ops.col.time")} className="nowrap">{fmtTime(j.at)}</td>
                    <th scope="row">
                      <span className="job-name">{jobLabel(j.action)}</span>
                      {jobLabel(j.action) !== j.action && <span className="mono small muted job-raw">{j.action}</span>}
                      <span className="small muted job-raw">{j.user || "-"}</span>
                    </th>
                    <td data-label={t("apps.col.status")}>
                      <StatusChip s={j.status} />
                      {j.reason && <span className="small job-raw job-why">{failReason(j.reason)}</span>}
                    </td>
                    <td data-label={t("ops.job.duration")} className="mono col-low">{durationOf(j)}</td>
                    <td className="cell-end">
                      <div className="job-acts">
                        <button type="button" className="btn btn-sm" onClick={() => setOpen(j.id)}>
                          <ScrollText size={16} aria-hidden="true" /> {t("ops.job.view")}
                          <span className="sr"> {jobLabel(j.action)}</span>
                        </button>
                        {admin && !isActive(j.status) && (
                          <button type="button" className="btn btn-sm btn-icon" onClick={() => setDel(j)} aria-label={t("ops.del.oneAria", { name: jobLabel(j.action) })} title={t("ops.del.verb")}>
                            <Trash2 size={16} aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <More hasMore={jobs.hasMore} busy={jobs.loadingMore} onMore={jobs.more} what="ops.act.moreJob" />
        </State>
      </Card>
      <HistoryStorage />
      {open !== null && <JobDetail id={open} onClose={() => setOpen(null)} />}
      {del && <JobDeleteDialog id={del.id} name={jobLabel(del.action)} onClose={() => setDel(null)} onDone={() => done("jobs")(t("ops.del.doneMsg", { n: 1 }))} />}
    </>
  );
}
