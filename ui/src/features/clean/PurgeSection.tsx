import { useState } from "react";
import { PackageX, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { Alert, Chip, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import { Fold } from "../ui/Fold";
import { useExpire } from "../ui/useExpire";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { LockedWhy } from "./LockedWhy";
import { parsePurge, purgeBytes, purgeable, scanAge } from "./model";

export const PURGE_PAGE = 8;

/** node_modules/vendor of inactive projects. The client sends only ids; the CLI scans again and refuses anything that is not eligible. */
export function PurgeSection({ tick = 0, onDone }: { tick?: number; onDone: (output: string, status: JobStatus) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ purge: unknown }>("/api/clean/purge"), [tick]);
  const raw = q.data?.purge;
  const data = parsePurge(raw);
  const bad = !!q.error || (q.data !== null && raw !== null && !data);
  const rows = data?.rows ?? [];
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);
  const lv = useListView(rows, (r) => r.project, PURGE_PAGE);
  const okIds = purgeable(rows);
  const sel = [...picked].filter((id) => okIds.includes(id));
  const selBytes = purgeBytes(rows, sel);
  const now = Math.floor(Date.now() / 1000);
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  // Only a new scan result clears the selection. `tick` also goes up when another section finishes, and that must not remove the ticks here.
  // It is cleared during render, not in useEffect (see CleanSection).
  const at = data?.at;
  const [pickedAt, setPickedAt] = useState(at);
  if (pickedAt !== at) {
    setPickedAt(at);
    setPicked(new Set());
  }

  const scan = () => {
    setBusy(true);
    setErr("");
    post<{ job: number }>("/api/clean/purge/scan", {})
      .then((r) =>
        trackJob(r.job, t("system.cl.pg.job"), (j) => {
          setBusy(false);
          if (j.status !== "ok") setErr(t("system.an.oneFailed"));
          setPicked(new Set());
          q.reload();
        }),
      )
      .catch((e) => {
        setErr(errText(e));
        setBusy(false);
      });
  };

  return (
    <Fold title={t("system.cl.pg.title")} meta={okIds.length > 0 ? t("system.cl.foldCan", { n: okIds.length, size: fmtBytes(purgeBytes(rows, okIds)) }) : undefined}>
      <p className="small muted">{t("system.cl.pg.hint")}</p>
      <State loading={q.loading && !q.data} error={bad ? t("system.cl.pg.bad") : ""} stale={!!data} onRetry={q.reload} skeleton="rows">
        {!data ? (
          <EmptyState kind="start" compact icon={PackageX} title={t("system.cl.pg.none")} desc={t("empty.scan.d")} action={{ label: t(busy ? "system.cl.working" : "system.cl.pg.find"), onClick: scan, disabled: busy }} />
        ) : (
          <>
            {!data.complete && <Alert tone="warn">{t("system.cl.pg.stopped")}</Alert>}
            {data.unreadable.length > 0 && <Alert tone="warn">{t("system.cl.pg.unreadable", { list: data.unreadable.join(", ") })}</Alert>}
            {!data.procs_ok && <Alert tone="warn">{t("system.cl.pg.procs")}</Alert>}
            {!data.nginx_ok && <Alert tone="warn">{t("system.cl.pg.nginx")}</Alert>}
            {rows.length === 0 ? (
              <EmptyState kind="ok" compact title={t("system.cl.pg.empty")} />
            ) : (
              <>
                <p className="small muted">{t("system.cl.pg.meta", { age: scanAge(data.at, now), n: rows.length, size: fmtBytes(data.total), ok: fmtBytes(data.ok_total) })}</p>
                <ListSearch lv={lv} label={t("system.cl.pg.search")} hint={t("system.cl.pg.searchHint")} minItems={PURGE_PAGE + 1} />
                {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
                <ul className="cgrid">
                  {lv.view.rows.map((r) => (
                    <li key={r.id} className="crow">
                      <label className={`clean-pick ${r.state === "ok" ? "" : "is-locked"}`}>
                        <input type="checkbox" checked={r.state === "ok" && picked.has(r.id)} disabled={r.state !== "ok"} onChange={() => toggle(r.id)} aria-label={t("system.cl.pg.pick", { label: r.project })} />
                        <span>
                          <span className="clean-name mono wrap-any">{r.project}</span>
                          <span className="small muted block">
                            {t(r.kind === "node" ? "system.cl.pg.node" : "system.cl.pg.php")} · {t("system.cl.pg.idle", { span: t("fmt.day", { n: r.idle_days }) })}
                          </span>
                          {r.state === "ok" ? <Chip tone="ok">{t("system.cl.pg.st.ok")}</Chip> : <LockedWhy>{t(`system.cl.pg.st.${r.state}` as never, { n: data.days })}</LockedWhy>}
                        </span>
                      </label>
                      <span className="mono csize">{fmtBytes(r.bytes)}</span>
                    </li>
                  ))}
                </ul>
                <Pager lv={lv} />
                {data.truncated && <p className="small muted">{t("system.cl.pg.truncated", { n: rows.length })}</p>}
              </>
            )}
          </>
        )}
      </State>
      {okIds.length > 0 && (
        <div className="sticky-bar">
          <span className="small" id="pg-state" aria-live="polite">{sel.length === 0 ? t("system.cl.noneSel") : t("system.cl.sel", { n: sel.length, size: fmtBytes(selBytes) })}</span>
          <span className="row-end">
            <button className="btn" onClick={() => setPicked(new Set(okIds))} disabled={busy || sel.length === okIds.length}>
              {t("system.cl.pg.selOk", { n: okIds.length })}
            </button>
            <button className="btn" onClick={() => setPicked(new Set())} disabled={busy || sel.length === 0}>{t("system.cl.pg.clear")}</button>
            <button className="btn btn-danger" aria-describedby="pg-state" onClick={() => setConfirm(true)} disabled={busy || sel.length === 0}>
              <Trash2 aria-hidden="true" size={16} /> {t("system.cl.pg.remove")}
            </button>
          </span>
        </div>
      )}
      {err && <Alert>{err}</Alert>}
      {confirm && (
        <ConfirmDialog
          title={t("system.cl.pg.title2", { n: sel.length })}
          word={t("system.cl.word")}
          verb={t("system.cl.pg.remove")}
          onClose={() => setConfirm(false)}
          body={
            <div className="stack">
              <p>{t("system.cl.pg.body", { n: sel.length, size: fmtBytes(selBytes) })}</p>
              <ul className="bullets">
                {rows.filter((r) => sel.includes(r.id)).slice(0, 8).map((r) => <li key={r.id} className="mono wrap-any">{r.project}/{t(r.kind === "node" ? "system.cl.pg.node" : "system.cl.pg.php")}</li>)}
              </ul>
              {sel.length > 8 && <p className="small muted">{t("system.cl.more", { n: sel.length - 8 })}</p>}
              <p className="small muted">{t("system.cl.pg.reinstall")}</p>
              <p className="small muted">{t("system.cl.pg.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/clean/purge/run", { ids: sel });
            setBusy(true);
            trackJob(r.job, t("system.cl.pg.remove"), (j) => {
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
