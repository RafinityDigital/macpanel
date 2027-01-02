import { useEffect, useRef, useState } from "react";
import { get, post } from "../../api";
import { useServices } from "../../data";
import { useT } from "../../i18n";
import { jobSummary } from "../../jobs";
import { errMsg } from "../../serverText";
import { Alert, Field, Form, FormEnd, Send, State, inRange, sentence, useLoad, useReply } from "../../ui";
import { ENGINES, engineOff } from "../db/engines";
import { jobFail } from "../php/reason";
import { Fold } from "../ui/Fold";
import { ShowButton } from "../ui/ShowButton";
import { focusIn } from "../ui/useStep";
import { KINDS, appName, hasShellSigns, kindOf, pickRuntime, randomSecret, readApp, type AppCheck, type AppKind, type EnvKey } from "./appCheck";
import { Names } from "./EnvKeysCard";
import { DbField, NameField, dbNameOf, type Done, type Draft } from "./siteFields";
import { SAID } from "../../pages/Installer";
import { finished } from "./source";

const MANY = 6; // more settings than this are folded, so that the button stays in reach

/** The second step of Add site for code that runs as a process of its own. `folder` is relative to wwwroot, or a path that was typed. */
export function AppSetup({ d, folder, onBack, onDone }: { d: Draft; folder: string; onBack: () => void; onDone: Done }) {
  const t = useT();
  const q = useLoad(() => readApp(folder), [folder]);
  const c = q.data;
  const path = /^[~/]/.test(folder) ? folder : `~/MacPanel/wwwroot/${folder}`;
  const stuck = !!c && !c.ok;
  return (
    <div className="stack">
      <p className="small muted" ref={focusIn} tabIndex={-1}>{!stuck && `${t("src.app.d")} `}<span className="mono wrap-any">{path}</span>{!stuck && "."}</p>
      {q.loading && !c && <p className="small" role="status">{t("src.app.checking")}</p>}
      <State loading={q.loading && !c} error={q.error} stale={!!c} onRetry={q.reload}>
        {c && (stuck || c.why !== "") && <Why c={c} />}
        {c && !stuck && <AppForm d={d} folder={folder} c={c} reload={q.reload} onBack={onBack} onDone={onDone} />}
      </State>
      {(!c || stuck) && (
        <div className="row-end">
          <button type="button" className="btn" onClick={onBack}>{t("src.app.back")}</button>
          {stuck && <button type="button" className="btn btn-primary" disabled={q.loading} onClick={() => void q.reload()}>{t("src.app.again")}</button>}
        </div>
      )}
    </div>
  );
}

const WHY = ["not_app", "unsupported", "no_start", "no_runtime", "pm", "outside", "taken"];
const WAY = ["not_app", "unsupported", "outside", "taken"];
const WARN = ["binds_all", "dev_server", "no_lock"];

/** What stands in the way, and the way out of it. `text` is the reason in the words of `macpanel`, which knows the file, version or site it is about. */
function Why({ c }: { c: AppCheck }) {
  const t = useT();
  const why = c.text ? `${sentence(errMsg(c.text)).replace(/\.$/, "")}.` : t(`src.app.why.${WHY.includes(c.why) ? c.why : "unknown"}`);
  return (
    <Alert tone="warn">
      {why}{WAY.includes(c.why) && ` ${t(`src.app.way.${c.why}`)}`}
      {c.why === "no_runtime" && <> <a href="#/runtime">{t("ops.in.goRt")}</a></>}
    </Alert>
  );
}

