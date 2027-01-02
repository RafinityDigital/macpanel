import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ExternalLink, FolderX, Globe, Lock, Trash2 } from "lucide-react";
import { CloneModal } from "../../pages/Installer";
import { get } from "../../api";
import { can, isOperator, mayOpenTab } from "../../role";
import Deploy from "../../pages/Deploy";
import { Card, Modal, PageHead, State, TabPanel, Tabs, useLoad } from "../../ui";
import { RemoveSite } from "./RemoveSite";
import { Model, type SiteCopy } from "./types";
import { Branches } from "./Branches";
import { CopyPage } from "./CopyPage";
import { hostOf } from "./copies";
import { SettingsForm } from "./SettingsForm";
import { Ssl } from "./Ssl";
import { SiteSummary } from "./SiteSummary";
import { PublicAccess } from "./Public";
import { ConfigEditor } from "./ConfigEditor";
import { Logs } from "./Logs";
import { QueueTab } from "./QueueTab";
import { AuthUsers } from "./AuthUsers";
import { EnvEditor } from "./EnvEditor";
import { EmptyState } from "../ui/EmptyState";
import { Traffic } from "./Traffic";
import { Uptime } from "./Uptime";
import { SitePages } from "./SitePages";
import { PausedSite } from "./PausedSite";
import { useRefocus } from "../ui/useRefocus";
import { t, useT, currentTld } from "../../i18n";

export const tabs = () => [
  { id: "umum", label: t("dev.sd.tab.general") },
  { id: "domain", label: t("dev.sd.tab.domain") },
  { id: "akses", label: t("dev.sd.tab.access") },
  { id: "env", label: ".env" },
  { id: "trafik", label: t("dev.sd.tab.traffic") },
  { id: "deploy", label: "Deploy" },
  { id: "cabang", label: t("dev.sd.tab.branches") },
  { id: "rewrite", label: "Rewrite" },
  { id: "ssl", label: "SSL" },
  { id: "publik", label: t("pub.tab") },
  { id: "halaman", label: t("sp.tab") },
  { id: "config", label: t("dev.conf.title") },
  { id: "antrean", label: t("dev.sd.tab.queue") },
  { id: "log", label: t("apps.log") },
];

/** What there is to read about a site that is not served. The other tabs change something, and the server refuses that until the site is active. */
const PAUSED_TABS = ["umum", "trafik", "log"];
/** A test copy takes everything else from its parent; the server refuses to change it here (NotForCopy in internal/core/preview.go). */
const COPY_TABS = ["umum", "env", "trafik", "publik", "log"];

