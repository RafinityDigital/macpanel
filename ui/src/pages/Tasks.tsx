import { useEffect, useState } from "react";
import { CalendarClock, Cog, Pause, Pencil, Play, Plus, RotateCw, Trash2 } from "lucide-react";
import { errText, get, post } from "../api";
import { getRole } from "../role";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { LogDialog } from "../features/logs/LogView";
import { splitLog } from "../features/logs/model";
import { useBusy } from "../features/manage/busy";
import AddTask, { TypeIcon, type TaskDef } from "../features/tasks/AddTask";
import { parseTaskCommand } from "../features/tasks/command";
import { RunsDialog } from "../features/tasks/RunsDialog";
import LaravelHints from "../features/tasks/LaravelHints";
import { describe } from "../features/tasks/schedule";
import { lastResult, taskState, type Kind } from "../features/tasks/state";
import { useNoteExpire } from "../features/ui/useExpire";
import { Alert, Card, Chip, ConfirmDialog, PageHead, State, TabPanel, Tabs, usePoll } from "../ui";
import { useT } from "../i18n";

/** Status from `macpanel worker|job list` for tasks that are stored switched off: paused, or restored from a backup and not turned on yet. */
const OFF = "nonaktif";

type Note = { tone: "ok" | "bad"; text: string } | null;

interface Task {
  name: string;
  status: string;
  pid: string;
  exit: string;
  schedule: string;
  cmd?: string;
  /** Lines of its script that still call `lab`, the old name of macpanel; [0] = its command does. */
  old_name?: number[];
}

export default function Tasks({ sub = "" }: { sub?: string }) {
  const t = useT();
  const [kind, setKind] = useState<Kind>(sub === "job" ? "job" : "worker");
  const [adding, setAdding] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  // The tab changes through the address or the Back button: a message about a worker does not follow to the cron tab.
  useEffect(() => { if (sub === "job" || sub === "worker") { setKind(sub); setNote(null); } }, [sub]);
  // Goes up whenever a task is created outside the list (the Add dialog, the Laravel suggestion), so that the list is reloaded.
  const [rev, setRev] = useState(0);
  const noun = t(kind === "worker" ? "dev.task.noun.worker" : "dev.task.noun.job");
  return (
    <>
      <PageHead
        title={t("nav.tasks")}
        desc={t("dev.task.desc")}
        action={
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus size={18} aria-hidden="true" />
            {t("dev.task.add", { noun })}
          </button>
        }
      />
      <Tabs
        label={t("dev.task.kinds")}
        value={kind}
        onChange={(k) => {
          setKind(k as Kind);
          setNote(null);
        }}
        tabs={[
          { id: "worker", label: t("dev.task.tab.worker") },
          { id: "job", label: t("dev.task.tab.job") },
        ]}
      />
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <TabPanel id={kind}>
        {/* key: workers and cron each have a list. Without it the worker list shows briefly in the cron tab, and its buttons send a worker name as cron. */}
        <TaskList key={kind} kind={kind} rev={rev} noun={noun} setNote={setNote} onAdd={() => setAdding(true)} />
      </TabPanel>
      <LaravelHints onChanged={() => setRev((n) => n + 1)} />
      {adding && (
        <AddTask
          kind={kind}
          onClose={() => setAdding(false)}
          onDone={() => {
            setAdding(false);
            setNote({ tone: "ok", text: t("manage.task.added") });
            setRev((n) => n + 1);
          }}
        />
      )}
    </>
  );
}

