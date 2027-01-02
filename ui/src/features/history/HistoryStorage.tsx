import { useEffect, useState } from "react";
import { errText, fmtTime, get, post } from "../../api";
import { getRole } from "../../api";
import { fmtBytes } from "../../lib";
import { localeTag, useT } from "../../i18n";
import { Alert, Card, ConfirmDialog, Field, Form, FormEnd, Send, State, inRange, useLoad } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";
import { MIN_AUDIT_DAYS, MIN_JOBS_DAYS, parseDays, parseHistInfo, type HistInfo } from "./model";

type Pruned = { audit: number; jobs: number };

/** What the panel stores, since when and for how long; the retention of the audit log and the jobs can be changed. */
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
    // only when the server value changes (first load or after saving)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [info?.audit_days, info?.jobs_days]);

  const max = info?.max_days ?? 3650;
  const a = parseDays(audit, MIN_AUDIT_DAYS, max);
  const j = parseDays(jobs, MIN_JOBS_DAYS, max);
  const changed = !!info && (a !== info.audit_days || j !== info.jobs_days);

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
    <Card title={t("ops.hist.title")}>
      <p className="small muted">{t("ops.hist.hint", { min: MIN_AUDIT_DAYS })}</p>
      <State loading={q.loading && !q.data} error={q.error || (q.data !== null && !info) ? [t("ops.hist.bad"), q.error].filter(Boolean).join(" ") : ""} onRetry={q.reload} skeleton="rows">
        {info && <Body info={info} />}
      </State>
      {info && (
        <Form
          className="stack"
          onSubmit={() => {
            if (viewer || busy || !(changed || now)) return;
            if (now) setConfirm(true);
            else void save();
          }}
        >
          <div className="grid2">
            <Field label={t("ops.hist.auditDays")} hint={t("ops.hist.rangeHint", { min: MIN_AUDIT_DAYS, max })} need={!audit} err={inRange(audit, MIN_AUDIT_DAYS, max)} late={/^\d{1,2}$/.test(audit)}>
              {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} type="text" inputMode="numeric" placeholder="365" value={audit} disabled={viewer} onChange={(e) => setAudit(e.target.value.trim())} />}
            </Field>
            <Field label={t("ops.hist.jobsDays")} hint={t("ops.hist.rangeHint", { min: MIN_JOBS_DAYS, max })} need={!jobs} err={inRange(jobs, MIN_JOBS_DAYS, max)} late={/^\d{1,2}$/.test(jobs)}>
              {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} type="text" inputMode="numeric" placeholder="90" value={jobs} disabled={viewer} onChange={(e) => setJobs(e.target.value.trim())} />}
            </Field>
          </div>
          <label className="check">
            <input type="checkbox" checked={now} disabled={viewer} onChange={(e) => setNow(e.target.checked)} />
            {t("ops.hist.applyNow")}
          </label>
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <FormEnd className="form-end form-end-start" why={viewer ? t("ops.hist.viewer") : !(changed || now) && t("form.clean")} ready={t("form.unsaved")}>
            <Send busy={busy}>{busy ? t("system.cl.working") : t("ops.hist.save")}</Send>
          </FormEnd>
        </Form>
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
                <td className="mono">{r.rows.toLocaleString(localeTag())}</td>
                <td>
                  <span className="mono">{t("ops.hist.days", { n: r.keep_days })}</span>
                  {r.editable && <span className="small muted block">{t("ops.hist.keepMin", { n: r.keep_min.toLocaleString(localeTag()) })}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
