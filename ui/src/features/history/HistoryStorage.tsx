import { useEffect, useState } from "react";
import { Database } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { getRole } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { Alert, Card, ConfirmDialog, Field, State, useLoad } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";
import { MIN_AUDIT_DAYS, MIN_JOBS_DAYS, parseDays, parseHistInfo, type HistInfo } from "./model";

type Pruned = { audit: number; jobs: number };

/** Apa yang disimpan panel, sejak kapan, dan berapa lama; masa simpan audit dan job bisa diubah. */
export function HistoryStorage() {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/history/storage"));
  const info = parseHistInfo(q.data);
  const [audit, setAudit] = useState("");
  const [jobs, setJobs] = useState("");
  const [now, setNow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const [confirm, setConfirm] = useState(false);
  const viewer = getRole() === "viewer";

  useEffect(() => {
    if (info) {
      setAudit(String(info.audit_days));
      setJobs(String(info.jobs_days));
    }
    // hanya saat nilai server berubah (muat awal atau setelah disimpan)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [info?.audit_days, info?.jobs_days]);

  const max = info?.max_days ?? 3650;
  const a = parseDays(audit, MIN_AUDIT_DAYS, max);
  const j = parseDays(jobs, MIN_JOBS_DAYS, max);
  const changed = !!info && (a !== info.audit_days || j !== info.jobs_days);
  const aBad = audit !== "" && a === null;
  const jBad = jobs !== "" && j === null;
  const canSave = !viewer && !busy && a !== null && j !== null && (changed || now);

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await post<{ pruned: Pruned }>("/api/history/retention", { audit_days: a, jobs_days: j, apply_now: now });
      setMsg({ tone: "ok", text: now ? t("ops.hist.savedPruned", { audit: r.pruned.audit, jobs: r.pruned.jobs }) : t("ops.hist.saved") });
      setNow(false);
      q.reload();
    } catch (e) {
      setMsg({ tone: "bad", text: errText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={
        <span className="with-icon">
          <Database aria-hidden="true" size={18} /> {t("ops.hist.title")}
        </span>
      }
    >
      <p className="small muted">{t("ops.hist.hint", { min: MIN_AUDIT_DAYS })}</p>
      <State loading={q.loading && !q.data} error="" skeleton="rows">
        {q.error || (q.data !== null && !info) ? (
          <Alert tone="warn">{t("ops.hist.bad")}</Alert>
        ) : info ? (
          <Body info={info} />
        ) : null}
      </State>
      {info && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            if (!canSave) return;
            if (now) setConfirm(true);
            else void save();
          }}
        >
          <div className="grid2">
            <Field label={t("ops.hist.auditDays")} hint={aBad ? t("ops.hist.range", { min: MIN_AUDIT_DAYS, max }) : t("ops.hist.rangeHint", { min: MIN_AUDIT_DAYS, max })}>
              {(id, d) => <input id={id} aria-describedby={d} aria-invalid={aBad} type="text" inputMode="numeric" placeholder="365" value={audit} disabled={viewer} onChange={(e) => setAudit(e.target.value.trim())} />}
            </Field>
            <Field label={t("ops.hist.jobsDays")} hint={jBad ? t("ops.hist.range", { min: MIN_JOBS_DAYS, max }) : t("ops.hist.rangeHint", { min: MIN_JOBS_DAYS, max })}>
              {(id, d) => <input id={id} aria-describedby={d} aria-invalid={jBad} type="text" inputMode="numeric" placeholder="90" value={jobs} disabled={viewer} onChange={(e) => setJobs(e.target.value.trim())} />}
            </Field>
          </div>
          <label className="check">
            <input type="checkbox" checked={now} disabled={viewer} onChange={(e) => setNow(e.target.checked)} />
            {t("ops.hist.applyNow")}
          </label>
          {viewer && <p className="small muted">{t("ops.hist.viewer")}</p>}
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <div>
            <button className="btn btn-primary" type="submit" disabled={!canSave}>
              {busy ? t("system.cl.working") : t("ops.hist.save")}
            </button>
          </div>
        </form>
      )}
      {confirm && info && (
        <ConfirmDialog
          title={t("ops.hist.confirmTitle")}
          word={t("ops.hist.word")}
          verb={t("ops.hist.confirmVerb")}
          onClose={() => setConfirm(false)}
          body={<p>{t("ops.hist.confirmBody")}</p>}
          onConfirm={async () => {
            setConfirm(false);
            await save();
          }}
        />
      )}
    </Card>
  );
}

function Body({ info }: { info: HistInfo }) {
  const t = useT();
  const word = (id: string) => t(`ops.hist.t.${id}` as never);
  return (
    <>
      <ul className="list">
        <li className="list-row">
          <span>{t("ops.hist.size")}</span>
          <span className="mono">{fmtBytes(info.db_bytes + info.wal_bytes)}</span>
        </li>
      </ul>
      <div className="tbl-wrap">
        <table className="tbl hist-tbl">
          <thead>
            <tr>
              <th scope="col">{t("ops.hist.col.name")}</th>
              <th scope="col">{t("ops.hist.col.rows")}</th>
              <th scope="col">{t("ops.hist.col.keep")}</th>
            </tr>
          </thead>
          <tbody>
            {info.tables.map((r) => (
              <tr key={r.id}>
                <td>
                  {word(r.id)}
                  <span className="small muted block">{r.oldest > 0 ? t("ops.hist.since", { date: fmtTime(r.oldest) }) : t("ops.hist.noneYet")}</span>
                </td>
                <td className="mono">{r.rows}</td>
                <td>
                  <span className="mono">{t("ops.hist.days", { n: r.keep_days })}</span>
                  {r.editable && <span className="small muted block">{t("ops.hist.keepMin", { n: r.keep_min })}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
