import { useState, type ReactNode } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, ConfirmDialog, Field, Form, Modal, inRange, useReply } from "../../ui";
import { jobFail } from "../php/reason";
import { AppSetup } from "./AppSetup";
import { ExistingFolder, FromGit } from "./SiteSources";
import { Actions, ApacheCheck, DbField, NameField, PhpField, dbNameOf, type Done, type Draft } from "./siteFields";
import { SAID } from "../../pages/Installer";
import { finished, siteNameFrom, type KeptFolder } from "./source";
import { useNoPhp, usePhpPreferred } from "./usePhpVersions";

const SOURCES = ["new", "folder", "git", "port"] as const;

function NewFolder({ d, quick }: { d: Draft; quick: ReactNode }) {
  const t = useT();
  const preferred = usePhpPreferred();
  const noPhp = useNoPhp();
  const [mode, setMode] = useState("php");
  const [pick, setPick] = useState("");
  const [apache, setApache] = useState(false);
  const [db, setDb] = useState("");
  const php = mode === "php" ? pick || preferred : "";
  const engine = mode === "php" ? db : ""; // a choice made before switching to static must not be sent
  return (
    <Form className="stack" onSubmit={() => d.create("/api/sites/new", { name: d.name, ...(php ? { php } : {}), ...(apache ? { apache } : {}) }, engine)}>
      <p className="small muted">{t("src.new.d")} <span className="mono wrap-any">~/MacPanel/wwwroot/{d.name || t("dev.site.nameWord")}</span>{mode === "php" && `. ${t("src.new.public")}`}</p>
      <NameField d={d} focus />
      <Field label={t("dev.site.kind")}>
        {(id) => (
          <select id={id} value={mode} disabled={d.created} onChange={(e) => setMode(e.target.value)}>
            <option value="php">PHP</option>
            <option value="statis">{t("src.new.static")}</option>
          </select>
        )}
      </Field>
      {mode === "php" && !noPhp && <PhpField value={php} set={setPick} disabled={d.created} />}
      <ApacheCheck on={apache} set={setApache} disabled={d.created} />
      {mode === "php" && <DbField d={d} value={db} set={setDb} />}
      {mode === "php" && noPhp && <Alert tone="warn">{t("manage.site.noPhp")} <a href="#/runtime">{t("ops.in.goRt")}</a></Alert>}
      {!d.created && quick}
      <Actions d={d} db={engine} lacks={[mode === "php" && !php && t("dev.site.lack.php")]} />
    </Form>
  );
}

function OnPort({ d }: { d: Draft }) {
  const t = useT();
  const [port, setPort] = useState("");
  const [db, setDb] = useState("");
  return (
    <Form className="stack" onSubmit={() => d.create("/api/sites", { name: d.name, target: port }, db)}>
      <p className="small muted">{t("src.port.d")}</p>
      <NameField d={d} long />
      <Field label={t("dev.site.appPort")} hint={t("dev.site.portHint")} need={!port} err={inRange(port, 1024, 65535)} late={/^\d{1,3}$/.test(port)} reply={d.said.at("port")}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={port} disabled={d.created} onChange={(e) => setPort(e.target.value)} required inputMode="numeric" placeholder="3000" />}
      </Field>
      <DbField d={d} value={db} set={setDb} />
      <Actions d={d} db={db} />
    </Form>
  );
}

export function AddSite({ onClose, onDone, onInstall }: { onClose: () => void; onDone: Done; onInstall?: () => void }) {
  const t = useT();
  const [source, setSource] = useState<(typeof SOURCES)[number]>("new");
  // The folder that the second step is about; "" = still choosing where the code comes from. Coming back from it, `folder` is selected again.
  const [app, setApp] = useState("");
  const [folder, setFolder] = useState("");
  const [name, setName] = useState("");
  const [created, setCreated] = useState(false);
  const [busy, setBusy] = useState(false);
  const said = useReply<keyof typeof SAID>({ name: SAID.name, ...(source === "folder" && { folder: SAID.folder }), ...(source === "port" && { port: SAID.port }) });
  const [purge, setPurge] = useState<{ folder: KeptFolder; reload: () => Promise<void> } | null>(null);
  const create: Draft["create"] = async (path, body, db) => {
    setBusy(true);
    said.clear();
    let made = created;
    try {
      if (!made) {
        await post(path, body);
        made = true;
        setCreated(true);
      }
      if (db) await post("/api/db", { name: dbNameOf(name), engine: db });
      onDone(name, db ? dbNameOf(name) : "");
    } catch (x) {
      said.fail(x, made ? t("dev.site.dbFail", { err: errText(x) }) : undefined);
      setBusy(false);
    }
  };
  const d: Draft = { name, setName, created, busy, said, create, close: onClose, skipDb: () => onDone(name) };
  const toFolder = (f: string) => {
    setSource("folder");
    setFolder(f);
    said.clear();
  };
  const toApp = (f: string) => {
    toFolder(f);
    if (!name) setName(siteNameFrom(f)); // a path that was typed by hand
    setApp(f);
  };
  const quick = onInstall && (
    <p className="small muted site-quick">
      {t("src.quick")} <button type="button" className="linklike" onClick={onInstall}>{t("dev.sl.quick")}</button>.
    </p>
  );
  return (
    <>
      <Modal title={t(app ? "src.app.title" : "dev.site.add")} onClose={created ? () => onDone(name) : onClose}>
        {app ? (
          <AppSetup d={d} folder={app} onBack={() => setApp("")} onDone={onDone} />
        ) : (
          <div className="stack">
            <div className="seg seg-kinds seg-src" role="group" aria-label={t("src.aria")}>
              {SOURCES.map((s) => (
                <button key={s} type="button" className={`seg-btn ${source === s ? "on" : ""}`} aria-pressed={source === s} disabled={created || busy} onClick={() => { setSource(s); setFolder(""); said.clear(); }}>{t(`src.${s}`)}</button>
              ))}
            </div>
            {source === "new" && <NewFolder d={d} quick={quick} />}
            {source === "folder" && <ExistingFolder d={d} start={folder} onApp={toApp} onPurge={(folder, reload) => setPurge({ folder, reload })} />}
            {source === "git" && <FromGit d={d} onDone={onDone} onApp={toApp} onFolder={toFolder} />}
            {source === "port" && <OnPort d={d} />}
          </div>
        )}
      </Modal>
      {/* Kept outside the dialog above: Enter in its field would otherwise submit the form behind it. */}
      {purge && (
        <ConfirmDialog
          title={t("src.rep.purgeTitle", { name: purge.folder.name })}
          word={purge.folder.name}
          verb={t("src.rep.purge")}
          body={<p>{t("src.rep.purgeBody")}</p>}
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/sites/replaced", { id: purge.folder.id, action: "purge", confirm: purge.folder.name });
            const j = await finished(r.job, t("job.folder_purge", { detail: purge.folder.name }));
            await purge.reload();
            if (j.status !== "ok") throw new Error(jobFail(j.output));
          }}
          onClose={() => setPurge(null)}
        />
      )}
    </>
  );
}