function TaskList({ kind, rev, noun, setNote, onAdd }: { kind: Kind; rev: number; noun: string; setNote: (n: Note) => void; onAdd: () => void }) {
  const t = useT();
  // Status, PID, and exit code change on their own (a worker dies, cron runs), so the list is reloaded regularly while the tab is visible.
  const { data, error, loading, reload } = usePoll(() => get<{ tasks: Task[] }>(`/api/tasks/${kind}`), 15000, [kind, rev]);
  const tasks = data?.tasks ?? [];
  const failed = (x: Task) => lastResult(x.exit).tone === "bad";
  const facets = [...new Set(tasks.map((x) => x.status).filter(Boolean))].sort().map((st) => ({ id: st, label: taskState(kind, st).label, test: (x: Task) => x.status === st }));
  if (kind === "job" && tasks.some(failed)) facets.push({ id: "failed", label: t("dev.task.f.failed"), test: failed });
  const lv = useListView(tasks, (x) => `${x.name} ${x.status} ${taskState(kind, x.status).label} ${x.schedule ?? ""} ${x.cmd ?? ""} ${describe(x.schedule ?? "")}`, undefined, facets);
  const [rm, setRm] = useState<string | null>(null);
  const [log, setLog] = useState<string | null>(null);
  const [runs, setRuns] = useState<string | null>(null);
  const [editing, setEditing] = useState<TaskDef | null>(null);
  const admin = getRole() === "admin"; // only admins may read the logs of a task; the server refuses the others
  const busy = useBusy();

  const openEdit = (n: string) =>
    busy.run(n, async () => {
      setNote(null);
      try {
        setEditing(await get<TaskDef>(`/api/tasks/${kind}/${n}`));
      } catch (x) {
        setNote({ tone: "bad", text: errText(x) });
      }
    });
  const act = (n: string, what: "restart" | "enable" | "disable") =>
    busy.run(n, async () => {
      setNote(null);
      try {
        if (what === "enable") await post(`/api/tasks/${kind}/${n}/enable`, {});
        else if (what === "disable") await post(`/api/tasks/${kind}/${n}/disable`, {});
        else await post(`/api/tasks/${kind}/${n}/restart`, {});
        setNote({ tone: "ok", text: t(what === "enable" ? "dev.task.enabled" : what === "disable" ? "dev.task.paused" : kind === "job" ? "dev.task.ranNow" : "dev.task.restarted", { name: n }) });
        setTimeout(reload, 600);
      } catch (x) {
        setNote({ tone: "bad", text: errText(x) });
      }
    });
  const old = tasks.filter((x) => x.old_name?.length).map((x) => t(x.old_name![0] ? "dev.task.old.lines" : "dev.task.old.cmd", { name: x.name, kind, lines: x.old_name!.join(", "), n: x.old_name!.length }));
  return (
    <>
      {old.length > 0 && <Alert tone="warn">{t("dev.task.old", { list: old.join("; ") })}</Alert>}
      <Card>
        <State
          loading={loading && !data}
          error={error}
          stale={!!data}
          empty={!!data && data.tasks.length === 0}
          emptyState={{
            kind: "start",
            icon: kind === "worker" ? Cog : CalendarClock,
            title: t(kind === "worker" ? "empty.task.worker.t" : "empty.task.job.t"),
            desc: t(kind === "worker" ? "empty.task.worker.d" : "empty.task.job.d"),
            action: { label: t("dev.task.add", { noun }), icon: Plus, onClick: onAdd },
          }}
          onRetry={reload}
        >
          <FilterTabs lv={lv} label={t("dev.task.filterStatus")} />
          <ListSearch lv={lv} label={t("list.search")} hint={t("dev.task.searchHint")} />
          {lv.filteredCount === 0 ? <ListEmpty lv={lv} /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack">
              <thead>
                <tr>
                  <th scope="col">{t("dev.col.name")}</th>
                  <th scope="col">{t("apps.col.status")}</th>
                  <th scope="col">PID</th>
                  <th scope="col">{t("dev.task.lastExit")}</th>
                  <th scope="col">{kind === "job" ? t("dev.task.schedule") : t("dev.task.mode")}</th>
                  <th scope="col" className="col-low">{t("dev.task.typeCmd")}</th>
                  <th scope="col">
                    <span className="sr">{t("dev.col.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((x) => {
                  const st = taskState(kind, x.status);
                  const last = lastResult(x.exit);
                  const cmd = parseTaskCommand(x.cmd ?? "");
                  return (
                  <tr key={x.name}>
                    <th scope="row" className="mono wrap-any">
                      {x.name}
                      <span className="small muted task-cmd" title={x.cmd ?? ""}><TypeIcon t={cmd.type} size={14} /> {cmd.text}</span>
                    </th>
                    <td data-label={t("apps.col.status")}>
                      <Chip tone={st.tone}>{st.label}</Chip>
                      {st.why && <span className="small muted block">{t(st.why)}</span>}
                    </td>
                    <td className="mono" data-label="PID">{x.pid}</td>
                    <td data-label={t("dev.task.lastExit")}>{last.tone === "bad" ? <Chip tone="bad">{last.label}</Chip> : <span className={last.tone === "mute" ? "muted" : undefined}>{last.label}</span>}</td>
                    <td title={x.schedule} data-label={kind === "job" ? t("dev.task.schedule") : t("dev.task.mode")}>
                      {kind === "job" ? describe(x.schedule) : t("dev.task.always")}
                      {kind === "job" && !/^every /.test(x.schedule) && <span className="small muted mono block">{x.schedule}</span>}
                    </td>
                    <td className="mono cell-trunc col-low" title={x.cmd ?? ""} data-label={t("dev.task.typeCmd")}>
                      <TypeIcon t={cmd.type} /> {cmd.text}
                    </td>
                    <td className="cell-end">
                      <div className="row">
                        {x.status === OFF && (
                          <button className="btn" disabled={busy.has(x.name)} onClick={() => void act(x.name, "enable")}>
                            {t("dev.task.enable")}<span className="sr"> {x.name}</span>
                          </button>
                        )}
                        {admin && (
                          <>
                            <button className="btn" onClick={() => setRuns(x.name)}>
                              {t("dev.runs.btn")}<span className="sr"> {x.name}</span>
                            </button>
                            <button className="btn" onClick={() => setLog(x.name)}>
                              {t("apps.log")}<span className="sr"> {x.name}</span>
                            </button>
                          </>
                        )}
                        <button className="btn btn-icon" disabled={busy.has(x.name)} onClick={() => void openEdit(x.name)} aria-label={t("dev.task.editAria", { name: x.name })} title={t("dev.task.edit")}>
                          <Pencil size={18} aria-hidden="true" />
                        </button>
                        {x.status !== OFF && (
                          <>
                            {/* For cron, "restart" in launchd means running it right now, outside the schedule. */}
                            {kind === "job" ? (
                              <button className="btn btn-icon" disabled={busy.has(x.name)} onClick={() => void act(x.name, "restart")} aria-label={t("dev.task.runNowAria", { name: x.name })} title={t("dev.task.runNow")}>
                                <Play size={18} aria-hidden="true" />
                              </button>
                            ) : (
                              <button className="btn btn-icon" disabled={busy.has(x.name)} onClick={() => void act(x.name, "restart")} aria-label={t("dev.docker.restartAria", { name: x.name })} title={t("apps.restart")}>
                                <RotateCw size={18} aria-hidden="true" />
                              </button>
                            )}
                            <button className="btn btn-icon" disabled={busy.has(x.name)} onClick={() => void act(x.name, "disable")} aria-label={t("dev.task.pauseAria", { name: x.name })} title={t("dev.task.pause")}>
                              <Pause size={18} aria-hidden="true" />
                            </button>
                          </>
                        )}
                        <button className="btn btn-danger-ghost btn-icon" disabled={busy.has(x.name)} onClick={() => setRm(x.name)} aria-label={t("dev.docker.rmAria", { name: x.name })} title={t("apps.remove")}>
                          <Trash2 size={18} aria-hidden="true" />
                        </button>
                      </div>
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          )}
          <Pager lv={lv} />
        </State>
      </Card>
      {editing && (
        <AddTask
          kind={kind}
          edit={editing}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            setNote({ tone: "ok", text: t("dev.task.saved", { name: editing.name }) });
            reload();
          }}
        />
      )}
      {rm && (
        <ConfirmDialog
          title={t("dev.task.rmTitle", { noun, name: rm })}
          word={rm}
          verb={t("apps.remove")}
          body={<p>{t("dev.task.rmBody")}</p>}
          onConfirm={async () => {
            await post(`/api/tasks/${kind}/${rm}/remove`, { confirm: rm });
            setNote({ tone: "ok", text: t("manage.task.removed", { name: rm }) });
            reload();
          }}
          onClose={() => setRm(null)}
        />
      )}
      {runs && <RunsDialog kind={kind} name={runs} onClose={() => setRuns(null)} />}
      {log && <LogDialog title={t("apps.logTitle", { name: log })} file={log} load={async (n) => splitLog((await get<{ log: string }>(`/api/tasks/${kind}/${log}/logs?n=${n}`)).log)} onClose={() => setLog(null)} />}
    </>
  );
}
