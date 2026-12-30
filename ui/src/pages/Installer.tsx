import { useEffect, useRef, useState } from "react";
import { errText, get, post } from "../api";
import type { PostUrl } from "../api.gen";
import { trackJob } from "../jobs";
import { useServices } from "../data";
import { engineOff, engineOption, usableEngine, type Engine } from "../features/db/engines";
import { Alert, Field, Modal, useLoad } from "../ui";
import { useT } from "../i18n";
import { jobFail } from "../features/php/reason";
import { CloneDone } from "../features/sites/CloneDone";
import { useNoPhp, usePhpPreferred, usePhpVersions } from "../features/sites/usePhpVersions";

// Same as newSiteRE and appNameRE in internal/sites/install.go. An app runs as a worker, so its name starts with a letter.
// The rule is put in `pattern` instead of being used to disable the button: the browser points to the field and states the rule.
export const NAME = "[a-z0-9]([a-z0-9\\-]{0,28}[a-z0-9])?";
export const APP_NAME = "[a-z]([a-z0-9\\-]{0,28}[a-z0-9])?";
/** 1024-65535. */
export const PORT = "102[4-9]|10[3-9][0-9]|1[1-9][0-9]{2}|[2-9][0-9]{3}|[1-5][0-9]{4}|6[0-4][0-9]{3}|65[0-4][0-9]{2}|655[0-2][0-9]|6553[0-5]";
const DBS: Engine[] = ["mariadb", "mysql"];

/** A name for the copy that is always valid: at most 30 characters, does not end in a hyphen, and is not the name of the source. */
export function stagingName(src: string): string {
  const fit = (tail: string) => src.slice(0, 30 - tail.length).replace(/-+$/, "") + tail;
  const first = fit("-staging");
  return first === src ? fit("-staging-2") : first;
}

type Kind = "laravel" | "wordpress" | "go" | "python" | "nextjs";
const KINDS: { id: Kind; label: string; tool?: string }[] = [
  { id: "laravel", label: "Laravel" },
  { id: "wordpress", label: "WordPress" },
  { id: "go", label: "Go", tool: "go" },
  { id: "python", label: "Python", tool: "python" },
  { id: "nextjs", label: "Next.js", tool: "node" },
];
const APP_HINT: Record<string, string> = {
  go: "ops.in.hint.go",
  python: "ops.in.hint.python",
  nextjs: "ops.in.hint.nextjs",
};

function useRun(onDone: (name: string, output: string) => void) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // The dialog may be closed while the install runs (its progress is in the tray). After that the page must not navigate on its own.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const run = async (path: PostUrl, body: object, label: string, name: string) => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>(path, body);
      trackJob(r.job, label, (j) => {
        if (!alive.current) return;
        setBusy(false);
        if (j.status === "ok") onDone(name, j.output);
        else setErr(jobFail(j.output));
      });
    } catch (x) {
      setBusy(false);
      setErr(errText(x));
    }
  };
  return { busy, err, run };
}

