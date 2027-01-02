import { useState } from "react";
import { Trash2 } from "lucide-react";
import { get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { Alert, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { OLD_DAYS, ageLabel, installerBytes, olderThan, parseInstallers } from "./model";

export const INST_PAGE = 8;

/** Old installers in Downloads/Desktop. The client sends only ids; the CLI scans again and moves them to the Trash. */
export function InstallerSection({ tick = 0, onDone }: { tick?: number; onDone: (output: string, status: JobStatus) => void }) {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/clean/installers"), [tick]);
  const data = parseInstallers(q.data);
  const rows = data?.rows ?? [];
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const lv = useListView(rows, (r) => `${r.name} ${r.where}`, INST_PAGE);
  const ids = new Set(rows.map((r) => r.id));
  const sel = [...picked].filter((id) => ids.has(id));
  const selBytes = installerBytes(rows, sel);
  const old = olderThan(rows, OLD_DAYS);
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <Fold title={t("system.cl.inst.title")} meta={rows.length > 0 ? t("system.cl.foldMeta", { n: rows.length, size: fmtBytes(installerBytes(rows, ids)) }) : undefined}>
      <p className="small muted">{t("system.cl.inst.hint")}</p>
      <State loading={q.loading && !q.data} error={q.error || (q.data !== null && !data) ? t("system.cl.inst.bad") : ""} stale={!!data} onRetry={q.reload} skeleton="rows">
        <>
          {data && data.unreadable.length > 0 && <Alert tone="warn">{t("system.cl.inst.unreadable", { list: data.unreadable.join(", ") })}</Alert>}
          {rows.length === 0 ? (
            <EmptyState kind="ok" compact title={t("system.cl.inst.none")} />
          ) : (
            <>
              <ListSearch lv={lv} label={t("system.cl.inst.search")} hint={t("system.cl.inst.searchHint")} minItems={INST_PAGE + 1} />
              {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
              <ul className="cgrid">
                {lv.view.rows.map((r) => (
                  <li key={r.id} className="crow">
                    <label className="clean-pick">
                      <input type="checkbox" checked={picked.has(r.id)} onChange={() => toggle(r.id)} aria-label={t("system.cl.pick", { label: r.name })} />
                      <span>
                        <span className="clean-name mono">{r.name}</span>
                        <span className="small muted block">{r.where} · {ageLabel(r.age_days)}</span>
                      </span>
                    </label>
                    <span className="mono csize">{fmtBytes(r.bytes)}</span>
                  </li>
                ))}
              </ul>
              <Pager lv={lv} />
              {data?.truncated && <p className="small muted">{t("system.cl.inst.truncated", { n: rows.length })}</p>}
            </>
          )}
        </>
      </State>
      {rows.length > 0 && (
        <div className="sticky-bar">
          <span className="small" id="inst-state" aria-live="polite">{sel.length === 0 ? t("system.cl.noneSel") : t("system.cl.sel", { n: sel.length, size: fmtBytes(selBytes) })}</span>
          <span className="row-end">
            <button className="btn" onClick={() => setPicked(new Set(old))} disabled={busy || old.length === 0}>
              {t("system.cl.inst.selOld", { days: OLD_DAYS, n: old.length })}
            </button>
            <button className="btn" onClick={() => setPicked(new Set())} disabled={busy || sel.length === 0}>{t("system.cl.inst.clear")}</button>
            <button className="btn btn-danger" aria-describedby="inst-state" onClick={() => setConfirm(true)} disabled={busy || sel.length === 0}>
              <Trash2 aria-hidden="true" size={16} /> {t("system.cl.inst.trash")}
            </button>
          </span>
        </div>
      )}
      {confirm && (
        <ConfirmDialog
          title={t("system.cl.inst.title2", { n: sel.length })}
          word={t("system.cl.word")}
          verb={t("system.cl.inst.trash")}
          onClose={() => setConfirm(false)}
          body={
            <div className="stack">
              <p>{t("system.cl.inst.body", { n: sel.length, size: fmtBytes(selBytes) })}</p>
              <ul className="bullets">
                {rows.filter((r) => picked.has(r.id)).slice(0, 8).map((r) => <li key={r.id} className="mono">{r.name}</li>)}
              </ul>
              {sel.length > 8 && <p className="small muted">{t("system.cl.more", { n: sel.length - 8 })}</p>}
              <p className="small muted">{t("system.cl.inst.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/clean/installers/trash", { ids: sel });
            setBusy(true);
            trackJob(r.job, t("system.cl.inst.job"), (j) => {
              setBusy(false);
              setPicked(new Set());
              q.reload();
              onDone(j.output, j.status);
            });
          }}
        />
      )}
    </Fold>
  );
}
