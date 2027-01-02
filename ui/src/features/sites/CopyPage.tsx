import { useEffect, useState } from "react";
import { GitBranch, RefreshCw, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { jobLabel, trackJob } from "../../jobs";
import { can, isOperator } from "../../role";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { JobDetail } from "../jobs/JobDetail";
import { jobFail } from "../php/reason";
import { Fold } from "../ui/Fold";
import { useNoteExpire } from "../ui/useExpire";
import { CopyNotes, RemoveCopy } from "./Branches";
import { copyBusy, copyState, dataText, dbPicked, hostOf, netText, type Check, type CopyRow, type Previews } from "./copies";

type Note = { tone: "ok" | "bad"; text: string } | null;

/** Lets the app in this copy reach other services, for a while. For an admin: real keys in its database work again meanwhile. */
function Outgoing({ c, onChanged }: { c: CopyRow; onChanged: () => Promise<void> }) {
  const t = useT();
  const [time, setTime] = useState("1h");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const on = netText(c, t);
  const set = async (value: string) => {
    setBusy(true);
    setNote(null);
    try {
      await post(`/api/sites/${c.name}/preview/net`, { for: value });
      await onChanged();
      setNote({ tone: "ok", text: t(value === "off" ? "prv.net.closed" : "prv.net.opened") });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("prv.net.t")}>
      <p className="small">{on || t("prv.net.off")}</p>
      {on ? (
        <div><button type="button" className="btn" disabled={busy} onClick={() => void set("off")}>{busy ? t("common.processing") : t("prv.net.close")}</button></div>
      ) : (
        <>
          <div className="pub-time">
            <Field label={t("prv.net.for")}>
              {(id) => (
                <select id={id} aria-describedby="prv-net-d" value={time} disabled={busy} onChange={(e) => setTime(e.target.value)}>
                  {["1h", "8h", "always"].map((v) => <option key={v} value={v}>{t(`prv.net.${v}`)}</option>)}
                </select>
              )}
            </Field>
            <button type="button" className="btn" disabled={busy} onClick={() => void set(time)}>{busy ? t("common.processing") : t("prv.net.open")}</button>
          </div>
          <p id="prv-net-d" className="small muted">{t("prv.net.forH")} {t("common.reauth")}</p>
        </>
      )}
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
    </Card>
  );
}

/** The first tab of a test copy: what it is, and what only a copy has. Everything about the site itself is set at its parent. */
export function CopyPage({ name, parent }: { name: string; parent: string }) {
  const t = useT();
  const q = useLoad(() => get<Previews>(`/api/sites/${parent}/previews`), [parent, name]);
  const [asking, setAsking] = useState<"refill" | "remove" | null>(null);
  const [sending, setSending] = useState(false);
  const [log, setLog] = useState(0);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const c = q.data?.copies.find((x) => x.name === name);
  const st = c && copyState(c, t);
  const busy = !!c && copyBusy(c);
  // Copying the data again takes the database of the parent, which a role that an admin made may not have.
  const asks = isOperator() && c?.data === "copy";
  const picked = useLoad(async () => asks && dbPicked(await get<Check>(`/api/sites/${parent}/previews/check`)), [parent, asks]);
  const { reload } = q;
  useEffect(() => {
    if (!busy) return;
    const h = setInterval(() => void reload(), 4000); // a push can have started it, so there may be no job here to wait for
    return () => clearInterval(h);
  }, [busy, reload]);
  const follow = (job: number, label: string) => {
    trackJob(job, label, (j) => {
      if (j.status !== "ok") setNote({ tone: "bad", text: jobFail(j.output) });
      void reload();
    });
    void reload();
  };
  const send = async (act: () => Promise<void>) => {
    setSending(true);
    setNote(null);
    try {
      await act();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setSending(false);
    }
  };
  const update = () => send(async () => follow((await post<{ job: number }>(`/api/sites/${name}/preview/update`, {})).job, jobLabel(`preview_update ${name}`)));
  const keep = () => send(async () => {
    await post(`/api/sites/${name}/preview/keep`, {});
    setNote({ tone: "ok", text: t("prv.kept", { host: hostOf(name) }) });
    void reload();
  });
  return (
    <>
      <Card title={t("prv.one.t")} icon={GitBranch} action={<a className="btn" href={`#/website/${parent}/cabang`}>{t("prv.one.all", { parent })}</a>}>
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          {q.data && !c && <EmptyState kind="off" compact icon={GitBranch} title={t("err.sites.copy_missing")} />}
          {c && st && (
            <>
              <dl className="kv">
                <div><dt>{t("prv.one.branch")}</dt><dd className="mono wrap-any">{c.branch}</dd></div>
                <div><dt>{t("prv.one.parent")}</dt><dd><a className="row-link mono wrap-any" href={`#/website/${parent}`}>{hostOf(parent)}</a></dd></div>
                <div><dt>{t("prv.one.state")}</dt><dd><Chip tone={st.tone} busy={copyBusy(c)}>{st.text}</Chip></dd></div>
                <div><dt>{t("prv.one.data")}</dt><dd>{dataText(c, t)}</dd></div>
              </dl>
              <CopyNotes c={c} days={q.data!.limits.remind_days} />
              <div className="row">
                {c.state === "ok" && c.old && <button type="button" className="btn" disabled={sending} onClick={() => void keep()}>{t("prv.keep")}</button>}
                {c.job > 0 && c.state !== "ok" && <button data-read type="button" className="btn" onClick={() => setLog(c.job)}>{t("prv.log")}</button>}
                {!busy && <button type="button" className="btn" disabled={sending} onClick={() => void update()}><RefreshCw size={18} aria-hidden="true" />{t("prv.update")}</button>}
                {c.data === "copy" && !busy && (!isOperator() || picked.data) && <button type="button" className="btn" disabled={sending} onClick={() => setAsking("refill")}>{t("prv.refill")}</button>}
              </div>
              {c.blank.length > 0 && (
                <Fold title={t("prv.one.keys")} meta={String(c.blank.length)}>
                  <p className="mono small wrap-any">{c.blank.join(", ")}</p>
                  <p className="small muted">{t(can("env") ? "prv.one.keysD" : "prv.one.keysAsk")}</p>
                </Fold>
              )}
            </>
          )}
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
        </State>
      </Card>
      {c && c.kind !== "static" && !isOperator() && !busy && <Outgoing c={c} onChanged={reload} />}
      {c && !busy && (
        <Card title={t("prv.rm.verb")} className="danger-zone">
          <p className="muted small">{t("prv.rm.note", { parent: hostOf(parent) })}</p>
          <div>
            <button type="button" className="btn btn-danger btn-wrap wrap-any" onClick={() => setAsking("remove")}>
              <Trash2 size={18} aria-hidden="true" />
              {t("prv.rm.t", { host: hostOf(name) })}
            </button>
          </div>
        </Card>
      )}
      {log > 0 && <JobDetail id={log} onClose={() => setLog(0)} />}
      {c && asking === "remove" && <RemoveCopy c={c} onClose={() => setAsking(null)} onGone={() => { location.hash = `#/website/${parent}/cabang`; }} />}
      {c && asking === "refill" && (
        <ConfirmDialog
          title={t("prv.refill.t", { host: hostOf(name) })}
          word={name}
          verb={t("prv.refill")}
          body={<p>{t("prv.refill.d", { parent: hostOf(parent) })} {t("common.reauth")}</p>}
          onConfirm={async () => {
            follow((await post<{ job: number }>(`/api/sites/${name}/preview/refill`, {})).job, jobLabel(`preview_refill ${name}`));
          }}
          onClose={() => setAsking(null)}
        />
      )}
    </>
  );
}
