import { useState } from "react";
import { History } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { useT } from "../../i18n";
import { can, isOperator } from "../../role";
import { fmtDur, trackJob } from "../../jobs";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, State, useLoad, type Tone } from "../../ui";
import { Pager, useListView } from "../list/ListTools";
import { useExpire } from "../ui/useExpire";

export interface DeployRun {
  id: string;
  kind: "deploy" | "rollback";
  at: number;
  end: number;
  /** cut: stopped halfway (Mac restarted). stuck: failed, and could not be put back. */
  status: "ok" | "undone" | "running" | "cut" | "stuck";
  before_title: string;
  after_title: string;
  can: boolean;
  db: { name: string; engine: string; can: boolean } | null;
}

const TONE: Record<DeployRun["status"], Tone> = { ok: "ok", undone: "warn", running: "mute", cut: "bad", stuck: "bad" };

/** The deploys of a site; `version` changes when a deploy has finished. */
export function DeployHistory({ name, version, busy, onChanged }: { name: string; version: number; busy: boolean; onChanged: () => void }) {
  const t = useT();
  const q = useLoad(() => get<{ runs: DeployRun[] }>(`/api/sites/${name}/deploy/history`), [name, version]);
  const [ask, setAsk] = useState<{ run: DeployRun; what: "code" | "database" } | null>(null);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  // A role that an admin made gets only the databases that were picked for its account; an SQLite file comes with the site (cli/labcli/dbaccess.py).
  const mine = useLoad(async () => (isOperator() && can("dbBackup", "dbUsers") ? (await get<{ databases: Record<string, string[] | null> }>("/api/db")).databases : null));
  const mayRestore = (db: DeployRun["db"]) => !!db?.can && (!isOperator() || db.engine === "sqlite" || !!mine.data?.[db.engine]?.includes(db.name));
  const lv = useListView<DeployRun>(q.data?.runs ?? [], (r) => r.after_title, 5);
  const go = async (run: DeployRun, what: "code" | "database") => {
    setErr("");
    try {
      const r = await post<{ job: number }>(`/api/sites/${name}/deploy/rollback`, { id: run.id, what });
      trackJob(r.job, t(what === "code" ? "ops.dph.jobCode" : "ops.dph.jobDb", { name }), () => onChanged());
    } catch (e) {
      setErr(errText(e));
    }
  };
  return (
    <Card title={t("ops.dph.title")} icon={History}>
      <div className="stack">
        <p className="small muted">{t("ops.dph.help")}</p>
        {err && <Alert>{err}</Alert>}
        <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
          {q.data?.runs.length === 0 && <EmptyState kind="start" compact icon={History} title={t("ops.dph.none")} />}
          <ul className="list">
            {lv.view.rows.map((r) => (
              <li key={r.id} className="list-row">
                <span className="stack-tight">
                  <span className="row">
                    <b>{t(r.kind === "rollback" ? "ops.dph.kind.rollback" : "ops.dph.kind.deploy")}</b>
                    <Chip tone={TONE[r.status]}>{t(`ops.dph.s.${r.status}`)}</Chip>
                  </span>
                  <span className="mono small wrap-any">{r.after_title || t("ops.dph.noGit")}</span>
                  <span className="small muted">{fmtTime(r.at)}{r.end > r.at && ` · ${fmtDur(r.end - r.at)}`}{r.db && ` · ${t("ops.dph.db", { name: r.db.name })}`}</span>
                </span>
                <span className="row">
                  {r.can && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setAsk({ run: r, what: "code" })}>{t("ops.dph.back")}<span className="sr"> {fmtTime(r.at)}</span></button>}
                  {mayRestore(r.db) && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setAsk({ run: r, what: "database" })}>{t("ops.dph.dbBack")}<span className="sr"> {fmtTime(r.at)}</span></button>}
                </span>
              </li>
            ))}
          </ul>
          <Pager lv={lv} />
        </State>
      </div>
      {ask && (
        <ConfirmDialog
          title={t(ask.what === "code" ? "ops.dph.backTitle" : "ops.dph.dbTitle")}
          body={ask.what === "code" ? (
            <div className="stack">
              <p>{ask.run.before_title ? t("ops.dph.backTo", { commit: ask.run.before_title }) : t("ops.dph.backFiles")}</p>
              <p>{t("ops.dph.backBody")}</p>
            </div>
          ) : (
            <p>{t("ops.dph.dbBody", { name: ask.run.db?.name ?? "", time: fmtTime(ask.run.at) })}</p>
          )}
          word={name}
          verb={t(ask.what === "code" ? "ops.dph.back" : "ops.dph.dbBack")}
          onClose={() => setAsk(null)}
          onConfirm={async () => {
            const { run, what } = ask;
            setAsk(null);
            await go(run, what);
          }}
        />
      )}
    </Card>
  );
}