function AppForm({ d, folder, c, reload, onBack, onDone }: { d: Draft; folder: string; c: AppCheck; reload: () => Promise<void>; onBack: () => void; onDone: Done }) {
  const t = useT();
  const svcs = useServices().data?.services;
  // What the user changed; the rest follows what was recognised.
  const [over, setOver] = useState<{ kind?: AppKind; runtime?: string; build?: string; run?: string; target?: string }>({});
  const [port, setPort] = useState("");
  const [dbPick, setDb] = useState<string | null>(null);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const said = useReply<"name" | "port" | "build" | "run">({ name: SAID.name, port: SAID.port, run: ["err.sites.app_run_empty", "lab.app.no_command"] });
  const [failed, setFailed] = useState(false);
  const [notes, setNotes] = useState<string[] | null>(null);
  // The dialog may be closed while the installation runs (its progress is in the job tray). After that the page must not move by itself.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const kind = over.kind ?? c.kind;
  const own = kind !== c.kind; // the guesses are about another kind
  const { tool, toolLabel, buildPh, runPh } = kindOf(kind);
  const sameTool = tool === kindOf(c.kind).tool;
  const rts = useLoad(async () => (sameTool ? null : await get<{ runtimes: { tool: string; version: string; pruned: boolean }[] }>("/api/runtime")), [sameTool]);
  const versions = sameTool ? c.versions : (rts.data?.runtimes ?? []).filter((r) => r.tool === tool && !r.pruned).map((r) => r.version);
  const runtime = over.runtime ?? pickRuntime(sameTool ? c.runtime : "", versions);
  const noRt = versions.length === 0 && (sameTool || !!rts.data);
  const targets = own ? [] : c.targets;
  const target = over.target ?? targets[0] ?? "";
  const build = over.build ?? (own ? "" : targets[0] ? c.build.replace(targets[0], target) : c.build);
  const run = over.run ?? (own ? "" : c.run);
  // Only while they are about the command that will run.
  const warns = own ? [] : WARN.filter((w) => c.warn.includes(w) && !(w === "dev_server" && run !== c.run));
  const noShell = t(tool === "node" ? "src.app.shell" : "src.app.shellFile");
  const shell = (cmd: string) => (hasShellSigns(cmd) ? noShell : "");

  const suggested = ENGINES.find((e) => e === c.db.suggest);
  // A .env that is there already most likely names a database of its own, so then nothing is suggested.
  const db = dbPick ?? (suggested && !c.env.exists && !engineOff(svcs, suggested) ? suggested : "");
  const keys = c.env.exists ? [] : c.env.keys.filter((k) => !db || !c.db.keys.includes(k.key));
  const value = (k: EnvKey) => vals[k.key] ?? k.value;

  const submit = async () => {
    if (busy) return;
    setBusy(true);
    said.clear();
    setDb(db); // the second try starts from the same choice, whatever the folder holds by then
    try {
      const r = await post<{ job: number }>("/api/sites/app", {
        name: d.name, folder, kind, runtime, build, run, target: kind === "go" ? target : "", port: Number(port), db,
        env: Object.fromEntries(keys.map((k) => [k.key, value(k)])),
      });
      const j = await finished(r.job, t("src.app.job", { name: d.name }));
      if (!alive.current) return;
      if (j.status === "ok") {
        const warn = jobSummary(j.output, 20).filter((s) => s.kind === "warn" || s.kind === "strong").map((s) => s.text);
        return warn.length ? setNotes(warn) : onDone(d.name, db && dbNameOf(d.name), "app");
      }
      said.fail(j.output, jobFail(j.output));
      setFailed(true);
      void reload(); // the first try may have left a .env, and then the fields for it are no longer used
    } catch (x) {
      if (!alive.current) return;
      said.fail(x);
    }
    setBusy(false);
  };

  if (notes) return <Running name={d.name} notes={notes} onOpen={() => onDone(d.name, db && dbNameOf(d.name), "app")} />;
  return (
    <Form className="stack" onSubmit={submit}>
      <p className="small">{t("src.app.found", { what: appName(c) })}</p>
      <NameField d={d} app disabled={busy} reply={said.at("name")} />
      <div className="grid2">
        <Field label={t("src.app.kind")}>
          {(id) => (
            <select id={id} value={kind} disabled={busy} onChange={(e) => setOver({ kind: e.target.value as AppKind })}>
              {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
            </select>
          )}
        </Field>
        <Field label={t("ops.in.version", { tool: toolLabel })} hint={t("ops.in.versionHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} value={runtime} disabled={busy || noRt} onChange={(e) => setOver({ ...over, runtime: e.target.value })}>
              {versions.map((v) => <option key={v}>{v}</option>)}
            </select>
          )}
        </Field>
      </div>
      {noRt && <Alert tone="warn">{t("ops.in.noRt", { tool: toolLabel })} <a href="#/runtime">{t("ops.in.goRt")}</a></Alert>}
      {targets.length > 1 && (
        <Field label={t("src.app.target")} hint={t("src.app.targetHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} className="mono" value={target} disabled={busy} onChange={(e) => setOver({ ...over, target: e.target.value })}>
              {targets.map((x) => <option key={x}>{x}</option>)}
            </select>
          )}
        </Field>
      )}
      <Field label={t("src.app.build")} hint={t("src.app.buildHint")} err={shell(build)} room={noShell}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={build} disabled={busy} onChange={(e) => setOver({ ...over, build: e.target.value })} maxLength={500} placeholder={buildPh} autoComplete="off" spellCheck={false} />}
      </Field>
      <Field label={t("src.app.run")} hint={t("src.app.runHint")} need={!run} err={shell(run)} reply={said.at("run")}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={run} disabled={busy} onChange={(e) => setOver({ ...over, run: e.target.value })} maxLength={500} required placeholder={runPh} autoComplete="off" spellCheck={false} />}
      </Field>
      <Field label={t("ops.in.port")} hint={t("src.app.portHint")} err={inRange(port, 1024, 65535)} late={port.length < 4} reply={said.at("port")}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" inputMode="numeric" placeholder={t("ops.in.portPh")} value={port} disabled={busy} onChange={(e) => setPort(e.target.value.replace(/\D/g, ""))} maxLength={5} />}
      </Field>
      <DbField d={d} value={db} set={setDb} disabled={busy} made={c.db.keys.length ? "src.app.dbKeys" : "src.app.dbNoKeys"} />
      {c.env.exists && <p className="small muted">{t("src.app.envHas")}</p>}
      {c.env.exists && c.env.missing.length > 0 && (
        <div className="stack-tight">
          <p className="small muted wrap-any">{t("src.app.envMissing", { file: c.env.example })}</p>
          <Names names={c.env.missing} />
        </div>
      )}
      {keys.length > 0 && <EnvFields file={c.env.example} keys={keys} value={value} set={(k, v) => setVals((o) => ({ ...o, [k]: v }))} disabled={busy} />}
      {/* Here and not at the top: they go away with the kind or the command they are about, and the field someone types in must not move. */}
      {warns.map((w) => <Alert key={w} tone="warn">{t(`src.app.w.${w}`)}</Alert>)}
      <p className="small muted">{t("common.reauth")}</p>
      {said.rest && <Alert>{said.rest}</Alert>}
      {said.rest && failed && <p className="small muted">{t("src.app.kept")}</p>}
      {busy && <p className="small muted" role="status">{t("src.app.bg")}</p>}
      <FormEnd lacks={[noRt && t("ops.in.lack.version", { tool: toolLabel })]}>
        <button type="button" className="btn" onClick={busy ? d.close : onBack}>{t(busy ? "common.close" : "src.app.back")}</button>
        <Send busy={busy}>{t(busy ? "src.app.installing" : "apps.install")}</Send>
      </FormEnd>
    </Form>
  );
}

