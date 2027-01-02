import { useState } from "react";
import { Archive, ArchiveRestore, ArrowRightLeft, Database, KeyRound, Plus, Timer, Trash2 } from "lucide-react";
import { errText, fmtTime, get, post, upload } from "../api";
import { fmtBytes } from "../lib";
import { can, getRole, isOperator } from "../role";
import { trackJob } from "../jobs";
import { dumpPath } from "../serverText";
import { jobFail } from "../features/manage/text";
import DbConfig from "./DbConfig";
import { DbTable } from "../features/db/DbTable";
import { SlowQueries } from "../features/db/SlowQueries";
import { SLOW_ID, toSlowList } from "../features/db/slow";
import { VersionSwitch } from "../features/db/VersionSwitch";
import DbAccess from "./DbAccess";
import RedisBrowser from "./RedisBrowser";
import { FacetBar } from "../features/list/ListTools";
import { Alert, Card, ConfirmDialog, EmptyState, Field, FieldGroup, Form, FormEnd, Modal, PageHead, Send, State, unless, useLoad, useReply } from "../ui";
import { RootPasswords } from "./DbUsers";
import { useT } from "../i18n";
import { useServices } from "../data";
import { useBusy } from "../features/manage/busy";
import { PageNote } from "../features/manage/PageNote";
import { ENGINES, SVC_OF, engineLabels, engineOff, engineOption, usableEngine, type Engine } from "../features/db/engines";
import { useNoteExpire } from "../features/ui/useExpire";
import { useLanding } from "../features/ui/useLanding";
import InstallDialog from "../features/setup/InstallDialog";
import { EnginePicker, MissingPart, useInstallAction } from "../features/setup/Missing";
import { PARTS, useAfterInstall, type Part } from "../features/setup/model";

export { engineLabels };

