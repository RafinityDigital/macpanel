import { useEffect, useState } from "react";
import { errText, fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { jobLabel, serverNow, trackJob } from "../../jobs";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, Modal, State, sentence, type Tone, type useLoad } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { jobFail } from "../php/reason";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";

type Place = { kind: string; what: string };
interface Refusal { program: string; op: string; what: string; times: number; /** only noted, because the site was on trial */ trial: boolean; /** nobody can allow this */ never: boolean; offer: string[] | null; first: number; last: number }
/** `busy`: a command starts the site again, so nothing can be said yet. `none`: this site has no isolation, and `why` says so. `unknown`: the record is damaged. `denied`: null = not read, or not for this account (`hidden`). */
export interface Isolation {
  state: "off" | "on" | "trial" | "failed" | "busy" | "none" | "unknown";
  why: string;
  since: number;
  trial_until: number;
  allow: (Place & { at: number })[];
  error: string;
  denied: { readable: boolean; rows: Refusal[] } | null;
  hidden: boolean;
}

const CHIP: Partial<Record<Isolation["state"], Tone>> = { on: "ok", trial: "warn", failed: "bad" };
const DAY = 86400;

/** Same groups as words() in cli/labcli/isolatelog.py. */
const deed = (op: string) => (op.startsWith("file-write") ? "write" : op.startsWith("file-") ? "read" : op.startsWith("network-out") ? "reach" : op.startsWith("network-") ? "listen" : op.startsWith("process-exec") ? "run" : op.startsWith("mach-") ? "service" : "other");

/** Whether the card has something to say. While a site is closed its isolation is a choice on the card that opens it, and a second switch would contradict that one. */
export const isolateShown = (d: Isolation | null, open: boolean) => !!d && (d.state === "none" ? open && d.why !== "static" && d.why !== "copy" : d.state !== "off" || open);

/** While a site is opened: isolate it first, or not. */
export function IsolateOption({ on, busy, onSet }: { on: boolean; busy: boolean; onSet: (on: boolean) => void }) {
  const t = useT();
  return (
    <div className="set-row part">
      <div>
        <h3 id="iso-opt" className="h3">{t("iso.opt.t")}</h3>
        <p id="iso-opt-d" className="small muted">{t("iso.opt.d")}</p>
      </div>
      <button type="button" role="switch" aria-checked={on} aria-labelledby="iso-opt" aria-describedby="iso-opt-d" disabled={busy} className={`switch ${on ? "on" : ""}`} onClick={() => onSet(!on)}>
        <span className="switch-knob" />
      </button>
    </div>
  );
}

