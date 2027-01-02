import { useState } from "react";
import { Cpu, Download, ExternalLink, Play, ShieldAlert, Store, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { isActive, trackJob, useTrackedJobs } from "../../jobs";
import { Alert, Card, Chip, EmptyState, Field, FieldGroup, FormEnd, Modal, Send, State, Tag, typedAgain, useLoad, usePoll } from "../../ui";
import { useT } from "../../i18n";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { useBusy } from "../manage/busy";
import { useNoteExpire } from "../ui/useExpire";
import { TabIcon } from "../../tabicons";
import { CatalogSources } from "./CatalogSources";
import { APP_FACETS } from "./appFacets";
import { appSearchText, defaultRef, installable, isInstalled, needsReview, ramLabel, removable, runningRam, openUrl, stateTone, type AppInfo, type AppInspect, type AppVersions } from "./appModel";
import { appDesc, appNotes, errMsg } from "../../serverText";

const PAGE_ROWS = 8;

/** Docker app catalog: a table with search, category tabs on one line, and pages (the same pattern as the Websites list). */
export function AppCatalog({ dockerRunning }: { dockerRunning: boolean }) {
  const t = useT();
  const list = usePoll(() => get<{ apps: AppInfo[] }>("/api/docker/apps"), 8000);
  const [inst, setInst] = useState<AppInfo | null>(null);
  const [rm, setRm] = useState<AppInfo | null>(null);
  const apps = list.data?.apps ?? [];
  const lv = useListView(apps, appSearchText, PAGE_ROWS, APP_FACETS);
  const ram = runningRam(apps);
  // An installation can run for minutes; the button of that row is locked while its job is active, so that it is not sent twice.
  const jobs = useTrackedJobs();
  const sending = useBusy();
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const working = (a: AppInfo) =>
    sending.has(a.id) ||
    jobs.some((j) => isActive(j.status) && (j.label.startsWith(t("dev.docker.app.installJob", { name: a.name, ref: "" })) || j.label === t("dev.docker.app.startJob", { name: a.name }) || j.label === t("dev.docker.app.removeJob", { name: a.name }) || j.label === t("dev.docker.app.removeDataJob", { name: a.name })));
  // The id of a catalog app equals its folder and its Compose project name (required by catalogsrc.py), so it is started through the existing Compose route.
  const start = (a: AppInfo) => sending.run(a.id, async () => {
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/docker/compose/${a.id}/up`, {});
      trackJob(r.job, t("dev.docker.app.startJob", { name: a.name }), (j) => {
        setNote(j.status === "ok" ? { tone: "ok", text: t("dev.docker.app.started", { name: a.name }) } : { tone: "bad", text: t("dev.docker.app.startFail", { name: a.name }) });
        void list.reload();
      });
    } catch (x) { setNote({ tone: "bad", text: errText(x) }); }
  });

  return (
    <State loading={list.loading && !list.data} error={list.error} stale={!!list.data} onRetry={list.reload} skeleton="rows">
      <div className="stack">
        {note && <Alert tone={note.tone}>{note.text}</Alert>}
        {apps.length === 0 ? <EmptyState kind="off" icon={Store} title={t("dev.docker.app.none")} desc={t("empty.catalog.d")} /> : (
          <Card>
            <FilterTabs lv={lv} label={t("dev.docker.app.filter")} />
            <ListSearch lv={lv} minItems={1} label={t("dev.docker.app.search")} hint={t("dev.docker.app.searchPh")} />
            {!dockerRunning && <p className="small muted">{t("dev.docker.off.apps")}</p>}
            {ram > 0 && <p className="small muted">{t("dev.docker.app.ramRunning", { ram: ramLabel(ram) })}</p>}
            {lv.view.rows.length === 0 ? <ListEmpty lv={lv} /> : (
              <div className="tbl-wrap">
                <table className="tbl app-table">
                  <thead>
                    <tr>
                      <th scope="col">{t("dev.docker.app.col.app")}</th>
                      <th scope="col">{t("apps.col.status")}</th>
                      <th scope="col" className="col-low">{t("dev.docker.app.col.cat")}</th>
                      <th scope="col" className="col-low">{t("dev.docker.app.col.ram")}</th>
                      <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {lv.view.rows.map((a) => (
                      <AppRow key={a.id} a={a} dockerRunning={dockerRunning} busy={working(a)} onInstall={() => setInst(a)} onStart={() => void start(a)} onRemove={() => setRm(a)} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager lv={lv} />
          </Card>
        )}
        <CatalogSources onChanged={list.reload} />
      </div>
      {inst && <InstallDialog app={inst} onClose={() => setInst(null)} onDone={list.reload} />}
      {rm && <RemoveDialog app={rm} onClose={() => setRm(null)} onDone={list.reload} />}
    </State>
  );
}

function AppRow({ a, dockerRunning, busy, onInstall, onStart, onRemove }: { a: AppInfo; dockerRunning: boolean; busy: boolean; onInstall: () => void; onStart: () => void; onRemove: () => void }) {
  const t = useT();
  const url = openUrl(a);
  const ram = ramLabel(a.ram_mb);
  // Docker is off: the button is still there but locked; the reason is written above the table.
  const locked = busy || !dockerRunning;
  return (
    <tr>
      <th scope="row">
        <span className="app-name"><TabIcon id={a.category} /> {a.name}</span>
        <span className="small muted app-desc">{appDesc(a)}</span>
        <span className="app-tags">
          <span className="only-low"><Tag>{t(`dev.docker.app.cat.${a.category}`)}</Tag></span>
          {ram && <span className="only-low"><Tag>{t("dev.docker.app.ram", { ram })}</Tag></span>}
          {a.ref && <Tag>{t("dev.docker.app.version", { ref: a.ref })}</Tag>}
          {needsReview(a) && <Chip tone="warn">{t("dev.docker.app.unverified", { source: a.source })}</Chip>}
        </span>
        {a.state === "removed" && <span className="small muted app-desc">{t("dev.docker.app.reinstallHint")}</span>}
        {a.state === "running" && a.notes && <span className="small muted app-desc">{appNotes(a)}</span>}
      </th>
      <td>
        <Chip tone={stateTone(a.state)}>{t(`dev.docker.app.state.${a.state}`)}</Chip>
        {isInstalled(a) && a.containers > 0 && <span className="small muted app-desc">{t("dev.docker.activeCtr", { up: a.running, total: a.containers })}</span>}
      </td>
      <td className="col-low">{t(`dev.docker.app.cat.${a.category}`)}</td>
      <td className="col-low mono">{ram || "-"}</td>
      <td className="cell-end">
        <div className="row">
          {installable(a, true) && (
            <button className="btn btn-sm" disabled={locked} onClick={onInstall}>
              <Download size={16} aria-hidden="true" /> {a.state === "removed" ? t("dev.docker.app.reinstall") : t("dev.docker.app.install")}
              <span className="sr"> {a.name}</span>
            </button>
          )}
          {a.state === "stopped" && (
            <button className="btn btn-sm" disabled={locked} onClick={onStart}>
              <Play size={16} aria-hidden="true" /> {t("dev.docker.run")}
              <span className="sr"> {a.name}</span>
            </button>
          )}
          {url && a.state === "running" && (
            <a className="btn btn-sm" href={url} target="_blank" rel="noreferrer">
              <ExternalLink size={16} aria-hidden="true" /> {t("dev.docker.app.open")}
              <span className="sr"> {a.name}</span>
            </a>
          )}
          {removable(a, true) && (
            <button className="btn btn-sm btn-danger-ghost" disabled={locked} onClick={onRemove}>
              <Trash2 size={16} aria-hidden="true" /> {a.state === "removed" ? t("dev.docker.app.wipeBtn") : t("dev.docker.app.remove")}
              <span className="sr"> {a.name}</span>
            </button>
          )}
        </div>
      </td>
    </tr>
  );
}

function Review({ app }: { app: AppInfo }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<AppInspect>(`/api/docker/apps/${app.id}/inspect`), [app.id]);
  return (
    <State loading={loading && !data} error={error} onRetry={reload} skeleton="cards">
      {data && (
        <div className="stack">
          <Alert tone="warn"><Cpu size={16} aria-hidden="true" /> {t("dev.docker.app.reviewWarn", { source: data.source })}</Alert>
          {(data.policy_errors ?? []).length > 0 && <Alert tone="bad">{(data.policy_errors ?? []).map(errMsg).join("; ")}</Alert>}
          <ul className="list">
            {data.services.map((s) => (
              <li key={s.name} className="list-row">
                <span className="stack">
                  <strong className="mono">{s.image}</strong>
                  <span className="small muted">{t("dev.docker.app.reviewPorts")}: {s.ports.length ? s.ports.join(", ") : "-"}</span>
                  <span className="small muted">{t("dev.docker.app.reviewVolumes")}: {s.volumes.length ? s.volumes.join(", ") : "-"}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="small muted">{t("dev.docker.app.reviewEnv")}: {data.env_names.length ? data.env_names.join(", ") : "-"}</p>
        </div>
      )}
    </State>
  );
}

function InstallDialog({ app, onClose, onDone }: { app: AppInfo; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<AppVersions>(`/api/docker/apps/${app.id}/versions`), [app.id]);
  const [picked, setPicked] = useState<string | null>(null);
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const refs = data?.refs ?? [];
  const pick = picked ?? defaultRef(refs);
  const security = app.id === "scopeweaver";

  const go = async () => {
    if (!pick) return;
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>(`/api/docker/apps/${app.id}/install`, { ref: pick, accept_unverified: needsReview(app) && accepted });
      trackJob(r.job, t("dev.docker.app.installJob", { name: app.name, ref: pick }), onDone);
      onClose();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };

  return (
    <Modal title={t("dev.docker.app.installTitle", { name: app.name })} onClose={onClose} wide>
      <State loading={loading && !data} error={error} onRetry={reload}>
        <div className="stack">
          {security && (
            <Alert tone="warn">
              <ShieldAlert size={16} aria-hidden="true" /> {t("dev.docker.app.authorized")}
            </Alert>
          )}
          {app.notes && <p className="small muted">{appNotes(app)}</p>}
          {needsReview(app) && <Review app={app} />}
          <div role="radiogroup" className="ver-list" tabIndex={0} aria-label={t("dev.docker.app.pickVersion")}>
            {refs.map((r) => {
              const id = `appver-${app.id}-${r.ref.replace(/[^A-Za-z0-9]/g, "_")}`;
              return (
                <label key={r.ref} htmlFor={id} className="list-row ver-row" style={{ cursor: "pointer" }}>
                  <span className="ver-pick">
                    <input id={id} type="radio" name={`appver-${app.id}`} checked={pick === r.ref} onChange={() => setPicked(r.ref)} />
                    <span className="mono">{r.ref}</span>
                  </span>
                  {r.kind === "branch" ? <Chip tone="warn">{t("dev.docker.app.refBranch")}</Chip> : r.ref === defaultRef(refs) ? <Chip tone="ok">{t("dev.docker.app.refLatest")}</Chip> : <Tag>{t("dev.docker.app.refRelease")}</Tag>}
                </label>
              );
            })}
          </div>
          {refs.length === 0 && <EmptyState kind="off" compact title={t("dev.docker.app.noVersions")} desc={t("empty.appver.d")} />}
          {needsReview(app) && (
            <label className="check" htmlFor={`accept-${app.id}`}>
              <input id={`accept-${app.id}`} type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
              {t("dev.docker.app.accept")}
            </label>
          )}
          <p className="small muted">{t(app.kind === "image" ? "dev.docker.app.installNoteImage" : "dev.docker.app.installNote")}</p>
          {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
          <FormEnd lacks={[!pick && t("dev.docker.app.lack.version"), needsReview(app) && !accepted && t("form.ack")]}>
            <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
            <Send busy={busy} onClick={go}>
              <Download size={18} aria-hidden="true" /> {busy ? t("dev.docker.app.starting") : t("dev.docker.app.installGo", { ref: pick ?? "" })}
            </Send>
          </FormEnd>
        </div>
      </State>
    </Modal>
  );
}

function RemoveDialog({ app, onClose, onDone }: { app: AppInfo; onClose: () => void; onDone: () => void }) {
  const t = useT();
  // Already removed with its data kept: only the data is left, so "Remove, keep data" would do nothing and is not offered.
  const leftover = app.state === "removed";
  const [wipe, setWipe] = useState(leftover);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const go = async () => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>(`/api/docker/apps/${app.id}/remove`, wipe ? { delete_data: true, confirm: typed } : {});
      trackJob(r.job, t(wipe ? "dev.docker.app.removeDataJob" : "dev.docker.app.removeJob", { name: app.name }), onDone);
      onClose();
    } catch (x) {
      setErr(errText(x));
      setBusy(false);
    }
  };

  return (
    <Modal title={t(leftover ? "dev.docker.app.wipeTitle" : "dev.docker.app.removeTitle", { name: app.name })} onClose={onClose}>
      <FieldGroup>
      <div className="stack">
        <p>{t(leftover ? "dev.docker.app.wipeBody" : "dev.docker.app.removeBody")}</p>
        {!leftover && (
          <label className="check" htmlFor={`wipe-${app.id}`}>
            <input id={`wipe-${app.id}`} type="checkbox" checked={wipe} onChange={(e) => setWipe(e.target.checked)} />
            {t("dev.docker.app.wipe")}
          </label>
        )}
        {wipe && (
          <>
            <Alert tone="bad">{t("dev.docker.app.wipeWarn")}</Alert>
            <Field label={t("confirm.type", { word: app.id })} {...typedAgain(typed, app.id)}>
              {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus className="mono" placeholder={app.id} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />}
            </Field>
          </>
        )}
        {err && <p className="alert alert-bad pre" role="alert">{err}</p>}
        <FormEnd ready={t(wipe ? "form.ready" : "dev.docker.app.keeps")}>
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send tone="danger" busy={busy} onClick={go}>
            <Trash2 size={18} aria-hidden="true" /> {leftover ? t("dev.docker.app.wipeBtn") : wipe ? t("dev.docker.app.removeAll") : t("dev.docker.app.removeKeep")}
          </Send>
        </FormEnd>
      </div>
      </FieldGroup>
    </Modal>
  );
}
