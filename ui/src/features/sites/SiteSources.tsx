import { useEffect, useRef, useState } from "react";
import { FolderCheck } from "lucide-react";
import { errText, fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, EmptyState, Field, Form, FormEnd, Send, State, unless, useLoad, useReply } from "../../ui";
import { jobFail } from "../php/reason";
import { Fold } from "../ui/Fold";
import { nextFolder } from "./appCheck";
import { Actions, ApacheCheck, DbField, NameField, PhpField, type Done, type Draft } from "./siteFields";
import { SAID } from "../../pages/Installer";
import { GitAccess } from "./GitAccess";
import { finished, parseGitUrl, readFolders, servedPath, siteNameFrom, type KeptFolder } from "./source";
import { useNoPhp, usePhpPreferred, usePhpVersions } from "./usePhpVersions";

const MANUAL = "?"; // not a possible folder name in the list: "?" is refused by the server
/** Folders that may hold an app that was not recognised as one. */
const MAYBE_APP = ["app", "build", "static", "unknown"];

/** Folders deleted together with their site are kept for a while; this is where they come back from. */
function Kept({ rows, reload, onBack, onPurge }: { rows: KeptFolder[]; reload: () => Promise<void>; onBack: (name: string) => void; onPurge: (f: KeptFolder) => void }) {
  const t = useT();
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const restore = async (f: KeptFolder) => {
    setBusy(f.id);
    setErr("");
    try {
      const r = await post<{ job: number }>("/api/sites/replaced", { id: f.id, action: "restore" });
      const j = await finished(r.job, t("job.folder_restore", { detail: f.name }));
      await reload();
      if (j.status === "ok") onBack(f.name);
      else setErr(jobFail(j.output));
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy("");
    }
  };
  return (
    <Fold title={t("src.rep.title")} meta={String(rows.length)}>
      <ul className="list">
        {rows.map((f) => (
          <li key={f.id} className="list-row">
            <span><span className="mono">{f.name}</span> <span className="small muted">{fmtTime(f.at)}{f.kb > 0 && `, ${fmtBytes(f.kb * 1024)}`}</span></span>
            <span className="row">
              <button type="button" className="btn btn-sm" disabled={busy !== ""} onClick={() => void restore(f)}>{t(busy === f.id ? "common.processing" : "src.rep.restore")}<span className="sr"> {f.name}</span></button>
              <button type="button" className="btn btn-sm btn-danger-ghost" disabled={busy !== ""} onClick={() => onPurge(f)}>{t("src.rep.purge")}<span className="sr"> {f.name}</span></button>
            </span>
          </li>
        ))}
      </ul>
      {err && <Alert>{err}</Alert>}
    </Fold>
  );
}

