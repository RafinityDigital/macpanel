import { useState } from "react";
import { Download, Globe, Pause, Play, Plus } from "lucide-react";
import { InstallModal } from "../../pages/Installer";
import { errText, get, post } from "../../api";
import { can, isOperator } from "../../role";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { Card, Chip, ConfirmDialog, EmptyState, PageHead, State, Tag, useLoad } from "../../ui";
import { copyState } from "./copies";
import { Site, MODE_LABEL, cert, health } from "./types";
import { SITE_FACETS } from "./facets";
import { AddSite } from "./AddSite";
import type { Done } from "./siteFields";
import { useT } from "../../i18n";
import { useBusy } from "../manage/busy";
import { PageNote } from "../manage/PageNote";
import { useNoteExpire } from "../ui/useExpire";

export function SiteList({ onMade }: { onMade?: Done } = {}) {
  const t = useT();
  const { data, error, loading, reload } = useLoad(() => get<{ sites: Site[] }>("/api/sites"));
  const [adding, setAdding] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [pause, setPause] = useState<Site | null>(null);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const busy = useBusy();
  const manages = can("deploy", "config", "env", "copies", "queue"); // otherwise there is only something to look at
  const sites = data?.sites ?? [];
  const mine = sites.filter((s) => !s.system && !s.copy);
  const lv = useListView(sites, (s) => `${s.host} ${s.name} ${s.mode} ${MODE_LABEL[s.mode] ?? ""} ${s.php ?? ""} ${s.target ?? ""} ${s.system ? "sistem system" : ""} ${s.enabled ? "aktif active" : "jeda paused"} ${s.copy ? `salinan copy ${s.copy.branch}` : ""}`, undefined, SITE_FACETS);

  const resume = (s: Site) => busy.run(s.name, async () => {
    setNote(null);
    try {
      await post(`/api/sites/${s.name}/enable`, {});
      setNote({ tone: "ok", text: t("dev.sl.resumed", { host: s.host }) });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    } finally {
      reload();
      setTimeout(reload, 1500); // nginx needs about 0.2-0.4 seconds to reload; check again after that
    }
  });

  return (
    <>
      <PageHead
        title={t("nav.websites")}
        desc={`${t(isOperator() ? "dev.sl.descRole" : "dev.sl.desc")} ${mine.length ? t("dev.sl.activeOf", { on: mine.filter((s) => s.enabled).length, n: mine.length }) : data ? t("dev.sl.noneOwn") : ""}`.trim()}
        action={isOperator() ? undefined :
          <>
            <button className="btn" onClick={() => setInstalling(true)}><Download size={18} aria-hidden="true" />{t("dev.sl.quick")}</button>
            <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus size={18} aria-hidden="true" />
            {t("dev.site.add")}
          </button>
          </>
        }
      />
      <PageNote note={note} onClose={() => setNote(null)} />
      <Card>
        <State
          loading={loading && !data}
          error={error}
          stale={!!data}
          empty={!!data && sites.length === 0}
          emptyState={isOperator() ? { kind: "off", icon: Globe, title: t("dev.sl.noneAssigned"), desc: t("dev.sl.noneAssignedD") } : { kind: "start", icon: Globe, title: t("empty.site.t"), desc: t("empty.site.d"), action: { label: t("dev.site.add"), icon: Plus, onClick: () => setAdding(true) } }}
          onRetry={reload}
        >
          {/* The panel's own site is always in the list, so "no sites yet" is counted from the sites of the user. */}
          {data && mine.length === 0 && !isOperator() && (
            <EmptyState kind="start" icon={Globe} title={t("empty.site.t")} desc={t("empty.site.d")} action={{ label: t("dev.site.add"), icon: Plus, onClick: () => setAdding(true) }} secondary={{ label: t("dev.sl.quick"), onClick: () => setInstalling(true) }} />
          )}
          {sites.length > 0 && (<>
          <FilterTabs lv={lv} label={t("dev.sl.filterKind")} />
          <ListSearch lv={lv} label={t("dev.sl.search")} hint={t("dev.sl.searchHint")} />
          {lv.filteredCount === 0 ? <ListEmpty lv={lv} /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack site-tbl">
              <thead>
                <tr>
                  <th scope="col">{t("dev.sl.col.site")}</th>
                  <th scope="col">{t("apps.col.status")}</th>
                  <th scope="col">{t("dev.sl.col.kind")}</th>
                  <th scope="col">PHP</th>
                  <th scope="col">{t("dev.sl.col.cert")}</th>
                  <th scope="col" className="col-low">{t("dev.sl.col.source")}</th>
                  <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((s) => {
                  const h = s.copy && s.enabled ? copyState(s.copy, t) : health(s);
                  return (
                    <tr key={`${s.name}:${s.enabled ? "on" : "off"}`} className={s.enabled ? "" : "row-off"}>
                      <th scope="row" className="site-cell">
                        <a className="row-link mono" href={`#/website/${s.name}`}>{s.host}</a>
                        {s.system && <> <Tag>{t("nav.system")}</Tag></>}
                        {s.copy && <> <Tag>{t("prv.tag")}</Tag><span className="small muted wrap-any copy-of">{t("prv.of", { branch: s.copy.branch, parent: s.copy.parent })}</span></>}
                      </th>
                      <td data-label={t("apps.col.status")}><span className="row"><Chip tone={h.tone}>{h.text}</Chip>{s.enabled && s.maint && <Chip tone="warn">{t("dev.site.maint")}</Chip>}</span></td>
                      <td data-label={t("dev.sl.col.kind")}>{MODE_LABEL[s.mode] ?? s.mode}</td>
                      <td className="mono" data-label="PHP">{s.php ?? "-"}</td>
                      <td data-label={t("dev.sl.col.cert")}>
                        {s.ssl_days == null ? <span className="muted">-</span> : <Chip tone={cert(s.ssl_days).tone}>{cert(s.ssl_days).text}</Chip>}
                      </td>
                      <td className="mono cell-trunc col-low" data-label={t("dev.sl.col.source")} title={s.target}>{s.mode === "proxy" ? `127.0.0.1:${s.target}` : s.target || "-"}</td>
                      <td className="cell-end">
                        <div className="row">
                          <a className="btn btn-sm" href={`#/website/${s.name}`}>{s.system || !manages ? t("dev.sl.view") : t("dev.rt.manage")}<span className="sr"> {s.host}</span></a>
                          {can("config") && !s.system && !s.copy && s.enabled && (
                            <button className="btn btn-sm" onClick={() => setPause(s)}>
                              <Pause size={16} aria-hidden="true" /> {t("dev.sl.pause")}<span className="sr"> {s.host}</span>
                            </button>
                          )}
                          {can("config") && !s.system && !s.enabled && (
                            <button className="btn btn-sm" aria-disabled={busy.has(s.name)} onClick={() => void resume(s)}>
                              <Play size={16} aria-hidden="true" /> {t("dev.sl.resume")}<span className="sr"> {s.host}</span>
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          )}
          <Pager lv={lv} />
          <p className="small muted">{t("dev.sl.note")}</p>
          </>)}
        </State>
      </Card>
      {installing && <InstallModal onClose={() => setInstalling(false)} onDone={(n) => { setInstalling(false); location.hash = `#/website/${n}`; }} />}
      {adding && <AddSite onInstall={() => { setAdding(false); setInstalling(true); }} onClose={() => setAdding(false)} onDone={(n, db = "", from) => { setAdding(false); onMade?.(n, db, from); location.hash = `#/website/${n}`; }} />}
      {pause && (
        <ConfirmDialog
          title={t("dev.sl.pauseTitle", { host: pause.host })}
          word={pause.name}
          verb={t("dev.sl.pauseVerb")}
          body={<p>{t("dev.sl.pauseBody")}</p>}
          onConfirm={async () => {
            await post(`/api/sites/${pause.name}/disable`, {});
            setNote({ tone: "ok", text: t("dev.sl.paused", { host: pause.host }) });
            reload();
            setTimeout(reload, 1500);
          }}
          onClose={() => setPause(null)}
        />
      )}
    </>
  );
}
