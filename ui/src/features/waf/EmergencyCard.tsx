import { useState } from "react";
import { Siren } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT, type Key } from "../../i18n";
import { trackJob } from "../../jobs";
import { Card, Chip, Modal, State, usePoll } from "../../ui";
import { jobFail } from "../manage/text";
import { ActionNote } from "../ui/ActionNote";
import { useNoteExpire } from "../ui/useExpire";
import { ATTACK_PART } from "./attack";
import { afterCut, someNames, type Emergency } from "./guard";

// Icon: Siren = for an emergency.

type Step = "maint" | "cut" | "off";
type Note = { tone: "ok" | "bad"; text: string } | null;

/** What opens again and what does not, once everything was cut off. */
function Afterwards({ d }: { d: Emergency }) {
  const t = useT();
  const { same, fresh, lost } = afterCut(d);
  if (same.length + fresh.length + lost.length === 0) return null;
  return (
    <div className="stack-tight small">
      <p>{t("guard.em.after")}</p>
      <ul className="bullets wrap-any">
        {same.length > 0 && <li>{t("guard.em.same", { names: someNames(same) })}</li>}
        {fresh.length > 0 && <li>{t("guard.em.fresh", { names: someNames(fresh) })}</li>}
        {lost.length > 0 && <li>{t("guard.em.lost", { names: someNames(lost) })}</li>}
      </ul>
    </div>
  );
}

/** Closes every public address at once: first with the maintenance page, and when that is not enough by cutting them off. It has its own data, so that it is
 *  there too when the rest of the page cannot be read. */
export function EmergencyCard() {
  const t = useT();
  const q = usePoll(() => get<Emergency>("/api/public/emergency"), 30000);
  const d = q.data;
  const [asking, setAsking] = useState<"" | "maint" | "cut">("");
  const [busy, setBusy] = useState<"" | Step>("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  const run = async (level: Step) => {
    setBusy(level);
    setNote(null);
    const end = async (n: Note) => {
      await q.reload();
      setNote(n);
      setBusy("");
    };
    const done: Note = { tone: "ok", text: t(`guard.em.done.${level}`) };
    try {
      const r = await post<{ job: number }>("/api/public/emergency", { level });
      trackJob(r.job, t(`guard.em.job.${level}`), (j) => void end(j.status === "ok" ? done : { tone: "bad", text: jobFail(j.output, t("guard.em.fail")) }));
    } catch (e) {
      await end({ tone: "bad", text: errText(e) });
    }
  };
  const button = (level: Step, cls: string, go: () => void, off = false) => (
    <button type="button" className={cls} disabled={busy !== "" || off} onClick={go}>{busy === level ? t("common.processing") : t(`guard.em.${level}`)}</button>
  );
  const sites = d?.open.map((x) => x.site) ?? [];
  const since = d?.at ? `${t("guard.em.since", { time: fmtTime(d.at) })} ` : ""; // 0 when the settings file was damaged
  return (
    <Card title={t("guard.em.title")} icon={Siren} action={d?.level ? <Chip tone={d.level === "cut" ? "bad" : "warn"}>{t(d.level === "cut" ? "guard.em.chipCut" : "guard.em.chipMaint")}</Chip> : undefined}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <ActionNote note={note} focus={note?.tone === "ok"} />
            {d.level === "" && (
              <>
                <p className="small muted">{t("guard.em.what")}</p>
                <p className="wrap-any">{sites.length > 0 ? t("guard.em.open", { n: sites.length, names: someNames(sites) }) : t("guard.em.closed")}</p>
                {d.lost.length > 0 && <p className="small wrap-any">{t("guard.em.lostNow", { names: someNames(d.lost) })}</p>}
                <div className="row">{button("maint", "btn", () => setAsking("maint"), sites.length === 0)}</div>
                {sites.length > 0 && <p className="small muted part wrap-any">{t("guard.em.first")} {sites.map((s, i) => <span key={s}>{i > 0 && ", "}<a href={`#/website/${s}/publik/${ATTACK_PART}`}>{s}</a></span>)}</p>}
              </>
            )}
            {d.level === "maint" && (
              <>
                <p>{since}{t("guard.em.maintNow")}</p>
                <p className="small muted">{t("guard.em.maintMore")}</p>
                <div className="row">
                  {button("off", "btn btn-primary", () => void run("off"))}
                  {button("cut", "btn btn-danger", () => setAsking("cut"))}
                </div>
              </>
            )}
            {d.level === "cut" && (
              <>
                <p>{since}{t("guard.em.cutNow")}</p>
                <Afterwards d={d} />
                <div className="row">{button("off", "btn btn-primary", () => void run("off"))}</div>
              </>
            )}
          </div>
        )}
      </State>
      {d && asking && (
        <Ask level={asking} d={d} sites={sites} onClose={() => setAsking("")} onGo={() => { setAsking(""); void run(asking); }} />
      )}
    </Card>
  );
}

const ASK: Record<"maint" | "cut", Key[]> = { maint: ["guard.em.ask.see", "guard.em.ask.own", "guard.em.ask.calls"], cut: ["guard.em.ask.gone", "guard.em.ask.own", "guard.em.ask.hook"] };

/** Nothing has to be typed: it can be undone, and somebody under attack is in a hurry. */
function Ask({ level, d, sites, onGo, onClose }: { level: "maint" | "cut"; d: Emergency; sites: string[]; onGo: () => void; onClose: () => void }) {
  const t = useT();
  return (
    <Modal title={t(`guard.em.ask.${level}`)} onClose={onClose}>
      <div className="stack">
        <ul className="bullets wrap-any">
          {ASK[level].map((k) => <li key={k}>{t(k, { n: sites.length, names: someNames(sites) })}</li>)}
        </ul>
        {level === "cut" && <Afterwards d={d} />}
        <div className="row-end">
          <button data-read type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className={level === "cut" ? "btn btn-danger" : "btn btn-primary"} data-autofocus onClick={onGo}>{t(`guard.em.${level}`)}</button>
        </div>
      </div>
    </Modal>
  );
}