/** What the site wanted outside its own folder. */
function Refused({ d, busy, onAllow }: { d: Isolation; busy: boolean; onAllow: (p: Place) => void }) {
  const t = useT();
  const trial = d.state === "trial";
  const rows = d.denied?.rows ?? [];
  const lv = useListView<Refusal>(rows, (x) => `${x.program} ${x.what} ${x.op}`, 10);
  const what = (x: Refusal) => (x.offer?.[0] === "port" ? t("iso.port", { port: x.offer[1] }) : x.what);
  const title = t(trial ? "iso.den.trialT" : "iso.den.t");
  return (
    <div className="stack part">
      <h3 className="h3">{title}</h3>
      {d.hidden ? <p className="small muted">{t("iso.den.hidden")}</p> : !d.denied ? <p className="small muted">{t("iso.den.fail")}</p> : (
        <>
          {rows.length === 0 && d.denied.readable && <p className="small muted">{t(trial ? "iso.den.trialZero" : "iso.den.zero")}</p>}
          {!d.denied.readable && <p className="small muted">{t("iso.den.old")}</p>}
          {rows.length > 0 && <ListSearch lv={lv} />}
          {rows.length > 0 && (lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
            <div className="tbl-wrap">
              <table className="tbl tbl-stack waf-tbl">
                <caption className="sr">{title}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("iso.col.what")}</th>
                    <th scope="col">{t("iso.col.times")}</th>
                    <th scope="col">{t("iso.col.last")}</th>
                    <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                  </tr>
                </thead>
                <tbody>
                  {lv.view.rows.map((x) => (
                    <tr key={`${x.program} ${x.op} ${x.what} ${x.never}`}>
                      <th scope="row">
                        <span className="block">{t(`iso.op.${deed(x.op)}`, { program: x.program, op: x.op })}</span>
                        {x.what && <span className="small mono wrap-any block">{what(x)}</span>}
                        {(x.never || (trial && !x.trial)) && <span className="small muted block">{t(x.never ? "iso.den.never" : "iso.den.already")}</span>}
                      </th>
                      <td data-label={t("iso.col.times")}>{x.times}</td>
                      <td data-label={t("iso.col.last")}>{fmtTime(x.last)}</td>
                      <td className="cell-end">{x.offer && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAllow({ kind: x.offer![0], what: x.offer![1] })}>{t("iso.allow")}<span className="sr"> {what(x)}</span></button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
          <Pager lv={lv} />
        </>
      )}
    </div>
  );
}

/** Whether a break-in stays inside this site. Everything that changes here starts the site again, so it runs as a job. */
export function IsolateCard({ name, q, open, onChanged }: { name: string; q: ReturnType<typeof useLoad<Isolation>>; /** the site is on the internet now */ open: boolean; onChanged: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [asking, setAsking] = useState(false);
  const [allowing, setAllowing] = useState<Place | null>(null);
  const d = q.data;
  const run = async (path: "on" | "off" | "allow" | "revoke", body: object, action: string, ok: string) => {
    setBusy(true);
    setNote(null);
    try {
      const { job } = await post<{ job: number }>(`/api/sites/${name}/isolate/${path}`, body);
      trackJob(job, jobLabel(`${action} ${name}`), (j) => {
        setBusy(false);
        setNote(j.status === "ok" ? { tone: "ok", text: ok } : { tone: "bad", text: jobFail(j.output) });
        onChanged();
      });
    } catch (x) {
      setBusy(false);
      setNote({ tone: "bad", text: errText(x) });
    }
  };
  const start = () => void run("on", {}, "isolate_on", t("iso.done.on"));
  const working = d?.state === "busy"; // by a command that this page did not give
  const { reload } = q;
  useEffect(() => {
    if (!working) return;
    const id = setInterval(() => void reload(), 3000);
    return () => clearInterval(id);
  }, [working, reload]);
  const has = !!d && !working && d.state !== "none" && d.state !== "unknown";
  const boxed = has && d.state !== "off";
  const chip = d ? CHIP[d.state] : undefined;
  const days = d ? Math.max(1, Math.ceil((d.trial_until - serverNow()) / DAY)) : 0;
  return (
    <Card
      title={<span id="iso-t">{t("iso.title")}</span>}
      action={has && d.state !== "failed" && ( // neither on nor off: both are a button then
        <button type="button" role="switch" aria-checked={boxed} aria-labelledby="iso-t" aria-describedby="iso-d" disabled={busy} className={`switch ${boxed ? "on" : ""}`} onClick={() => (boxed ? setAsking(true) : start())}>
          <span className="switch-knob" />
        </button>
      )}
    >
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d?.state === "unknown" && <Alert tone="warn">{t("iso.damaged")}</Alert>}
        {d?.state === "none" && <p className="small muted">{t(`iso.why.${d.why}`)}</p>}
        {has && d.state !== "failed" && <p id="iso-d" className="small muted">{t(d.state === "off" ? "iso.off" : d.state === "trial" ? "iso.trial" : "iso.on")}</p>}
        {boxed && (
          <dl className="kv pub-kv">
            <div><dt>{t("iso.row.state")}</dt><dd><Chip tone={chip}>{t(`iso.st.${d.state}`)}</Chip></dd></div>
            {d.since > 0 && <div><dt>{t("iso.row.since")}</dt><dd>{fmtTime(d.since)}</dd></div>}
            {d.state === "trial" && <div><dt>{t("iso.row.until")}</dt><dd>{t("iso.left", { time: fmtTime(d.trial_until), n: days })}</dd></div>}
          </dl>
        )}
        {d?.state === "failed" && (
          <>
            <Alert>{sentence(errMsg(d.error)).replace(/([^.!?…])$/, "$1.")}</Alert>
            <div className="row">
              <button type="button" className="btn" disabled={busy} onClick={start}>{t("iso.again")}</button>
              <button type="button" className="btn" disabled={busy} onClick={() => setAsking(true)}>{t("iso.ask.go")}</button>
            </div>
          </>
        )}
        {(busy || working) && <p className="small muted" role="status">{t("iso.busy")}</p>}
        <ActionNote note={note} />
        {d?.state === "off" && open && (
          <div className="row sp-row part">
            <div className="stack-tight">
              <h3 className="h3">{t("iso.try.t")}</h3>
              <p className="small muted">{t("iso.try.d")}</p>
            </div>
            <button type="button" className="btn" disabled={busy} onClick={() => void run("on", { trial: true }, "isolate_trial", t("iso.done.trial"))}>{t("iso.try.go")}</button>
          </div>
        )}
        {d?.state === "trial" && (
          <div className="row sp-row part">
            <div className="stack-tight">
              <h3 className="h3">{t("iso.now.t")}</h3>
              <p className="small muted">{t("iso.now.d")}</p>
            </div>
            <button type="button" className="btn" disabled={busy} onClick={start}>{t("iso.now.go")}</button>
          </div>
        )}
        {boxed && (d.state !== "failed" || d.denied) && <Refused d={d} busy={busy} onAllow={setAllowing} />}
        {boxed && d.allow.length > 0 && (
          <div className="stack part">
            <h3 className="h3">{t("iso.ok.t")}</h3>
            <ul className="list">
              {d.allow.map((x) => (
                <li key={`${x.kind} ${x.what}`} className="list-row sp-row">
                  <span className="stack-tight"><b className="small">{t(`iso.ok.${x.kind}`)}</b><span className="small mono wrap-any">{x.what}</span></span>
                  <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run("revoke", { kind: x.kind, what: x.what }, "isolate_revoke", t("iso.done.revoke"))}>{t("iso.revoke")}<span className="sr"> {x.what}</span></button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </State>
      {asking && (
        <Modal title={t("iso.ask.t", { name })} onClose={() => setAsking(false)}>
          <div className="stack">
            <ul className="bullets">
              {open && <li>{t("iso.ask.open")}</li>}
              <li>{t("iso.ask.risk")}</li>
              <li>{t("iso.ask.again")}</li>
            </ul>
            <div className="row-end">
              <button data-read type="button" className="btn" data-autofocus onClick={() => setAsking(false)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-danger" onClick={() => { setAsking(false); void run("off", {}, "isolate_off", t("iso.done.off")); }}>{t("iso.ask.go")}</button>
            </div>
          </div>
        </Modal>
      )}
      {allowing && (
        <Modal title={t(`iso.allow.${allowing.kind}.t`, { name })} onClose={() => setAllowing(null)}>
          <div className="stack">
            <p>{t(`iso.allow.${allowing.kind}.d`)}</p>
            <p className="mono wrap-any">{allowing.what}</p>
            <p className="small muted">{t("iso.allow.again")}</p>
            <div className="row-end">
              <button data-read type="button" className="btn" data-autofocus onClick={() => setAllowing(null)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-primary" onClick={() => { setAllowing(null); void run("allow", allowing, "isolate_allow", t("iso.done.allow")); }}>{t("iso.allow")}</button>
            </div>
          </div>
        </Modal>
      )}
    </Card>
  );
}