export default function Databases({ sub = "" }: { sub?: string }) {
  const t = useT();
  useLanding(sub, sub in PARTS || sub === SLOW_ID); // "Install ..." links from the Installation health page, and slow queries from the search
  const svcs = useServices();
  const ENGINE_LABEL = engineLabels(svcs.data?.services);
  const { data, error, loading, reload } = useLoad(() => get<{ databases: Record<Engine, string[]>; system: string[] }>("/api/db"));
  // Sizes are only an extra: if they cannot be read, the list is still shown without them. Reloaded whenever the list changes.
  const sizes = useLoad(() => get<{ sizes: Record<string, Record<string, number>> }>("/api/db/sizes"), [data]);
  const isSys = (n: string) => (data?.system ?? ["dev"]).includes(n);
  /** The engine preselected in the form; "" = opened from the general button. */
  const [adding, setAdding] = useState<Engine | "" | null>(null);
  const [switching, setSwitching] = useState<Engine | null>(null);
  const [eng, setEng] = useState("all");
  const [logins, setLogins] = useState(0); // goes up when the panel can sign in to an engine again
  const [dropping, setDropping] = useState<{ engine: Engine; name: string } | null>(null);
  const [restoring, setRestoring] = useState<{ engine: Engine; name: string } | null>(null);
  const [access, setAccess] = useState<{ engine: Engine; name: string } | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const busy = useBusy();
  // A stopped server sends an empty list. Without this note the card would say "no databases yet" although the data is still there.
  const engineState = (en: Engine) => engineOff(svcs.data?.services, en);
  const isDown = (en: Engine) => engineState(en) !== "" && (data?.databases[en] ?? []).length === 0;
  const addFrom = () => setAdding(eng === "all" ? "" : (eng as Engine));
  const [installing, setInstalling] = useState<Part | null>(null);
  const installAction = useInstallAction(setInstalling);
  const present = ENGINES.filter((en) => engineState(en) !== "not_installed");
  const noEngine = !isOperator() && !!data && !!svcs.data && present.length === 0;
  // A freshly installed engine shows up right away: service states and the database list are read again as soon as its job ends.
  useAfterInstall(() => { void svcs.reload(); void reload(); });

  const dump = (engine: Engine, name: string) => busy.run(`${engine}/${name}`, async () => {
    setNote(null);
    try {
      const r = await post<{ output?: string }>(`/api/db/${engine}/${name}/dump`, {});
      const path = dumpPath(r.output ?? "");
      setNote({ tone: "ok", text: path ? t("db.dumpedAt", { name, path }) : t("db.dumped", { name }) });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  const total = data ? [...data.databases.mariadb, ...data.databases.mysql, ...data.databases.pgsql].filter((n) => !isSys(n)).length : 0;
  return (
    <>
      <PageHead
        title={t("db.title")}
        desc={t(can("dbUsers") ? "db.desc" : "db.descPlain")}
        action={noEngine || isOperator() ? undefined : (
          <>
            {getRole() === "admin" && present.length > 0 && (
              <button data-read className="btn" onClick={toSlowList}>
                <Timer size={18} aria-hidden="true" />
                {t("db.slow.title")}
              </button>
            )}
            <button className="btn btn-primary" onClick={addFrom}>
              <Plus size={18} aria-hidden="true" />
              {t("db.create")}
            </button>
          </>
        )}
      />
      <PageNote note={note} onClose={() => setNote(null)} />
      <State loading={loading && !data} error={error} stale={!!data} empty={!!data && total === 0 && (isOperator() || !(["mariadb", "mysql", "pgsql"] as Engine[]).some(isDown))} emptyState={isOperator() ? { kind: "off", icon: Database, title: t("db.noneAssigned"), desc: t("dev.sl.noneAssignedD") } : { kind: "start", icon: Database, title: t("empty.db.t"), desc: t("empty.db.d"), action: { label: t("db.create"), icon: Plus, onClick: addFrom } }} onRetry={reload}>
        {noEngine ? <EnginePicker labels={ENGINE_LABEL} onPick={setInstalling} /> : (
        <>
        <FacetBar
          label={t("db.filter")}
          value={eng}
          onChange={setEng}
          facets={[
            { id: "all", label: t("list.all"), count: total },
            ...(["mariadb", "mysql", "pgsql"] as Engine[]).map((en) => ({ id: en, label: ENGINE_LABEL[en].split(" (")[0], count: (data?.databases[en] ?? []).filter((n) => !isSys(n)).length })),
          ]}
        />
        {(["mariadb", "mysql", "pgsql"] as Engine[]).filter((en) => (eng === "all" || eng === en) && !(isOperator() && !data?.databases[en].length)).map((en) => (
          <Card key={en} title={<span id={en} className="swap-anchor">{ENGINE_LABEL[en]}</span>}>
            {isDown(en) ? (
              <EmptyState
                kind="off"
                compact
                icon={Database}
                title={t(engineState(en) === "stopped" ? "manage.db.down.t" : "manage.db.missing.t", { engine: ENGINE_LABEL[en].split(" (")[0] })}
                desc={t(engineState(en) === "stopped" ? "manage.db.down.d" : `setup.pick.${en}`, { engine: ENGINE_LABEL[en].split(" (")[0] })}
                action={engineState(en) === "stopped" ? { label: t("manage.db.openApps"), href: `#/aplikasi/${SVC_OF[en]}` } : installAction(en, ENGINE_LABEL[en].split(" (")[0])}
              />
            ) : (data?.databases[en] ?? []).filter((n) => !isSys(n)).length === 0 && !(data?.databases[en] ?? []).some(isSys) ? (
              <EmptyState kind="start" compact icon={Database} title={t("empty.db.engine", { engine: ENGINE_LABEL[en].split(" (")[0] })} action={isOperator() ? undefined : { label: t("db.create"), icon: Plus, onClick: () => setAdding(en) }} />
            ) : (
              <DbTable
                names={data!.databases[en]}
                isSys={isSys}
                sizes={sizes.data?.sizes[en]}
                label={t("db.search", { engine: ENGINE_LABEL[en] })}
                actions={(n) => (
                  <>
                    {can("dbBackup") && (
                      <button className="btn btn-sm" disabled={busy.has(`${en}/${n}`)} onClick={() => void dump(en, n)}>
                        <Archive size={16} aria-hidden="true" /> {busy.has(`${en}/${n}`) ? t("db.dumping") : "Dump"}<span className="sr"> {n}</span>
                      </button>
                    )}
                    {can("dbUsers") && (
                      <button data-read className="btn btn-sm" onClick={() => setAccess({ engine: en, name: n })}>
                        <KeyRound size={16} aria-hidden="true" /> {t("db.access")}<span className="sr"> {n}</span>
                      </button>
                    )}
                    {can("dbBackup") && (
                      <button className="btn btn-sm" onClick={() => setRestoring({ engine: en, name: n })}>
                        <ArchiveRestore size={16} aria-hidden="true" /> {t("db.restore")}<span className="sr"> {n}</span>
                      </button>
                    )}
                    {!isOperator() && (
                      <button className="btn btn-sm btn-danger-ghost" onClick={() => setDropping({ engine: en, name: n })}>
                        <Trash2 size={16} aria-hidden="true" /> {t("db.remove")}<span className="sr"> {n}</span>
                      </button>
                    )}
                  </>
                )}
              />
            )}
          </Card>
        ))}
        {can("dbUsers") && <p className="small muted">{t(isOperator() ? "db.tipRole" : "db.tip")}</p>}
        </>
        )}
      </State>
      {getRole() === "admin" && <SlowQueries svcs={svcs.data?.services} onLogin={() => { void reload(); setLogins((n) => n + 1); }} />}
      {present.length > 0 && !isOperator() && (
      <Card title={t("db.ver.cardTitle")}>
        <p className="small muted">{t("db.ver.cardHint")}</p>
        <ul className="list">
          {present.map((en) => (
            <li key={en} className="list-row">
              <span className="mono">{ENGINE_LABEL[en].split(" (")[0]}</span>
              <button className="btn" onClick={() => setSwitching(en)}>
                <ArrowRightLeft size={18} aria-hidden="true" />
                {t("db.ver.btn")}
                <span className="sr"> {ENGINE_LABEL[en].split(" (")[0]}</span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      )}
      {!isOperator() && <RootPasswords />}
      {!isOperator() && <DbConfig again={logins} />}
      {isOperator() ? null : svcs.data?.services.find((s) => s.id === "redis")?.state === "not_installed" ? <MissingPart part="redis" heading="Redis" title={t("setup.redis.t")} desc={t("setup.redis.d")} onPick={setInstalling} /> : <RedisBrowser />}
      {installing && <InstallDialog part={installing} onClose={() => setInstalling(null)} onEnd={setNote} />}
      {access && <DbAccess engine={access.engine} name={access.name} onClose={() => setAccess(null)} />}
      {restoring && (
        <RestoreDialog
          engine={restoring.engine}
          name={restoring.name}
          onClose={() => setRestoring(null)}
          onStarted={(job, file) => {
            trackJob(job, t("db.restoreJob", { name: restoring.name, file }), (j) => {
              setNote(j.status === "ok" ? { tone: "ok", text: t("db.restored", { name: restoring.name, file }) } : { tone: "bad", text: jobFail(j.output, t("db.restoreFail")) });
              void reload();
            });
            setRestoring(null);
          }}
        />
      )}
      {adding !== null && <AddDB want={adding} onClose={() => setAdding(null)} onDone={(n) => { setAdding(null); setNote({ tone: "ok", text: t("manage.db.created", { name: n }) }); reload(); }} />}
      {switching && <VersionSwitch engine={switching} onClose={() => setSwitching(null)} onDone={reload} />}
      {dropping && (
        <ConfirmDialog
          title={t("db.dropTitle", { name: dropping.name })}
          word={dropping.name}
          verb={t("db.dropVerb")}
          body={<p>{t("db.dropBody")}</p>}
          onConfirm={async () => {
            await post(`/api/db/${dropping.engine}/${dropping.name}/drop`, { confirm: dropping.name });
            setNote({ tone: "ok", text: t("db.dropped", { name: dropping.name }) });
            reload();
          }}
          onClose={() => setDropping(null)}
        />
      )}
    </>
  );
}

function AddDB({ want, onClose, onDone }: { want: Engine | ""; onClose: () => void; onDone: (name: string) => void }) {
  const t = useT();
  const svcs = useServices().data?.services;
  const [name, setName] = useState("");
  const [picked, setPicked] = useState<Engine | "">(want);
  // The requested engine if it can be used, otherwise the first one that is running. All stopped: the form says so before it is sent.
  const engine = picked && !engineOff(svcs, picked) ? picked : usableEngine(svcs);
  const noneUp = !!engineOff(svcs, engine);
  const [env, setEnv] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"name" | "env">({
    name: ["err.databases.invalid_engine_name", "lab.db.database_already_exists", "lab.db.user_exists_elsewhere", "lab.dbcore.name_reserved"],
    env: ["err.core.file_named_env_env", "err.core.folder_under_macpanelwwwroot", "err.core.path_absolute_start", "err.core.invalid_path", "err.core.folder_does_not_exist"],
  });
  const submit = async () => {
    setBusy(true);
    said.clear();
    try {
      const body: Record<string, string> = { name, engine };
      if (env) body.env = env;
      await post("/api/db", body);
      onDone(name);
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("db.create")} onClose={onClose}>
      <Form onSubmit={submit} className="stack">
        <Field label={t("db.add.name")} hint={t("db.add.nameHint")} need={!name} err={unless(name, /^[a-z][a-z0-9_]{0,31}$/, t("db.add.nameBad"))} reply={said.at("name")}>
          {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} data-autofocus className="mono" placeholder="app_db" maxLength={32} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} required />}
        </Field>
        <Field label={t("db.add.engine")}>
          {(id) => (
            <select id={id} value={engine} onChange={(e) => setPicked(e.target.value as Engine)}>
              {ENGINES.map((en) => <option key={en} value={en} disabled={!!engineOff(svcs, en)}>{engineOption(svcs, en)}</option>)}
            </select>
          )}
        </Field>
        <Field label={t("db.add.env")} hint={t("db.add.envHint")} err={unless(env, /^~?\//, t("db.add.envBad"))} late={/^~$/.test(env)} reply={said.at("env")}>
          {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} className="mono" value={env} onChange={(e) => setEnv(e.target.value)} placeholder={t("db.add.envPh")} />}
        </Field>
        {noneUp && <Alert tone="warn">{t("manage.db.noneUp")}</Alert>}
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd lacks={[noneUp && t("ops.in.lack.db")]}>
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("db.creating") : t("db.create")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

function RestoreDialog({ engine, name, onClose, onStarted }: { engine: Engine; name: string; onClose: () => void; onStarted: (job: number, file: string) => void }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<{ dumps: { file: string; at: number; size: number }[] }>(`/api/db/${engine}/${name}/dumps`));
  const [file, setFile] = useState("");
  const [up, setUp] = useState(false);
  const [busy, setBusy] = useState(false);
  const said = useReply<"up">({ up: ["err.databases.empty_file", "err.databases.file_larger_than_mb", "err.databases.dump_file_not_valid"] });
  const dumps = data?.dumps ?? [];
  const pick = file || dumps[0]?.file || "";
  const go = async () => {
    setBusy(true);
    said.clear();
    try {
      const r = await post<{ job: number }>(`/api/db/${engine}/${name}/restore`, { file: pick });
      onStarted(r.job, pick);
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("db.rs.title", { name })} onClose={onClose}>
      <FieldGroup>
      <div className="stack">
        <p className="small">{t("db.rs.note1")}<strong>{t("db.rs.empty")}</strong>{t("db.rs.note2")}</p>
        <State loading={loading && !data} error={error} empty={!!data && dumps.length === 0} emptyState={{ kind: "start", compact: true, icon: Archive, title: t("empty.db.dump.t", { name }), desc: t("empty.db.dump.d") }} onRetry={reload}>
          <Field label={t("db.rs.pick")}>
            {(id) => (
              <select id={id} data-autofocus value={pick} onChange={(e) => setFile(e.target.value)}>
                {dumps.map((d) => (
                  <option key={d.file} value={d.file}>
                    {fmtTime(d.at)} ({fmtBytes(d.size)})
                  </option>
                ))}
              </select>
            )}
          </Field>
        </State>
        <Field label={t("db.rs.upload")} hint={t("db.rs.uploadHint")} reply={said.at("up")}>
          {(id, dd, bad) => (
            <input
              id={id}
              aria-describedby={dd}
              aria-invalid={bad}
              type="file"
              accept=".sql,.gz,application/gzip,application/sql,text/plain"
              disabled={up || busy}
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                setUp(true);
                said.clear();
                try {
                  const r = await upload<{ file: string }>(`/api/db/${engine}/${name}/upload`, f);
                  setFile(r.file);
                  await reload();
                } catch (x) {
                  said.fail(x);
                } finally {
                  setUp(false);
                  e.target.value = "";
                }
              }}
            />
          )}
        </Field>
        {up && <p className="small muted" role="status">{t("db.rs.uploading")}</p>}
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd lacks={[!pick && t("db.rs.lack")]}>
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send busy={busy || up} onClick={go}>{busy ? t("db.rs.starting") : t("db.restore")}</Send>
        </FormEnd>
      </div>
      </FieldGroup>
    </Modal>
  );
}
