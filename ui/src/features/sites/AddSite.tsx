import { useState } from "react";
import { errText, post } from "../../api";
import { useServices } from "../../data";
import { Alert, Field, Modal } from "../../ui";
import { ENGINES, engineOff, engineOption } from "../db/engines";
import { useNoPhp, usePhpPreferred, usePhpVersions } from "./usePhpVersions";
import { useT } from "../../i18n";

/** Nama database yang diterima server (core.DbRE). Nama situs boleh diawali angka, nama database tidak. */
const DB_NAME = /^[a-z][a-z0-9_]{0,31}$/;

export function AddSite({ onClose, onDone, onInstall }: { onClose: () => void; onDone: (name: string, db?: string) => void; onInstall?: () => void }) {
  const t = useT();
  const phpVersions = usePhpVersions();
  const noPhp = useNoPhp();
  const [name, setName] = useState("");
  const [dbPick, setDbEngine] = useState("");
  const svcs = useServices().data?.services;
  const [mode, setMode] = useState("php");
  const [target, setTarget] = useState("");
  const preferred = usePhpPreferred();
  const [phpPick, setPhpPick] = useState("");
  const php = phpPick || preferred;
  const [apache, setApache] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // Situs sudah jadi tetapi databasenya gagal: percobaan berikutnya hanya membuat database, bukan situs yang sama sekali lagi.
  const [created, setCreated] = useState(false);
  // Pilihan database tidak tampil untuk situs statis, jadi pilihan dari jenis sebelumnya tidak boleh ikut terkirim.
  const dbEngine = mode === "statis" ? "" : dbPick;
  const dbName = name.replace(/-/g, "_");
  const dbBad = dbEngine !== "" && name !== "" && !DB_NAME.test(dbName);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    let made = created;
    try {
      if (!made) {
        const body: Record<string, string | boolean> = { name, target };
        if (mode === "php") body.php = php;
        if (apache && mode !== "proxy") body.apache = true;
        await post("/api/sites", body);
        made = true;
        setCreated(true);
      }
      if (dbEngine) await post("/api/db", { name: dbName, engine: dbEngine });
      onDone(name, dbEngine ? dbName : "");
    } catch (x) {
      setErr(made ? t("dev.site.dbFail", { err: errText(x) }) : errText(x));
      setBusy(false);
    }
  };
  return (
    <Modal title={t("dev.site.add")} onClose={created ? () => onDone(name) : onClose}>
      <form onSubmit={submit} className="stack">
        <Field label={t("dev.col.name")} hint={t("dev.site.nameHint", { name: name || t("dev.site.nameWord") })}>
          {(id, d) => <input id={id} aria-describedby={d} data-autofocus placeholder={t("dev.site.namePh")} maxLength={40} value={name} disabled={created} onChange={(e) => setName(e.target.value.toLowerCase())} required pattern="[a-z0-9]([a-z0-9\-]{0,38}[a-z0-9])?" title={t("ops.in.siteNameTitle")} />}
        </Field>
        <Field label={t("dev.site.kind")}>
          {(id) => (
            <select id={id} value={mode} disabled={created} onChange={(e) => { setMode(e.target.value); setTarget(""); if (e.target.value === "proxy") setApache(false); }}>
              <option value="php">{t("dev.site.opt.php")}</option>
              <option value="statis">{t("dev.site.opt.static")}</option>
              <option value="proxy">{t("dev.site.opt.proxy")}</option>
            </select>
          )}
        </Field>
        <Field label={mode === "proxy" ? t("dev.site.appPort") : t("dev.site.folder")} hint={mode === "proxy" ? t("dev.site.portHint") : t("dev.site.pathHint")}>
          {(id, d) => <input id={id} aria-describedby={d} className="mono" value={target} disabled={created} onChange={(e) => setTarget(e.target.value)} required inputMode={mode === "proxy" ? "numeric" : undefined} pattern={mode === "proxy" ? "[0-9]{4,5}" : undefined} title={mode === "proxy" ? t("dev.set.portTitle") : undefined} placeholder={mode === "proxy" ? "3000" : t("dev.site.folderPh")} />}
        </Field>
        {mode !== "proxy" && (
          <label className="check">
            <input type="checkbox" checked={apache} disabled={created} onChange={(e) => setApache(e.target.checked)} />
            {t("dev.site.apache")}
          </label>
        )}
        {mode === "php" && (
          <Field label={t("dev.site.phpVer")}>
            {(id) => (
              <select id={id} value={php} disabled={created} onChange={(e) => setPhpPick(e.target.value)}>
                {phpVersions.map((v) => <option key={v}>{v}</option>)}
              </select>
            )}
          </Field>
        )}
        {mode !== "statis" && (
          <Field label={t("dev.site.dbOpt")} hint={dbEngine ? t("dev.site.dbHintOn", { name: dbName || t("dev.site.nameWord") }) : t("dev.site.dbHintOff")}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={dbPick} onChange={(e) => setDbEngine(e.target.value)}>
                <option value="">{t("dev.site.noDb")}</option>
                {ENGINES.map((en) => <option key={en} value={en} disabled={!!engineOff(svcs, en)}>{engineOption(svcs, en)}</option>)}
              </select>
            )}
          </Field>
        )}
        {mode === "php" && noPhp && <Alert tone="warn">{t("manage.site.noPhp")}</Alert>}
        {mode !== "proxy" && onInstall && !created && (
          <p className="small muted site-quick">
            {t("dev.site.noFolder")} <button type="button" className="linklike" onClick={onInstall}>{t("dev.sl.quick")}</button> {t("dev.site.noFolderDesc")}
          </p>
        )}
        {dbBad && <Alert tone="warn">{t("manage.site.dbName")}</Alert>}
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          {created ? (
            <button type="button" className="btn" disabled={busy} onClick={() => onDone(name)}>{t("manage.site.dbSkip")}</button>
          ) : (
            <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          )}
          <button className="btn btn-primary" disabled={busy || dbBad || !name || !target || (mode === "php" && !php) || (created && !dbEngine)}>
            {busy ? t("dev.task.creating") : created ? t("manage.site.dbRetry") : t("dev.site.create")}
          </button>
        </div>
      </form>
    </Modal>
  );
}
