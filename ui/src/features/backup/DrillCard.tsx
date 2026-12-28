import { useState } from "react";
import { Check, Minus, ShieldCheck, X } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../../api";
import { currentLang, localeTag, useT } from "../../i18n";
import { isActive, trackJob, useTrackedJobs } from "../../jobs";
import { fmtAgo } from "../../lib";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, Field, State, useLoad } from "../../ui";
import { useNoteExpire } from "../ui/useExpire";

export interface DrillPart { id: string; ok: boolean; n?: number; files?: number; tables?: number; rows?: number; error?: string; skip?: "key" | "read" | "engine" }
export interface DrillState { every: number; last: { backup: string; at: number; secs: number; ok: boolean; parts: DrillPart[] } | null; halted?: { backup: string; at: number; why: string } | null; running: boolean }

const ENGINE: Record<string, string> = { pgsql: "PostgreSQL", mysql: "MySQL", mariadb: "MariaDB" };
const EVERY = [7, 14, 30, 0];
/** The time in the name of a backup (20260102-023000), in seconds. */
export const madeAt = (name: string): number => {
  const m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)$/.exec(name);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]).getTime() / 1000 : 0;
};

/** Is a backup any good? It is restored for real in a temporary place, compared, and thrown away. `readable`: there is a backup that can be read now. */
export default function DrillCard({ readable }: { readable: boolean }) {
  const t = useT();
  const q = useLoad(() => get<DrillState>("/api/restore/drill"));
  const viewer = getRole() === "viewer";
  const [sending, setSending] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const live = useTrackedJobs().some((j) => isActive(j.status) && !!j.action?.startsWith("restore_drill"));
  const busy = sending || live;
  const last = q.data?.last ?? null;
  const every = q.data?.every ?? 7;
  const run = async () => {
    setSending(true);
    setNote(null);
    try {
      const r = await post<{ job: number }>("/api/restore/drill", { name: "", lang: currentLang() });
      trackJob(r.job, t("ops.drill.job"), () => {
        setSending(false);
        void q.reload();
      });
    } catch (e) {
      setSending(false);
      setNote({ tone: "bad", text: errText(e) });
    }
  };
  const setEvery = async (days: number) => {
    setNote(null);
    try {
      await post("/api/restore/drill/every", { days });
      setNote({ tone: "ok", text: days ? t("ops.drill.saved", { n: days }) : t("ops.drill.savedOff") });
      await q.reload();
    } catch (e) {
      setNote({ tone: "bad", text: errText(e) });
    }
  };
  return (
    <Card title={t("ops.drill.title")} action={q.data ? <Chip tone={busy ? "mute" : !last ? "mute" : last.ok ? "ok" : "bad"} busy={busy}>{t(busy ? "ops.drill.st.run" : !last ? "ops.drill.st.never" : last.ok ? "ops.drill.st.ok" : "ops.drill.st.bad")}</Chip> : undefined}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          <p className="small muted">{t("ops.drill.intro")}</p>
          {note && <Alert tone={note.tone}>{note.text}</Alert>}
          {q.data?.halted && !busy && <Alert tone="warn">{t("ops.drill.halted", { at: fmtTime(q.data.halted.at), why: errMsg(q.data.halted.why) })}</Alert>}
          {last && (
            <>
              <p>
                <strong>{t(last.ok ? "ops.drill.ok" : "ops.drill.bad", { at: fmtTime(madeAt(last.backup)) })}</strong>{" "}
                <span className="muted">{t("ops.drill.tested", { ago: fmtAgo(Date.now() / 1000 - last.at) })}</span>
              </p>
              <ul className="drill-parts">{last.parts.map((p) => <Part key={p.id} p={p} />)}</ul>
            </>
          )}
          <div className="drill-foot">
            <Field label={t("ops.drill.every")}>
              {(id) => (
                <select id={id} value={every} disabled={viewer || !q.data} onChange={(e) => void setEvery(Number(e.target.value))}>
                  {[...new Set([...EVERY.slice(0, 3), ...(every ? [every] : [])])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{t("ops.drill.days", { n })}</option>)}
                  <option value={0}>{t("ops.drill.off")}</option>
                </select>
              )}
            </Field>
            {!viewer && (
              <div className="drill-run">
                {!readable && <span className="small muted">{t("ops.drill.needDisk")}</span>}
                <button type="button" className="btn" disabled={busy || !readable} onClick={() => void run()}>
                  <ShieldCheck size={18} aria-hidden="true" /> {t(busy ? "ops.drill.running" : "ops.drill.now")}
                </button>
              </div>
            )}
          </div>
        </div>
      </State>
    </Card>
  );
}

function Part({ p }: { p: DrillPart }) {
  const t = useT();
  const num = (n = 0) => n.toLocaleString(localeTag());
  const name = ENGINE[p.id] ?? t(`ops.drill.p.${p.id}`);
  const what = !p.ok
    ? errMsg(p.error ?? "")
    : p.skip
      ? t(`ops.drill.skip.${p.skip}`)
      : ENGINE[p.id]
        ? p.n === 0 ? t("ops.drill.d.dbNone") : t("ops.drill.d.db", { dbs: num(p.n), tables: num(p.tables), rows: num(p.rows) })
        : p.id === "sites"
          ? t("ops.drill.d.sites", { folders: num(p.n), files: num(p.files) })
          : p.id === "files"
            ? t("ops.drill.d.files", { files: num(p.n) })
            : p.id === "panel"
              ? t("ops.drill.d.panel")
              : t("ops.drill.d.read", { files: num(p.files) });
  const Icon = !p.ok ? X : p.skip ? Minus : Check;
  return (
    <li className={!p.ok ? "drill-bad" : p.skip ? "drill-skip" : "drill-ok"}>
      <Icon size={18} aria-hidden="true" />
      <span><strong>{name}</strong> <span className={p.ok ? "muted" : undefined}>{what}</span><span className="sr"> {t(!p.ok ? "ops.drill.st.bad" : p.skip ? "ops.drill.skipped" : "ops.drill.st.ok")}</span></span>
    </li>
  );
}