/** `start`: the folder that is selected first. `onApp` opens the next step, for a folder that holds an app. */
export function ExistingFolder({ d, start = "", onApp, onPurge }: { d: Draft; start?: string; onApp: (folder: string) => void; onPurge: (f: KeptFolder, reload: () => Promise<void>) => void }) {
  const t = useT();
  const q = useLoad(readFolders);
  const preferred = usePhpPreferred();
  const noPhp = useNoPhp();
  const rows = q.data?.folders ?? [];
  const byHand = /^[~/]/.test(start); // a path instead of the name of a listed folder
  const [pick, setPick] = useState(byHand ? MANUAL : start);
  const [typed, setTyped] = useState(byHand ? start : "");
  // Choices that override what was recognised; cleared when another folder is chosen.
  const [over, setOver] = useState<{ mode?: string; root?: string; php?: string }>({});
  const [apache, setApache] = useState(false);
  const [db, setDb] = useState("");
  const autoName = useRef(siteNameFrom(start));
  const manual = pick === MANUAL || (!!q.data && rows.length === 0);
  const f = manual ? undefined : rows.find((r) => r.path === pick);
  const choose = (path: string) => {
    setPick(path);
    setOver({});
    setDb("");
  };
  useEffect(() => {
    if (!f || (d.name !== "" && d.name !== autoName.current)) return; // a name typed by hand stays
    autoName.current = f.name;
    d.setName(f.name);
  }, [f?.path]); // eslint-disable-line react-hooks/exhaustive-deps
  const mode = over.mode ?? (manual ? "php" : f?.kind === "app" ? "app" : (f?.mode ?? ""));
  const app = mode === "app";
  const root = over.root ?? (f?.root || ".");
  const php = mode === "php" ? (over.php ?? (f?.php || (f?.need ? "" : preferred))) : "";
  const engine = mode === "php" ? db : "";
  const target = manual ? typed : f ? servedPath(f.dir, root) : "";
  const project = manual ? typed : (f?.path ?? "");
  const kindNote = f && t(`src.k.${f.kind}.d`, { root: f.root });
  const submit = () => {
    if (app) return onApp(project);
    const body: Record<string, unknown> = { name: d.name, target };
    if (php) body.php = php;
    if (apache) body.apache = true;
    if (mode === "php" && f?.kind === "wordpress") body.wordpress = true;
    if (f?.kind === "build" && root === f.root) body.build = true;
    void d.create("/api/sites", body, engine);
  };
  return (
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      <Form className="stack" onSubmit={submit}>
        {rows.length === 0 ? (
          <EmptyState kind="start" compact icon={FolderCheck} title={t("src.f.none.t")} desc={t("src.f.none.d")} />
        ) : (
          <Field label={t("src.f.pick")} hint={t("src.f.pickHint")} need={pick === ""} err={f && !f.usable ? t("src.f.bad") : ""} reply={manual ? "" : d.said.at("folder")}>
            {(id, dd, bad) => (
              <select id={id} aria-describedby={dd} aria-invalid={bad} value={pick} disabled={d.created} required onChange={(e) => choose(e.target.value)}>
                <option value="" disabled>{t("src.f.choose")}</option>
                {rows.map((r) => <option key={r.path} value={r.path}>{r.path} · {t(`src.k.${r.kind}`)}</option>)}
                <option value={MANUAL}>{t("src.f.manual")}</option>
              </select>
            )}
          </Field>
        )}
        {(q.data?.more ?? 0) > 0 && <p className="small muted">{t("src.f.more", { n: q.data!.more })}</p>}
        {manual && (
          <Field label={t("dev.site.folder")} hint={t("dev.site.pathHint")} need={!typed} err={unless(typed, /^~?\//, t("dev.site.pathBad"))} late={/^~$/.test(typed)} reply={d.said.at("folder")}>
            {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={typed} disabled={d.created} onChange={(e) => setTyped(e.target.value)} required placeholder={t("dev.site.folderPh")} />}
          </Field>
        )}
        {f?.usable && <p className="small">{kindNote}</p>}
        {(manual || f?.usable) && (
          <>
            {!app && <NameField d={d} long />}
            {!app && f && f.roots.length > 1 && (
              <Field label={t("src.f.root")} hint={t("src.f.rootHint")}>
                {(id, dd) => (
                  <select id={id} aria-describedby={dd} value={root} disabled={d.created} onChange={(e) => setOver({ ...over, root: e.target.value })}>
                    {f.roots.map((r) => <option key={r} value={r}>{r === "." ? t("src.f.rootSelf") : r}</option>)}
                  </select>
                )}
              </Field>
            )}
            <Field label={t("dev.site.kind")} need={mode === ""}>
              {(id, dd, bad) => (
                <select id={id} aria-describedby={dd} aria-invalid={bad} value={mode} disabled={d.created} required onChange={(e) => setOver({ ...over, mode: e.target.value })}>
                  {mode === "" && <option value="" disabled>{t("src.f.modePick")}</option>}
                  <option value="php">PHP</option>
                  <option value="statis">{t("src.new.static")}</option>
                  {(manual || MAYBE_APP.includes(f!.kind)) && <option value="app">{t("src.f.modeApp")}</option>}
                </select>
              )}
            </Field>
            {mode === "php" && f?.need && !php && <Alert tone="warn">{t("src.f.phpNeed", { need: f.need })} <a href="#/runtime">{t("ops.in.goRt")}</a></Alert>}
            {mode === "php" && !noPhp && (php || !f?.need) && <PhpField value={php} set={(v) => setOver({ ...over, php: v })} disabled={d.created} />}
            {mode !== "" && !app && <ApacheCheck on={apache} set={setApache} disabled={d.created} />}
            {mode === "php" && f?.kind !== "laravel" && <DbField d={d} value={db} set={setDb} />}
            {f?.kind === "laravel" && <p className="small muted">{t("src.f.laravelNext")}</p>}
            {mode === "php" && noPhp && <Alert tone="warn">{t("manage.site.noPhp")} <a href="#/runtime">{t("ops.in.goRt")}</a></Alert>}
          </>
        )}
        {app ? (
          <FormEnd>
            <button type="button" className="btn" onClick={d.close}>{t("common.cancel")}</button>
            <Send>{t("src.f.next")}</Send>
          </FormEnd>
        ) : (
          <Actions d={d} db={engine} lacks={[mode === "php" && !php && t("dev.site.lack.php")]} />
        )}
      </Form>
      {(q.data?.replaced.length ?? 0) > 0 && !d.created && <Kept rows={q.data!.replaced} reload={q.reload} onBack={choose} onPurge={(k) => onPurge(k, q.reload)} />}
    </State>
  );
}

/** `onApp`: what was cloned is an app, and its next step can start. `onFolder`: the code is there, but its site type has to be chosen. */
export function FromGit({ d, onDone, onApp, onFolder }: { d: Draft; onDone: Done; onApp: (folder: string) => void; onFolder: (folder: string) => void }) {
  const t = useT();
  const versions = usePhpVersions();
  const [url, setUrl] = useState("");
  const [branch, setBranch] = useState("");
  const [php, setPhp] = useState("");
  const [access, setAccess] = useState(false);
  const [busy, setBusy] = useState(false);
  const said = useReply<"name" | "url" | "branch">({
    name: SAID.name,
    url: ["err.sites.repository_address_credentials", "err.sites.repository_address_form", "lab.git.why_private", "lab.git.why_missing", "lab.git.why_dns"],
    branch: ["err.deploy.invalid_branch_name", "lab.git.why_branch"],
  });
  /** The code is in wwwroot but there is no site yet: the same clone cannot run again. */
  const [kept, setKept] = useState("");
  const autoName = useRef("");
  // The dialog may be closed while the clone runs (progress is in the job tray); after that the page must not move by itself.
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const u = parseGitUrl(url);
  const change = (raw: string) => {
    const v = raw.trim().replace(/^git clone\s+/, "");
    setUrl(v);
    setKept("");
    const p = parseGitUrl(v);
    if ("host" in p && (d.name === "" || d.name === autoName.current)) {
      autoName.current = siteNameFrom(p.path);
      d.setName(autoName.current);
    }
  };
  const submit = async () => {
    setBusy(true);
    said.clear();
    setKept("");
    try {
      const r = await post<{ job: number }>("/api/sites/git", { name: d.name, url, ...(branch ? { branch } : {}), ...(php ? { php } : {}) });
      const j = await finished(r.job, t("src.g.job", { name: d.name }));
      if (!alive.current) return;
      if (j.status === "ok") return onDone(d.name, "", "git");
      const next = j.status === "sebagian" ? nextFolder(j.output) : "";
      if (next) return onApp(next);
      if (j.status === "sebagian") setKept(jobFail(j.output));
      else said.fail(j.output, jobFail(j.output));
    } catch (x) {
      said.fail(x);
    }
    setBusy(false);
  };
  const ssh = u.kind === "ssh";
  return (
    <Form className="stack" onSubmit={submit}>
      <p className="small muted">{t("src.g.d")}</p>
      {/* A secret is said at once; an address that is not finished yet only when the field is left. */}
      <Field label={t("src.g.url")} hint={t("src.g.urlHint")} need={!url} err={u.kind === "secret" ? t("src.g.secret") : u.kind === "bad" ? t("src.g.bad") : ""} late={u.kind === "bad"} reply={said.at("url")}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={url} disabled={busy} onChange={(e) => change(e.target.value)} required placeholder="https://github.com/org/proyek.git" autoComplete="off" spellCheck={false} />}
      </Field>
      <NameField d={d} reply={said.at("name")} />
      <div className="grid2">
        <Field label={t("src.g.branch")} hint={t("src.g.branchHint")} err={unless(branch, /^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$/, t("manage.wh.branchBad"))} reply={said.at("branch")}>
          {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} className="mono" value={branch} disabled={busy} onChange={(e) => setBranch(e.target.value.trim())} maxLength={100} placeholder="main" autoComplete="off" spellCheck={false} />}
        </Field>
        <Field label={t("dev.site.phpVer")} hint={t("src.g.phpHint")}>
          {(id, dd) => (
            <select id={id} aria-describedby={dd} value={php} disabled={busy} onChange={(e) => setPhp(e.target.value)}>
              <option value="">{t("src.g.phpAuto")}</option>
              {versions.map((v) => <option key={v}>{v}</option>)}
              <option value="none">{t("src.g.phpNone")}</option>
            </select>
          )}
        </Field>
      </div>
      {ssh && !kept && <GitAccess host={u.host} path={u.path} site={d.name} onReady={setAccess} />}
      {kept ? <Alert tone="warn">{kept}</Alert> : said.rest && <Alert>{said.rest}</Alert>}
      {busy && <p className="small muted" role="status">{t("src.g.bg")}</p>}
      <FormEnd lacks={[ssh && !access && !kept && t("src.g.lack.access")]}>
        <button type="button" className="btn" onClick={d.close}>{busy || kept ? t("common.close") : t("common.cancel")}</button>
        {kept ? (
          <button type="button" className="btn btn-primary" onClick={() => onFolder(d.name)}>{t("src.g.toFolder")}</button>
        ) : (
          <Send busy={busy}>{t(busy ? "src.g.cloning" : "src.g.clone")}</Send>
        )}
      </FormEnd>
    </Form>
  );
}