export function InstallModal({ onClose, onDone }: { onClose: () => void; onDone: (name: string) => void }) {
  const t = useT();
  const phpVersions = usePhpVersions();
  const noPhp = useNoPhp();
  const [kind, setKind] = useState<Kind>("laravel");
  const [runtime, setRuntime] = useState("");
  const [port, setPort] = useState("");
  const rts = useLoad(() => get<{ runtimes: { tool: string; version: string; default: boolean; pruned: boolean }[] }>("/api/runtime"));
  const [name, setName] = useState("");
  const preferred = usePhpPreferred();
  const [phpPick, setPhpPick] = useState("");
  const php = phpPick || preferred;
  const svcs = useServices().data?.services;
  const [dbPick, setDbPick] = useState("");
  const db = (dbPick || usableEngine(svcs, DBS)) as Engine; // the one that is running, not merely installed: the install fails when its server is off
  const { busy, err, run } = useRun(onDone);
  const meta = KINDS.find((k) => k.id === kind)!;
  const isApp = !!meta.tool;
  const tool = kind === "nextjs" ? "Node" : meta.label;
  const versions = (rts.data?.runtimes ?? []).filter((r) => r.tool === meta.tool && !r.pruned);
  const def = versions.find((r) => r.default);
  // Without a version the server uses its default. If there is no default yet, the first installed version is preselected.
  const rv = runtime || (def ? "" : (versions[0]?.version ?? ""));
  // What the server is sure to refuse is said now, not after a name and a password have been typed.
  const missing = !isApp || !rts.data ? "" : versions.length === 0 ? tool : kind === "nextjs" && !rts.data.runtimes.some((r) => r.tool === "pnpm") ? "pnpm" : "";
  const noRt = isApp ? missing !== "" : noPhp;
  const noDb = !isApp && !!engineOff(svcs, db);
  const blocked = noRt || noDb;
  const portNum = Number(port);
  return (
    <Modal title={t("ops.in.title")} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (!busy && !blocked) run("/api/installer", isApp ? { kind, name, ...(rv ? { runtime: rv } : {}), ...(portNum ? { port: portNum } : {}) } : { kind, name, php, db }, t("ops.in.job", { kind: meta.label, name }), name); }}>
        <p className="small muted">{isApp ? t(APP_HINT[kind]) : <>{t("ops.in.A")} <span className="mono">{t("ops.in.dirPath")}</span>{t("ops.in.B")} <span className="mono">{t("ops.in.siteHost")}</span>{t("ops.in.C")}</>} {t("ops.in.D")}</p>
        <div className="seg seg-kinds" role="group" aria-label={t("ops.in.kindAria")}>
          {KINDS.map((k) => (
            <button key={k.id} type="button" className={`seg-btn ${kind === k.id ? "on" : ""}`} aria-pressed={kind === k.id} onClick={() => { setKind(k.id); setRuntime(""); }}>{k.label}</button>
          ))}
        </div>
        <Field label={t("ops.in.siteName")} hint={t(isApp ? "ops.in.appNameHint" : "ops.in.siteNameHint")}>{(id, dd) => <input id={id} aria-describedby={dd} data-autofocus className="mono" placeholder={t("ops.in.siteNamePh")} pattern={isApp ? APP_NAME : NAME} title={t(isApp ? "ops.in.appNameTitle" : "ops.in.siteNameTitle")} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} maxLength={30} required autoComplete="off" spellCheck={false} />}</Field>
        {isApp ? (
          <>
            <Field label={t("ops.in.version", { tool })} hint={t("ops.in.versionHint")}>
              {(id, dd) => (
                <select id={id} aria-describedby={dd} value={rv} onChange={(e) => setRuntime(e.target.value)}>
                  {(def || versions.length === 0) && <option value="">{def ? t("ops.in.defaultV", { v: def.version }) : t("ops.in.default")}</option>}
                  {versions.filter((v) => v !== def).map((v) => <option key={v.version} value={v.version}>{v.version}</option>)}
                </select>
              )}
            </Field>
            <Field label={t("ops.in.port")} hint={t("ops.in.portHint")}>
              {(id, dd) => <input id={id} aria-describedby={dd} className="mono" inputMode="numeric" placeholder={t("ops.in.portPh")} pattern={PORT} title={t("ops.in.portTitle")} value={port} onChange={(e) => setPort(e.target.value.replace(/\D/g, ""))} maxLength={5} />}
            </Field>
          </>
        ) : (
          <>
        <Field label={t("ops.in.database")}>
          {(id) => (
            <select id={id} value={db} onChange={(e) => setDbPick(e.target.value)}>
              {DBS.map((d) => <option key={d} value={d} disabled={!!engineOff(svcs, d)}>{engineOption(svcs, d)}</option>)}
            </select>
          )}
        </Field>
        <Field label={t("ops.in.phpVersion")}>{(id) => <select id={id} value={php} onChange={(e) => setPhpPick(e.target.value)}>{phpVersions.map((v) => <option key={v}>{v}</option>)}</select>}</Field>
          </>
        )}
        {noRt && <Alert tone="warn">{isApp ? t("ops.in.noRt", { tool: missing }) : t("manage.site.noPhp")} <a href="#/runtime">{t("ops.in.goRt")}</a></Alert>}
        {noDb && (DBS.every((d) => engineOff(svcs, d as Engine) === "not_installed")
          ? <Alert tone="warn">{t("ops.in.noDbYet")} <a href="#/database">{t("ops.in.goDb")}</a></Alert>
          : <Alert tone="warn">{t("ops.in.noDb")} <a href="#/aplikasi">{t("manage.db.openApps")}</a></Alert>)}
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{busy ? t("common.close") : t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy || blocked}>{busy ? t("ops.in.installing") : t("apps.install")}</button>
        </div>
      </form>
    </Modal>
  );
}

/** `laravel`: a site that surely is not WordPress, so the note about keys in the database is left out. */
export function CloneModal({ src, laravel, onClose, onDone }: { src: string; laravel?: boolean; onClose: () => void; onDone: (name: string) => void }) {
  const t = useT();
  const [dst, setDst] = useState(() => stagingName(src));
  const [withDb, setWithDb] = useState(true);
  const [made, setMade] = useState<{ name: string; output: string } | null>(null);
  const { busy, err, run } = useRun((name, output) => setMade({ name, output }));
  if (made) return <CloneDone {...made} onClose={() => onDone(made.name)} onOpen={() => onDone(made.name)} />;
  return (
    <Modal title={t("ops.in.cloneTitle", { src })} onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (!busy) run(`/api/sites/${src}/clone`, { dst, with_db: withDb }, t("ops.in.cloneJob", { src, dst }), dst); }}>
        <p className="small muted">{t("ops.in.cloneA")} <span className="mono">.git</span>, <span className="mono">node_modules</span>{t("ops.in.cloneB")} <span className="mono">{t("ops.in.dirPath")}</span>{t("ops.in.cloneC")} <span className="mono">.env</span> {t("ops.in.cloneD")}</p>
        <p className="small">{t("clone.before")}{withDb && ` ${t("clone.beforeDb")}`}</p>
        {withDb && !laravel && <p className="small">{t("clone.beforeWp")}</p>}
        <Field label={t("ops.in.newName")} hint={t("ops.in.siteNameHint")}>{(id, dd) => <input id={id} aria-describedby={dd} data-autofocus className="mono" placeholder={t("ops.in.newNamePh")} pattern={`(?!${src}$)${NAME}`} title={t("ops.in.newNameTitle", { src })} value={dst} onChange={(e) => setDst(e.target.value.toLowerCase())} maxLength={30} required autoComplete="off" spellCheck={false} />}</Field>
        <div className="checks">
          <label className="check"><input type="checkbox" checked={withDb} onChange={(e) => setWithDb(e.target.checked)} />{t("ops.in.withDb")}</label>
        </div>
        {err && <Alert>{err}</Alert>}
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{busy ? t("common.close") : t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={busy}>{busy ? t("ops.in.cloning") : t("ops.in.clone")}</button>
        </div>
      </form>
    </Modal>
  );
}
