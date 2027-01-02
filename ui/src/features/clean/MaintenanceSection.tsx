import { useState } from "react";
import { get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { ConfirmDialog, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { AgentsSection } from "./AgentsSection";
import { LockedWhy } from "./LockedWhy";
import { parseOptimize, taskRunnable, type OptTask } from "./model";

const KEY: Record<OptTask["id"], { name: string; why: string }> = {
  "op:saved-state": { name: "system.cl.op.saved", why: "system.cl.op.savedWhy" },
  "op:ql-cache": { name: "system.cl.op.ql", why: "system.cl.op.qlWhy" },
};

/** Running apps could not be checked: it is not known whether there is anything to do, so do not say "nothing". */
const blind = (x: OptTask) => x.id === "op:saved-state" && !x.procs_ok;

/** Orphaned scheduled jobs + macOS maintenance tasks. Everything is opt-in; the client sends only ids from a fixed list. */
export function MaintenanceSection({ tick = 0, onDone }: { tick?: number; onDone: (output: string, status: JobStatus) => void }) {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/clean/optimize"), [tick]);
  const data = parseOptimize(q.data);
  const bad = !!q.error || (q.data !== null && !data);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const tasks = data?.tasks ?? [];
  const runnable = tasks.filter((x) => taskRunnable(x) && !blind(x)).map((x) => x.id as string);
  const sel = [...picked].filter((id) => runnable.includes(id));
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <>
      <Fold title={t("system.cl.op.title")}>
        <p className="small muted">{t("system.cl.op.hint")}</p>
        <State loading={q.loading && !q.data} error={bad ? t("system.cl.op.bad") : ""} stale={!!data} onRetry={q.reload} skeleton="rows">
          <ul className="cgrid">
            {tasks.map((x) => {
              const can = runnable.includes(x.id);
              return (
                <li key={x.id} className="crow">
                  <label className={`clean-pick ${can ? "" : "is-locked"}`}>
                    <input type="checkbox" checked={can && picked.has(x.id)} disabled={!can} onChange={() => toggle(x.id)} aria-label={t("system.cl.pick", { label: t(KEY[x.id].name as never) })} />
                    <span>
                      <span className="clean-name">{t(KEY[x.id].name as never)}</span>
                      <span className="small muted block">{t(KEY[x.id].why as never, { days: x.days })}</span>
                      {blind(x) && <LockedWhy warn>{t("system.cl.op.procs")}</LockedWhy>}
                      {x.skipped > 0 && x.procs_ok && <span className="small muted block">{t("system.cl.op.skippedN", { n: x.skipped })}</span>}
                      {!can && !blind(x) && <span className="small muted block">{t("system.cl.op.nothing")}</span>}
                    </span>
                  </label>
                  <span className="mono csize">{can ? fmtBytes(x.bytes) : ""}</span>
                </li>
              );
            })}
          </ul>
        </State>
        {runnable.length > 0 && (
          <div className="sticky-bar">
            <span className="small" id="op-state" aria-live="polite">{sel.length === 0 ? t("system.cl.noneSel") : t("system.cl.selN", { n: sel.length })}</span>
            <span className="row-end">
              <button className="btn btn-danger" aria-describedby="op-state" onClick={() => setConfirm(true)} disabled={busy || sel.length === 0}>{t("system.cl.op.run")}</button>
            </span>
          </div>
        )}
        {confirm && (
          <ConfirmDialog
            title={t("system.cl.op.title2", { n: sel.length })}
            word={t("system.cl.word")}
            verb={t("system.cl.op.run")}
            onClose={() => setConfirm(false)}
            body={
              <div className="stack">
                <p>{t("system.cl.op.body", { list: tasks.filter((x) => sel.includes(x.id)).map((x) => t(KEY[x.id].name as never)).join(", ") })}</p>
                <p className="small muted">{t("system.cl.op.reauth")}</p>
              </div>
            }
            onConfirm={async () => {
              const r = await post<{ job: number }>("/api/clean/optimize/run", { ids: sel });
              setBusy(true);
              trackJob(r.job, t("system.cl.op.job"), (j) => {
                setBusy(false);
                setPicked(new Set());
                q.reload();
                onDone(j.output, j.status);
              });
            }}
          />
        )}
      </Fold>
      {data && <AgentsSection data={data.agents} reload={q.reload} onDone={onDone} />}
    </>
  );
}