function EnvFields({ file, keys, value, set, disabled }: { file: string; keys: EnvKey[]; value: (k: EnvKey) => string; set: (key: string, v: string) => void; disabled: boolean }) {
  const t = useT();
  const many = keys.length > MANY;
  // By what the example holds and not by what is typed: a field must not move while someone types in it.
  const sorted = many ? [...keys.filter((k) => !k.value), ...keys.filter((k) => k.value)] : keys;
  const body = (
    <>
      <p className="small muted wrap-any">{t("src.app.envD", { file })}</p>
      {sorted.map((k) => <EnvField key={k.key} k={k} value={value(k)} set={(v) => set(k.key, v)} disabled={disabled} />)}
    </>
  );
  if (many) return <Fold title={t("src.app.env")} meta={t("src.app.envMeta", { n: keys.length, empty: keys.filter((k) => !value(k)).length })}>{body}</Fold>;
  return (
    <section className="stack" aria-labelledby="app-env">
      <h3 id="app-env" className="h3">{t("src.app.env")}</h3>
      {body}
    </section>
  );
}

function EnvField({ k, value, set, disabled }: { k: EnvKey; value: string; set: (v: string) => void; disabled: boolean }) {
  const t = useT();
  const [show, setShow] = useState(false);
  const input = (id: string) => <input id={id} className="mono" type={k.secret && !show ? "password" : "text"} value={value} disabled={disabled} onChange={(e) => set(e.target.value)} placeholder={t("src.app.envEmpty")} autoComplete={k.secret ? "new-password" : "off"} spellCheck={false} />;
  return (
    <Field label={<span className="mono wrap-any">{k.key}</span>}>
      {(id) => !k.secret ? input(id) : (
        <div className="row">
          {input(id)}
          <ShowButton show={show} set={setShow} disabled={disabled} of={k.key} />
          {k.make && <button type="button" className="btn" disabled={disabled} onClick={() => { set(randomSecret()); setShow(true); }}>{t("settings.users.random")}<span className="sr"> {k.key}</span></button>}
        </div>
      )}
    </Field>
  );
}

/** The app runs, but its installation had something to say: that stays open until it is read. */
function Running({ name, notes, onOpen }: { name: string; notes: string[]; onOpen: () => void }) {
  const t = useT();
  return (
    <div className="stack">
      <h3 className="h3" ref={focusIn} tabIndex={-1}>{t("src.app.done", { name })}</h3>
      {notes.map((n) => <Alert key={n} tone="warn">{sentence(n)}</Alert>)}
      <div className="row-end">
        <button type="button" className="btn btn-primary" onClick={onOpen}>{t("src.app.open")}</button>
      </div>
    </div>
  );
}
