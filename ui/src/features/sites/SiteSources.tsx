import { useEffect, useRef, useState, type FormEvent } from "react";
import { FolderCheck } from "lucide-react";
import { errText, fmtTime, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { Alert, EmptyState, Field, State, useLoad } from "../../ui";
import { jobFail } from "../php/reason";
import { Fold } from "../ui/Fold";
import { nextFolder } from "./appCheck";
import { Actions, ApacheCheck, DbField, NameField, PhpField, type Done, type Draft } from "./siteFields";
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
  const submit = (e: FormEvent) => {
    e.preventDefault();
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
      <form className="stack" onSubmit={submit}>
        {rows.length === 0 ? (
          <EmptyState kind="start" compact icon={FolderCheck} title={t("src.f.none.t")} desc={t("src.f.none.d")} />
        ) : (
          <Field label={t("src.f.pick")} hint={t("src.f.pickHint")}>
            {(id, dd) => (
              <select id={id} aria-describedby={dd} value={pick} disabled={d.created} required onChange={(e) => choose(e.target.value)}>
                <option value="" disabled>{t("src.f.choose")}</option>
                {rows.map((r) => <option key={r.path} value={r.path}>{r.path} · {t(`src.k.${r.kind}`)}</option>)}
                <option value={MANUAL}>{t("src.f.manual")}</option>
              </select>
            )}
          </Field>
        )}
        {(q.data?.more ?? 0) > 0 && <p className="small muted">{t("src.f.more", { n: q.data!.more })}</p>}
        {manual && (
          <Field label={t("dev.site.folder")} hint={t("dev.site.pathHint")}>
            {(id, dd) => <input id={id} aria-describedby={dd} className="mono" value={typed} disabled={d.created} onChange={(e) => setTyped(e.target.value)} required placeholder={t("dev.site.folderPh")} />}
          </Field>
        )}
        {f && !f.usable && <Alert tone="warn">{t("src.f.bad")}</Alert>}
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
            <Field label={t("dev.site.kind")}>
              {(id) => (
                <select id={id} value={mode} disabled={d.created} required onChange={(e) => setOver({ ...over, mode: e.target.value })}>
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
          <div className="row-end">
            <button type="button" className="btn" onClick={d.close}>{t("common.cancel")}</button>
            <button className="btn btn-primary" disabled={!project || !(manual || f?.usable)}>{t("src.f.next")}</button>
          </div>
        ) : (
          <Actions d={d} db={engine} ready={target !== "" && mode !== "" && (mode !== "php" || php !== "") && (manual || !!f?.usable)} />
        )}
      </form>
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
  const [note, setNote] = useState<{ tone: "bad" | "warn"; text: string } | null>(null);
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
    setNote(null);
    const p = parseGitUrl(v);
    if ("host" in p && (d.name === "" || d.name === autoName.current)) {
      autoName.current = siteNameFrom(p.path);
      d.setName(autoName.current);
    }
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setNote(null);
    try {
      const r = await post<{ job: number }>("/api/sites/git", { name: d.name, url, ...(branch ? { branch } : {}), ...(php ? { php } : {}) });
      const j = await finished(r.job, t("src.g.job", { name: d.name }));
      if (!alive.current) return;
      if (j.status === "ok") return onDone(d.name, "", "git");
      const next = j.status === "sebagian" ? nextFolder(j.output) : "";
      if (next) return onApp(next);
      setNote({ tone: j.status === "sebagian" ? "warn" : "bad", text: jobFail(j.output) });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
    setBusy(false);
  };
  const ssh = u.kind === "ssh";
  const kept = note?.tone === "warn"; // the code is in wwwroot but there is no site yet: the same clone cannot run again
  return (
    <form className="stack" onSubmit={(e) => void submit(e)}>
      <p className="small muted">{t("src.g.d")}</p>
      <Field label={t("src.g.url")} hint={t("src.g.urlHint")}>
        {(id, dd) => <input id={id} aria-describedby={dd} aria-invalid={u.kind === "bad" || u.kind === "secret"} className="mono" value={url} disabled={busy} onChange={(e) => change(e.target.value)} required placeholder="https://github.com/org/proyek.git" autoComplete="off" spellCheck={false} />}
      </Field>
      {u.kind === "secret" && <Alert>{t("src.g.secret")}</Alert>}
      {u.kind === "bad" && <p className="small field-err">{t("src.g.bad")}</p>}
      <NameField d={d} />
      <div className="grid2">
        <Field label={t("src.g.branch")} hint={t("src.g.branchHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} className="mono" value={branch} disabled={busy} onChange={(e) => setBranch(e.target.value.trim())} pattern="[A-Za-z0-9][A-Za-z0-9._\/\-]{0,99}" title={t("manage.wh.branchBad")} maxLength={100} placeholder="main" autoComplete="off" spellCheck={false} />}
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
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      {busy && <p className="small muted" role="status">{t("src.g.bg")}</p>}
      <div className="row-end">
        <button type="button" className="btn" onClick={d.close}>{busy || kept ? t("common.close") : t("common.cancel")}</button>
        {kept ? (
          <button type="button" className="btn btn-primary" onClick={() => onFolder(d.name)}>{t("src.g.toFolder")}</button>
        ) : (
          <button className="btn btn-primary" disabled={busy || !d.name || !("host" in u) || (ssh && !access)}>{t(busy ? "src.g.cloning" : "src.g.clone")}</button>
        )}
      </div>
    </form>
  );
}
