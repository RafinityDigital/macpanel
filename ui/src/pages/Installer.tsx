import { useEffect, useRef, useState } from "react";
import { get, post } from "../api";
import type { PostUrl } from "../api.gen";
import { trackJob } from "../jobs";
import { useServices } from "../data";
import { engineOff, engineOption, usableEngine, type Engine } from "../features/db/engines";
import { Alert, Field, Form, FormEnd, Modal, Send, inRange, unless, useLoad, useReply } from "../ui";
import { t as tr, useT } from "../i18n";
import { jobFail } from "../features/php/reason";
import { CloneDone } from "../features/sites/CloneDone";
import { useNoPhp, usePhpPreferred, usePhpVersions } from "../features/sites/usePhpVersions";

// Same as newSiteRE and appNameRE in internal/sites/install.go. An app runs as a worker, so its name starts with a letter.
export const NAME = "[a-z0-9]([a-z0-9\\-]{0,28}[a-z0-9])?";
export const APP_NAME = "[a-z]([a-z0-9\\-]{0,28}[a-z0-9])?";
/** Same as core.SiteRE. A site whose folder is created by the panel has the shorter limit in NAME. */
const LONG_NAME = "[a-z0-9]([a-z0-9\\-]{0,38}[a-z0-9])?";
/** What is wrong with the name of a site. `app`: it also runs as a worker; `long`: its folder is there already. */
export const nameErr = (name: string, kind: "site" | "app" | "long") => unless(name, kind === "app" ? APP_NAME : kind === "long" ? LONG_NAME : NAME, tr(kind === "app" ? "ops.in.appNameTitle" : "ops.in.siteNameTitle"));
/** What the server says about one field of these forms. */
export const SAID = {
  name: ["err.sites.name_lowercase_letters_digits", "err.sites.invalid_reserved_site_name", "err.sites.app_project_name_start", "err.sites.copy_name", "err.core.invalid_site_name", "lab.addsite.exists", "lab.addsite.paused", "lab.addsite.extra_domain_taken", "lab.addsite.name_invalid", "lab.install.name_reserved", "lab.projects.name_taken", "lab.site.already_exists"],
  folder: ["err.core.folder_does_not_exist", "err.core.folder_under_macpanelwwwroot", "err.core.path_absolute_start", "err.core.invalid_path", "err.core.target_not_folder", "err.sites.target_folder", "lab.addsite.folder_special"],
  port: ["err.core.port_not_allowed_102465535", "err.sites.port_102465535_not_system", "err.sites.proxy_target_port", "err.common.port_165535"],
} as const;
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
  const said = useReply<"name" | "port">(SAID);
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
    said.clear();
    try {
      const r = await post<{ job: number }>(path, body);
      trackJob(r.job, label, (j) => {
        if (!alive.current) return;
        setBusy(false);
        if (j.status === "ok") onDone(name, j.output);
        else said.fail(j.output, jobFail(j.output));
      });
    } catch (x) {
      setBusy(false);
      said.fail(x);
    }
  };
  return { busy, said, run };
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
  const { busy, said, run } = useRun(onDone);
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
      <Form className="stack" onSubmit={() => { if (!busy && !blocked) run("/api/installer", isApp ? { kind, name, ...(rv ? { runtime: rv } : {}), ...(portNum ? { port: portNum } : {}) } : { kind, name, php, db }, t("ops.in.job", { kind: meta.label, name }), name); }}>
        <p className="small muted">{isApp ? t(APP_HINT[kind]) : <>{t("ops.in.A")} <span className="mono">{t("ops.in.dirPath")}</span>{t("ops.in.B")} <span className="mono">{t("ops.in.siteHost")}</span>{t("ops.in.C")}</>} {t("ops.in.D")}</p>
        <div className="seg seg-kinds" role="group" aria-label={t("ops.in.kindAria")}>
          {KINDS.map((k) => (
            <button key={k.id} type="button" className={`seg-btn ${kind === k.id ? "on" : ""}`} aria-pressed={kind === k.id} onClick={() => { setKind(k.id); setRuntime(""); }}>{k.label}</button>
          ))}
        </div>
        <Field label={t("ops.in.siteName")} hint={t(isApp ? "ops.in.appNameHint" : "ops.in.siteNameHint")} need={!name} err={nameErr(name, isApp ? "app" : "site")} late={name.endsWith("-")} reply={said.at("name")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus className="mono" placeholder={t("ops.in.siteNamePh")} value={name} onChange={(e) => setName(e.target.value.toLowerCase())} maxLength={30} required autoComplete="off" spellCheck={false} />}</Field>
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
            <Field label={t("ops.in.port")} hint={t("ops.in.portHint")} err={inRange(port, 1024, 65535)} late={port.length < 4} reply={said.at("port")}>
              {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" inputMode="numeric" placeholder={t("ops.in.portPh")} value={port} onChange={(e) => setPort(e.target.value.replace(/\D/g, ""))} maxLength={5} />}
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
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd lacks={[noRt && (isApp ? t("ops.in.lack.version", { tool: missing }) : t("dev.site.lack.php")), noDb && t("ops.in.lack.db")]}>
          <button type="button" className="btn" onClick={onClose}>{busy ? t("common.close") : t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("ops.in.installing") : t("apps.install")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}

/** `laravel`: a site that surely is not WordPress, so the note about keys in the database is left out. */
export function CloneModal({ src, laravel, onClose, onDone }: { src: string; laravel?: boolean; onClose: () => void; onDone: (name: string) => void }) {
  const t = useT();
  const [dst, setDst] = useState(() => stagingName(src));
  const [withDb, setWithDb] = useState(true);
  const [made, setMade] = useState<{ name: string; output: string } | null>(null);
  const { busy, said, run } = useRun((name, output) => setMade({ name, output }));
  if (made) return <CloneDone {...made} onClose={() => onDone(made.name)} onOpen={() => onDone(made.name)} />;
  return (
    <Modal title={t("ops.in.cloneTitle", { src })} onClose={onClose}>
      <Form className="stack" onSubmit={() => { if (!busy) run(`/api/sites/${src}/clone`, { dst, with_db: withDb }, t("ops.in.cloneJob", { src, dst }), dst); }}>
        <p className="small muted">{t("ops.in.cloneA")} <span className="mono">.git</span>, <span className="mono">node_modules</span>{t("ops.in.cloneB")} <span className="mono">{t("ops.in.dirPath")}</span>{t("ops.in.cloneC")} <span className="mono">.env</span> {t("ops.in.cloneD")}</p>
        <p className="small">{t("clone.before")}{withDb && ` ${t("clone.beforeDb")}`}</p>
        {withDb && !laravel && <p className="small">{t("clone.beforeWp")}</p>}
        <Field label={t("ops.in.newName")} hint={t("ops.in.siteNameHint")} need={!dst} err={dst === src ? t("ops.in.newNameTitle", { src }) : nameErr(dst, "site")} late={dst === src || dst.endsWith("-")} reply={said.at("name")}>{(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus className="mono" placeholder={t("ops.in.newNamePh")} value={dst} onChange={(e) => setDst(e.target.value.toLowerCase())} maxLength={30} required autoComplete="off" spellCheck={false} />}</Field>
        <div className="checks">
          <label className="check"><input type="checkbox" checked={withDb} onChange={(e) => setWithDb(e.target.checked)} />{t("ops.in.withDb")}</label>
        </div>
        {said.rest && <Alert>{said.rest}</Alert>}
        <FormEnd>
          <button type="button" className="btn" onClick={onClose}>{busy ? t("common.close") : t("common.cancel")}</button>
          <Send busy={busy}>{busy ? t("ops.in.cloning") : t("ops.in.clone")}</Send>
        </FormEnd>
      </Form>
    </Modal>
  );
}
