import { useState } from "react";
import { errText, get, post } from "../api";
import { useServices } from "../data";
import { trackJob, useEnded } from "../jobs";
import { DeleteSlowLog, SlowLogState, SlowLogSwitch } from "../features/db/SlowLog";
import { limitText, seconds, type CfgKey } from "../features/db/slow";
import { cfgHint, jobFail } from "../features/manage/text";
import { useNoteExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";
import { Alert, Card, Field, State, TabPanel, Tabs, useLoad } from "../ui";

const ENGINES = [
  { id: "mariadb", label: "MariaDB" },
  { id: "mysql", label: "MySQL" },
  { id: "redis", label: "Redis" },
];

/** again: a new number reads the settings again, without losing what was typed. */
export default function DbConfig({ again }: { again?: number }) {
  const t = useT();
  const [picked, setEng] = useState("mariadb");
  // A server that is not installed has no settings file; without this filter its tab would only contain "Failed to load".
  const svcs = useServices().data?.services;
  const tabs = ENGINES.filter((e) => svcs?.find((s) => s.id === e.id)?.state !== "not_installed");
  const eng = tabs.some((e) => e.id === picked) ? picked : tabs[0]?.id;
  if (!eng) return null;
  return (
    <Card title={t("db.cfg.title")}>
      <Tabs tabs={tabs} value={eng} onChange={setEng} label={t("db.cfg.servers")} />
      <TabPanel id={eng}>
        <Form key={eng} engine={eng} again={again} />
      </TabPanel>
    </Card>
  );
}

function Form({ engine, again }: { engine: string; again?: number }) {
  const t = useT();
  const recorded = useEnded("db_slow"); // the Slow queries card on this page changes a setting that is shown here
  const q = useLoad(() => get<{ keys: CfgKey[] }>(`/api/dbcfg/${engine}`), [engine, recorded, again]);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const isMy = engine === "mysql" || engine === "mariadb";
  const keys = q.data?.keys ?? [];
  const log = keys.find((k) => k.key === "slow_query_log");
  const limit = keys.find((k) => k.key === "long_query_time");
  const fileLog = engine === "mysql" && !!log && !!limit;
  const now = (k: CfgKey) => (k.key === "slow_query_log" ? k.live || k.value || "0" : k.value);
  const typed = (k: CfgKey) => {
    const v = (edit[k.key] ?? "").trim();
    return k.key === "long_query_time" ? v.replace(",", ".") : v; // the hint writes 0,5 in Indonesian
  };
  const changed = keys.filter((k) => typed(k) !== "" && typed(k) !== now(k));
  // The limit that comes with the switch is filled in, so that it can be read before it is saved.
  const switchLog = (on: boolean) => setEdit(({ long_query_time: _, ...p }) => ({ ...p, slow_query_log: on ? "1" : "0", ...(on && log && now(log) !== "1" && limit?.default ? { long_query_time: seconds(Number(limit.default), 3) } : {}) }));
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setNote(null);
    try {
      const values: Record<string, string> = {};
      changed.forEach((k) => (values[k.key] = typed(k)));
      const r = await post<{ job: number }>(`/api/dbcfg/${engine}`, { values });
      trackJob(r.job, t("db.cfg.job", { engine }), (j) => {
        setBusy(false);
        setNote(j.status === "ok" ? { tone: "ok", text: t("db.cfg.ok") } : { tone: "bad", text: jobFail(j.output, t("db.cfg.fail")) });
        // Failed: what was typed stays so that it can be corrected, not typed again.
        if (j.status === "ok") setEdit({});
        q.reload();
      });
    } catch (x) {
      setBusy(false);
      setNote({ tone: "bad", text: errText(x) });
    }
  };
  const deleteLog = async () => {
    setDeleting(true);
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/db/${engine}/slow`, { action: "clear-log", confirm: engine });
      trackJob(r.job, t("job.db_slow.clear-log", { detail: "MySQL" }), (j) => { // the end of this job also reads the settings again (recorded)
        setDeleting(false);
        setNote(j.status === "ok" ? { tone: "ok", text: t("db.cfg.log.gone") } : { tone: "bad", text: jobFail(j.output, t("db.cfg.log.fail")) });
      });
    } catch (x) {
      setDeleting(false);
      throw x;
    }
  };
  return (
    <>
    <form onSubmit={save} className="stack">
      <p className="small muted">
        {t("db.cfg.intro", { file: isMy ? "my.cnf" : "redis.conf", engine: { mariadb: "MariaDB", mysql: "MySQL" }[engine] ?? "Redis" })}
      </p>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="grid-form">
          {keys.filter((k) => k !== log && !(fileLog && k === limit)).map((k) => (
            <Field key={k.key} label={k.key} hint={k === limit ? limitText(k.live) : t("db.cfg.live", { hint: cfgHint(k.key, k.hint), live: k.live || "?" })}>
              {(id, dd) => <input id={id} aria-describedby={dd} className="mono" value={edit[k.key] ?? ""} placeholder={t("db.cfg.unchanged")} onChange={(e) => setEdit((p) => ({ ...p, [k.key]: e.target.value }))} spellCheck={false} />}
            </Field>
          ))}
        </div>
        {engine === "mariadb" && log && <SlowLogState log={log} />}
        {fileLog && <SlowLogSwitch log={log} limit={limit} on={(edit[log.key] ?? now(log)) === "1"} value={edit[limit.key] ?? ""} busy={busy || deleting} onSwitch={switchLog} onLimit={(v) => setEdit((p) => ({ ...p, [limit.key]: v }))} onDelete={() => setAsking(true)} />}
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        <div className="row-end">
          <button className="btn btn-primary" disabled={busy || deleting || changed.length === 0}>
            {busy ? t("db.saving") : changed.length ? t("db.cfg.saveRestartN", { count: changed.length }) : t("db.cfg.saveRestart")}
          </button>
        </div>
      </State>
    </form>
    {asking && log && <DeleteSlowLog engine={engine} log={log} onConfirm={deleteLog} onClose={() => setAsking(false)} />}
    </>
  );
}
