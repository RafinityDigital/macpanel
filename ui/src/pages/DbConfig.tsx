import { useState } from "react";
import { errText, get, post } from "../api";
import { useServices } from "../data";
import { trackJob } from "../jobs";
import { cfgHint, jobFail } from "../features/manage/text";
import { useNoteExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";
import { Alert, Card, Field, Modal, State, TabPanel, Tabs, useLoad } from "../ui";

interface Key {
  key: string;
  value: string;
  live: string;
  hint: string;
}

const ENGINES = [
  { id: "mariadb", label: "MariaDB" },
  { id: "mysql", label: "MySQL" },
  { id: "redis", label: "Redis" },
];

export default function DbConfig() {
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
        <Form key={eng} engine={eng} />
      </TabPanel>
    </Card>
  );
}

function Form({ engine }: { engine: string }) {
  const t = useT();
  const q = useLoad(() => get<{ keys: Key[] }>(`/api/dbcfg/${engine}`), [engine]);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [slow, setSlow] = useState<string | null>(null);
  const isMy = engine === "mysql" || engine === "mariadb";
  const changed = (q.data?.keys ?? []).filter((k) => (edit[k.key] ?? "").trim() !== "" && edit[k.key].trim() !== k.value);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setNote(null);
    try {
      const values: Record<string, string> = {};
      changed.forEach((k) => (values[k.key] = edit[k.key].trim()));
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
  const openSlow = async () => {
    try {
      setSlow((await get<{ log: string }>(`/api/dbcfg/${engine}/slow`)).log || t("db.cfg.emptyLog"));
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  };
  return (
    <form onSubmit={save} className="stack">
      <p className="small muted">
        {t("db.cfg.intro", { file: isMy ? "my.cnf" : "redis.conf", engine: { mariadb: "MariaDB", mysql: "MySQL" }[engine] ?? "Redis" })}
      </p>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="grid-form">
          {q.data?.keys.map((k) => (
            <Field key={k.key} label={k.key} hint={t("db.cfg.live", { hint: cfgHint(k.key, k.hint), live: k.live || "?" })}>
              {(id, dd) => <input id={id} aria-describedby={dd} className="mono" value={edit[k.key] ?? ""} placeholder={t("db.cfg.unchanged")} onChange={(e) => setEdit((p) => ({ ...p, [k.key]: e.target.value }))} spellCheck={false} />}
            </Field>
          ))}
        </div>
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        <div className="row-end">
          {isMy && (
            <button data-read type="button" className="btn" onClick={openSlow}>
              {t("db.cfg.slowBtn")}
            </button>
          )}
          <button className="btn btn-primary" disabled={busy || changed.length === 0}>
            {busy ? t("db.saving") : changed.length ? t("db.cfg.saveRestartN", { count: changed.length }) : t("db.cfg.saveRestart")}
          </button>
        </div>
      </State>
      {slow !== null && (
        <Modal title={t("db.cfg.slowTitle", { engine: engine === "mariadb" ? "MariaDB" : "MySQL" })} onClose={() => setSlow(null)} wide>
          <pre className="logbox mono" tabIndex={0} aria-label={t("db.cfg.slowAria")}>{slow}</pre>
        </Modal>
      )}
    </form>
  );
}
