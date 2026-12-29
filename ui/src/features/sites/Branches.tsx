import { useCallback, useEffect, useState } from "react";
import { ExternalLink, GitBranch, Plus, RefreshCw, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { jobLabel, serverNow, trackJob } from "../../jobs";
import { fmtAgo } from "../../lib";
import { failReason } from "../../serverText";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, State, sentence, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { JobDetail } from "../jobs/JobDetail";
import { jobFail } from "../php/reason";
import { useNoteExpire } from "../ui/useExpire";
import { canCopy, copyBusy, copyState, dataText, fullText, hostOf, netText, type Check, type CopyRow, type Previews } from "./copies";
import { AutoUpdate } from "./CopyAuto";
import { CreateCopy, type NewCopy } from "./CreateCopy";
import { finished } from "./source";

/** Removing asks for the name again, waits for the job, and says why when it failed. */
export function RemoveCopy({ c, onClose, onGone }: { c: CopyRow; onClose: () => void; onGone: () => void }) {
  const t = useT();
  return (
    <ConfirmDialog
      title={t("prv.rm.t", { host: hostOf(c.name) })}
      word={c.name}
      verb={t("prv.rm.verb")}
      body={<p>{t("prv.rm.d", { parent: hostOf(c.parent), branch: c.branch })} {t("common.reauth")}</p>}
      onConfirm={async () => {
        const r = await post<{ job: number }>(`/api/sites/${c.name}/preview/remove`, { confirm: c.name });
        const j = await finished(r.job, jobLabel(`preview_remove ${c.name}`));
        if (j.status !== "ok") throw new Error(jobFail(j.output));
        onGone();
      }}
      onClose={onClose}
    />
  );
}

/** What is going on with a copy and what to do about it: in the list, and on the page of the copy. */
export function CopyNotes({ c, days }: { c: CopyRow; days: number }) {
  const t = useT();
  return (
    <>
      {copyBusy(c) && c.state !== "removing" && <p className="small" role="status">{t("prv.busyD")}</p>}
      {c.state === "failed" && <Alert>{c.error ? `${sentence(failReason(c.error)).replace(/\.?$/, ".")} ` : ""}{t("prv.failD")}</Alert>}
      {c.state === "stuck" && <Alert>{t("prv.stuckD")}</Alert>}
      {c.gone && <p className="small">{t("prv.goneD")}</p>}
      {c.state === "ok" && c.old && <p className="small">{t("prv.oldD", { n: days })}</p>}
    </>
  );
}

function Row({ c, days, sending, onUpdate, onKeep, onLog, onRemove }: { c: CopyRow; days: number; sending: boolean; onUpdate: () => void; onKeep: () => void; onLog: () => void; onRemove: () => void }) {
  const t = useT();
  const host = hostOf(c.name);
  const st = copyState(c, t);
  const busy = copyBusy(c);
  const at = c.updated || c.created;
  const net = netText(c, t);
  const name = <span className="sr"> {c.branch}</span>;
  return (
    <li className="list-row">
      <div className="stack-tight copy-main">
        <span className="row">
          <b className="mono wrap-any">{c.branch}</b>
          <Chip tone={st.tone} busy={busy}>{st.text}</Chip>
        </span>
        <a className="row-link mono small wrap-any" href={`https://${host}`} target="_blank" rel="noopener noreferrer">{host}<ExternalLink size={14} aria-hidden="true" /><span className="sr"> {t("dev.sd.newTab")}</span></a>
        {c.commit && <span className="small muted wrap-any"><span className="mono">{c.commit}</span>{c.subject && ` ${c.subject}`}{at > 0 && ` · ${fmtAgo(serverNow() - at)}`}</span>}
        <span className="small muted">{dataText(c, t)}</span>
        <CopyNotes c={c} days={days} />
        {net && <span className="small">{net}</span>}
        {c.public && <span className="small">{t("prv.publicOn")}</span>}
      </div>
      <div className="row">
        {c.state === "ok" && c.old && <button type="button" className="btn btn-sm" disabled={sending} onClick={onKeep}>{t("prv.keep")}{name}</button>}
        {c.job > 0 && c.state !== "ok" && <button data-read type="button" className="btn btn-sm" onClick={onLog}>{t("prv.log")}{name}</button>}
        {!busy && <button type="button" className="btn btn-sm" disabled={sending} onClick={onUpdate}><RefreshCw size={16} aria-hidden="true" />{t("prv.update")}{name}</button>}
        {c.state !== "creating" && c.state !== "removing" && <a className="btn btn-sm" href={`#/website/${c.name}`}>{t("dev.rt.manage")}{name}</a>}
        {!busy && <button type="button" className="btn btn-sm btn-danger-ghost" disabled={sending} onClick={onRemove}><Trash2 size={16} aria-hidden="true" />{t("prv.remove")}{name}</button>}
      </div>
    </li>
  );
}

/** Without copies: whether this site can have one, so that nobody fills in a form for nothing. */
function NoCopies({ name, onMake }: { name: string; onMake: (known: Check) => void }) {
  const t = useT();
  const q = useLoad(() => get<Check>(`/api/sites/${name}/previews/check`), [name]);
  const d = q.data;
  return (
    <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
      {d && canCopy(d) && <EmptyState kind="start" icon={GitBranch} title={t("prv.start.t")} desc={t("prv.start.d")} action={{ label: t("prv.make"), icon: Plus, onClick: () => onMake(d) }} />}
      {d && !canCopy(d) && <EmptyState kind="off" icon={GitBranch} title={t("prv.why.t")} desc={t(`prv.why.${d.why}`)} action={d.why === "not_git" ? { label: t("prv.why.guide"), href: "#/dokumen/02-website" } : null} />}
    </State>
  );
}

/** Tab "Cabang": the test copies of a site, each one branch at its own address. */
export function Branches({ name, host }: { name: string; host: string }) {
  const t = useT();
  const q = useLoad(() => get<Previews>(`/api/sites/${name}/previews`), [name]);
  const { data: d, reload } = q;
  const [making, setMaking] = useState<{ known?: Check } | null>(null);
  /** Copies that were asked for and are not in the record yet: their job waits for its turn. */
  const [asked, setAsked] = useState<string[]>([]);
  const [sending, setSending] = useState("");
  const [log, setLog] = useState(0);
  const [removing, setRemoving] = useState<CopyRow | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const waiting = asked.filter((b) => !d?.copies.some((c) => c.branch === b));
  const moving = waiting.length > 0 || !!d?.copies.some(copyBusy);
  useEffect(() => {
    if (!moving) return;
    const h = setInterval(() => void reload(), 4000);
    return () => clearInterval(h);
  }, [moving, reload]);

  const follow = useCallback((job: number, label: string, done?: () => void) => {
    trackJob(job, label, (j) => {
      if (j.status !== "ok") setNote({ tone: "bad", text: jobFail(j.output) });
      done?.();
      void reload();
    });
    void reload();
  }, [reload]);
  const send = async (c: CopyRow, act: () => Promise<void>) => {
    setSending(c.name);
    setNote(null);
    try {
      await act();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      setSending("");
    }
  };
  const update = (c: CopyRow) => send(c, async () => {
    const r = await post<{ job: number }>(`/api/sites/${c.name}/preview/update`, {});
    follow(r.job, jobLabel(`preview_update ${c.name}`));
  });
  const keep = (c: CopyRow) => send(c, async () => {
    await post(`/api/sites/${c.name}/preview/keep`, {});
    setNote({ tone: "ok", text: t("prv.kept", { host: hostOf(c.name) }) });
    void reload();
  });
  const made = (x: NewCopy) => {
    setMaking(null);
    setNote(null);
    setAsked((l) => [...l, x.branch]);
    follow(x.job, jobLabel(`preview_create ${name} <- ${x.branch}`), () => setAsked((l) => l.filter((b) => b !== x.branch)));
  };

  const some = !!d && (d.copies.length > 0 || waiting.length > 0);
  const full = d ? fullText(d, t) : "";
  return (
    <>
      <Card title={t("prv.title")} icon={GitBranch} action={some && !full && <button type="button" className="btn btn-primary" onClick={() => setMaking({})}><Plus size={18} aria-hidden="true" />{t("prv.make")}</button>}>
        <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={reload}>
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          {d && !some && <NoCopies name={name} onMake={(known) => setMaking({ known })} />}
          {d && some && (
            <div className="stack">
              <p className="small muted">{t("prv.intro", { host })}{d.copies.every((c) => c.net_until === 0) && ` ${t("prv.off")}`}</p>
              <ul className="list">
                {waiting.map((b) => (
                  <li key={`+${b}`} className="list-row"><span className="row"><b className="mono wrap-any">{b}</b><Chip tone="info" busy>{t("prv.st.creating")}</Chip></span></li>
                ))}
                {d.copies.map((c) => (
                  <Row key={c.name} c={c} days={d.limits.remind_days} sending={sending === c.name} onUpdate={() => void update(c)} onKeep={() => void keep(c)} onLog={() => setLog(c.job)} onRemove={() => setRemoving(c)} />
                ))}
              </ul>
              <p className="small muted">{full || t("prv.count", { n: d.copies.length, max: d.limits.site })}</p>
            </div>
          )}
        </State>
      </Card>
      {d && d.copies.length > 0 && <AutoUpdate name={name} d={d} onSaved={reload} />}
      {making && <CreateCopy name={name} host={host} known={making.known} onClose={() => setMaking(null)} onMade={made} />}
      {log > 0 && <JobDetail id={log} onClose={() => setLog(0)} />}
      {removing && <RemoveCopy c={removing} onClose={() => setRemoving(null)} onGone={() => void reload()} />}
    </>
  );
}