/** `start`: the tab to open first, for a site that was just made and has a next step elsewhere. */
export function SiteDetail({ name, notice, start = "umum" }: { name: string; notice?: ReactNode; start?: string }) {
  const t = useT();
  useRefocus();
  const [wanted, setTab] = useState(start);
  const settings = useLoad(() => get<{ kind: string; model: Model | null; system: boolean; paused?: boolean; laravel?: boolean; folder?: boolean; copy?: SiteCopy | null }>(`/api/sites/${name}/settings`), [name]);
  const [saves, setSaves] = useState(0);
  const [removing, setRemoving] = useState(false);
  const [cloning, setCloning] = useState(false);
  const host = `${name}.${currentTld()}`;
  const system = settings.data?.system ?? false;
  // The server error is already in the UI language here.
  const closed = settings.error === t("err.core.not_your_access"); // an address from somebody else, or a site that is no longer picked for this account
  const missing = closed || settings.error === t("err.common.site_not_found");
  // Until its settings are read it is unknown whether this is a system site, so the clone and delete buttons wait.
  const own = !system && (!!settings.data || !!settings.error);
  const noFolder = settings.data?.folder === false;
  const paused = settings.data?.paused === true;
  const copy = settings.data?.copy;
  const normal = !copy && (!!settings.data || !!settings.error); // a copy is not measured, so nothing is asked before this is known
  const shown = tabs().filter(({ id }) =>
    mayOpenTab(id) && (paused ? PAUSED_TABS.includes(id) : copy && !COPY_TABS.includes(id) ? false : ["publik", "deploy", "cabang", "halaman"].includes(id) ? !system : id === "env" ? !(system && noFolder) : id !== "antrean" || !!settings.data?.laravel));
  const tab = shown.some((x) => x.id === wanted) ? wanted : "umum"; // an address can name a tab that this site or this account does not have
  const form = can("config") && ["umum", "rewrite", "domain", "akses"].includes(tab);
  // Unsaved input is lost when the tab is left, so it asks first.
  const dirty = useRef(false);
  const onDirty = useCallback((d: boolean) => {
    dirty.current = d;
  }, []);
  const [leaving, setLeaving] = useState<string | null>(null);
  const open = (id: string) => {
    setTab(id);
    // The address follows, for a reload or a copied link. Replaced, not added: Back leaves the site, and never drops unsaved input on the way.
    history.replaceState(history.state, "", `#/website/${name}${id === "umum" ? "" : `/${id}`}`);
  };
  const go = (id: string) => {
    if (id === tab) return;
    if (dirty.current) setLeaving(id);
    else open(id);
  };
  const stay = () => {
    setLeaving(null);
    open(tab);
  };
  // A link to another tab of this same site (search, an alert): App still holds the address the page was opened with and may see no difference.
  const follow = useRef(go);
  follow.current = go;
  useEffect(() => {
    const on = () => {
      const [page, site, id] = location.hash.replace(/^#\/?/, "").split("/");
      if (page === "website" && site === name) follow.current(id || "umum");
    };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, [name]);
  const removeCard = (
    <Card title={t("dev.sd.rmSite")} className="danger-zone">
      <p className="muted small">{t("dev.sd.rmNote")}</p>
      <div>
        <button className="btn btn-danger btn-wrap wrap-any" onClick={() => setRemoving(true)}>
          <Trash2 size={18} aria-hidden="true" />
          {t("dev.sd.rmHost", { host })}
        </button>
      </div>
    </Card>
  );
  return (
    <>
      <PageHead
        title={host}
        desc={copy ? t("prv.one.desc", { parent: hostOf(copy.parent) }) : system ? t("dev.sd.systemDesc") : closed ? undefined : missing || paused ? t("dev.sd.missingDesc") : t(can("config") ? "dev.sd.desc" : "dev.sd.descView")}
        action={
          <>
            <a className="btn" href="#/website">{t("dev.sd.allSites")}</a>
            {own && !copy && !missing && !paused && !isOperator() && <button className="btn" onClick={() => setCloning(true)}>{t("dev.sd.clone")}</button>}
            {!missing && !paused && (
              <a className="btn" href={`https://${host}`} target="_blank" rel="noopener noreferrer">
                <ExternalLink size={18} aria-hidden="true" />
                {t("dev.sd.open")}<span className="sr"> {t("dev.sd.newTab")}</span>
              </a>
            )}
          </>
        }
      />
      {notice}
      {cloning && <CloneModal src={name} laravel={settings.data?.laravel} onClose={() => setCloning(false)} onDone={(n) => { setCloning(false); location.hash = `#/website/${n}`; }} />}
      {!missing && <Tabs tabs={shown} value={tab} onChange={go} label={t("dev.sd.sections")} />}
      {!missing && (
        <TabPanel id={tab}>
          {tab === "umum" && paused && <PausedSite name={name} host={host} onResumed={async () => { await settings.reload(); setSaves((n) => n + 1); }} />}
          {tab === "umum" && copy && can("copies") && <CopyPage name={name} parent={copy.parent} />}
          {tab === "umum" && normal && <SiteSummary name={name} saved={saves} />}
          {tab === "umum" && normal && <Uptime name={name} />}
          {tab === "umum" && (paused || copy || !form) ? null : form ? (
            <State loading={settings.loading && !settings.data} error={settings.error} stale={!!settings.data} onRetry={settings.reload}>
              {settings.data &&
                (settings.data.model ? (
                  <>
                    <SettingsForm key={tab} name={name} kind={settings.data.kind} initial={settings.data.model} system={system} section={tab} onSaved={() => { setSaves((n) => n + 1); void settings.reload(); }} onDirty={onDirty} />
                    {tab === "akses" && !system && <AuthUsers name={name} enabled={!!settings.data.model.auth} />}
                  </>
                ) : (
                  <Card><p>{t("dev.sd.customNote1")} <strong>{t("dev.conf.title")}</strong>{t("dev.sd.customNote2")}</p></Card>
                ))}
            </State>
          ) : tab === "trafik" ? (
            <Traffic name={name} />
          ) : tab === "env" ? (
            settings.loading && !settings.data ? (
              <State loading error="">{null}</State>
            ) : noFolder ? (
              <Card title={t("dev.env.title")}>
                <EmptyState kind="off" icon={FolderX} title={t("empty.env.t")} desc={t("empty.env.d")} />
              </Card>
            ) : (
              <EnvEditor name={name} onDirty={onDirty} />
            )
          ) : tab === "deploy" ? (
            <Deploy name={name} />
          ) : tab === "cabang" ? (
            <Branches name={name} host={host} />
          ) : tab === "ssl" ? (
            <Ssl name={name} />
          ) : tab === "publik" ? (
            <PublicAccess name={name} tabs={shown.map((x) => x.id)} />
          ) : tab === "halaman" ? (
            <SitePages name={name} host={host} onDirty={onDirty} />
          ) : tab === "antrean" ? (
            <QueueTab name={name} />
          ) : tab === "config" ? (
            <ConfigEditor name={name} system={system} onSaved={settings.reload} onDirty={onDirty} />
          ) : (
            <Logs name={name} />
          )}
        </TabPanel>
      )}
      {missing && (
        <Card>
          {closed
            ? <EmptyState kind="off" icon={Lock} title={t("dev.sd.closedTitle")} desc={t("dev.sd.closedBody")} action={{ label: t("dev.sd.allSites"), href: "#/website" }} />
            : <EmptyState kind="off" icon={Globe} title={t("dev.sd.goneTitle", { host })} desc={t("dev.sd.goneBody")} action={{ label: t("dev.sd.allSites"), href: "#/website" }} />}
        </Card>
      )}
      {own && !copy && !missing && tab === "umum" && !isOperator() && removeCard}
      {leaving && (
        <Modal title={t("dev.sd.unsaved")} onClose={stay}>
          <div className="stack">
            <p>{t("dev.sd.unsavedBody")}</p>
            <div className="row-end">
              <button className="btn" data-autofocus onClick={stay}>{t("dev.sd.stay")}</button>
              <button className="btn btn-danger" onClick={() => { dirty.current = false; open(leaving); setLeaving(null); }}>{t("dev.sd.discard")}</button>
            </div>
          </div>
        </Modal>
      )}
      {removing && <RemoveSite name={name} host={host} onClose={() => setRemoving(false)} onGone={() => { location.hash = "#/website"; }} />}
    </>
  );
}
