import { useEffect, useState } from "react";
import { Boxes, Download, Play, RotateCw, ScrollText, Square, Trash2 } from "lucide-react";
import { errText, get, post } from "../api";
import { serviceView, useServices, type ServiceInfo } from "../data";
import { trackJob } from "../jobs";
import { FacetBar } from "../features/list/ListTools";
import { applyFacet, countFacets, type Facet } from "../features/list/paging";
import { LogDialog } from "../features/logs/LogView";
import { splitLog } from "../features/logs/model";
import { useBusy, useJobActive } from "../features/manage/busy";
import { PageNote } from "../features/manage/PageNote";
import MenubarCard from "../features/menubar/MenubarCard";
import InstallDialog from "../features/setup/InstallDialog";
import { InstallButton } from "../features/setup/Missing";
import { PART_OF_SVC, useAfterInstall, type Part } from "../features/setup/model";
import { useNoteExpire } from "../features/ui/useExpire";
import { useT, type Key } from "../i18n";
import { svcDesc } from "../serverText";
import DockerDependents from "../features/docker/DockerDependents";
import { Alert, Card, Chip, ConfirmDialog, PageHead, State, searchEmpty } from "../ui";

/** What else stops or disappears when an optional app is removed (cli/labcli/services.py). Without this, users only find out once their sites do not open. */
const RM_EFFECT: Record<string, Key> = { httpd: "apps.rm.httpd", cloudflared: "apps.rm.cloudflared", docker: "apps.rm.docker", "9router": "apps.rm.9router" };

const ORDER = ["Web server", "PHP", "Database", "Cache dan antrean", "Monitoring", "Jaringan", "Alat pengembangan", "Sistem"];

const APP_FACETS: Facet<ServiceInfo>[] = [
  ...ORDER.map((g) => ({ id: g, label: `svc.group.${g}`, test: (s: ServiceInfo) => s.group === g })),
  { id: "_bermasalah", label: "apps.filter.down", test: (s: ServiceInfo) => s.installed && s.state !== "running" },
  { id: "_opsional", label: "apps.filter.optional", test: (s: ServiceInfo) => s.optional },
];

/** Sites or other apps are affected too while this service is off. */
const hasDependents = (s: ServiceInfo) => s.group === "Database" || s.id === "nginx" || s.group === "PHP";

/** Stop = stays off, also after the Mac restarts. Only Docker can come back up on its own, if its automatic start switch is on. */
const stopText = (t: ReturnType<typeof useT>, s: ServiceInfo) =>
  [hasDependents(s) && t("apps.confirm.stopDeps"), t(s.autostart ? "apps.confirm.staysAuto" : "apps.confirm.stays", { name: s.label })].filter(Boolean).join(" ");

/** `sub` = the service id from the address (#/aplikasi/nginx): its row is scrolled to the center and gets the focus. */
export default function Apps({ sub = "" }: { sub?: string }) {
  const t = useT();
  const { data, error, loading, reload } = useServices();
  const ready = !!data;
  useEffect(() => {
    if (!sub || !ready) return;
    const row = document.getElementById(`app-${sub}`);
    row?.scrollIntoView?.({ block: "center" });
    row?.focus({ preventScroll: true });
  }, [sub, ready]);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const busy = useBusy();
  const jobActive = useJobActive();
  const [confirm, setConfirm] = useState<{ s: ServiceInfo; act: "stop" | "restart" | "remove" } | null>(null);
  const [log, setLog] = useState<ServiceInfo | null>(null);
  const [part, setPart] = useState<Part | null>(null);
  useAfterInstall(() => void reload());

  const [facet, setFacet] = useState("all");
  const all = data?.services ?? [];
  const facets = countFacets(all, APP_FACETS);
  const active = facets.some((f) => f.id === facet) ? facet : "all";
  const services = applyFacet(all, APP_FACETS, active);
  const groups = ORDER.map((g) => ({ g, items: services.filter((s) => s.group === g) })).filter((x) => x.items.length);

  const start = (s: ServiceInfo) => busy.run(s.id, async () => {
    setNote(null);
    try {
      await post(`/api/services/${s.id}/start`, {});
      setNote({ tone: "ok", text: t("apps.started", { name: s.label }) });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
    await reload();
  });
  const install = (s: ServiceInfo) => busy.run(s.id, async () => {
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/apps/${s.id}/install`, {});
      trackJob(r.job, t("apps.job.install", { name: s.label }), () => void reload());
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  const bad = services.filter((s) => s.installed && !s.optional && s.state !== "running");

  return (
    <>
      <PageHead title={t("apps.title")} desc={t("apps.desc")} />
      <PageNote note={note} onClose={() => setNote(null)} />
      {part && <InstallDialog part={part} onClose={() => setPart(null)} onEnd={setNote} />}
      {bad.length > 0 && <Alert tone="warn">{t("apps.down", { names: bad.map((b) => b.label).join(", ") })}</Alert>}
      <FacetBar facets={facets.map((f) => ({ ...f, label: t(f.label as Key) }))} value={active} onChange={setFacet} label={t("apps.filter.label")} />
      <State loading={loading && !data} error={error} stale={!!data} empty={!!data && groups.length === 0} emptyState={active !== "all" ? searchEmpty(t, "", () => setFacet("all")) : { kind: "start", icon: Boxes, title: t("empty.apps.t"), desc: t("empty.apps.d") }} onRetry={reload}>
        {groups.map(({ g, items }) => (
          <Card key={g} title={t(`svc.group.${g}` as Key)}>
            <div className="tbl-wrap">
              <table className="tbl tbl-fixed svc-table svc-cols">
                <colgroup><col /><col style={{ width: "156px" }} /><col style={{ width: "92px" }} /><col style={{ width: "68px" }} /><col style={{ width: "420px" }} /></colgroup>
                <thead>
                  <tr>
                    <th scope="col">{t("apps.col.service")}</th>
                    <th scope="col">{t("apps.col.status")}</th>
                    <th scope="col">{t("apps.col.version")}</th>
                    <th scope="col">{t("apps.col.port")}</th>
                    <th scope="col"><span className="sr">{t("ops.col.actions")}</span></th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((s) => (
                    <tr key={s.id} id={`app-${s.id}`} tabIndex={s.id === sub ? -1 : undefined} className={s.installed ? "" : "row-off"}>
                      <th scope="row">
                        <span>{s.label}</span>
                        <span className="small muted" style={{ fontWeight: 400, display: "block" }}>{svcDesc(s.id, s.desc)}</span>
                      </th>
                      <td><Chip tone={serviceView(s).tone}>{serviceView(s).text}</Chip></td>
                      <td className="mono" data-label={t("apps.col.version")}>{s.version || "-"}</td>
                      <td className="mono" data-label={t("apps.col.port")}>{s.port ?? "-"}</td>
                      <td className="cell-end">
                        <div className="row">
                          {!s.installed && s.optional && (
                            <button className="btn btn-sm" disabled={busy.has(s.id) || jobActive(t("apps.job.install", { name: s.label }))} onClick={() => void install(s)}>
                              <Download size={16} aria-hidden="true" /> {t("apps.install")}<span className="sr"> {s.label}</span>
                            </button>
                          )}
                          {s.installed && s.ctl && s.state !== "running" && (
                            <button className="btn btn-sm" disabled={busy.has(s.id)} onClick={() => void start(s)}>
                              <Play size={16} aria-hidden="true" /> {busy.has(s.id) ? t("apps.starting") : t("apps.start")}<span className="sr"> {s.label}</span>
                            </button>
                          )}
                          {s.installed && s.ctl && s.state === "running" && (
                            <>
                              <button className="btn btn-sm" onClick={() => setConfirm({ s, act: "restart" })}>
                                <RotateCw size={16} aria-hidden="true" /> {t("apps.restart")}<span className="sr"> {s.label}</span>
                              </button>
                              <button className="btn btn-sm btn-danger-ghost" onClick={() => setConfirm({ s, act: "stop" })}>
                                <Square size={16} aria-hidden="true" /> {t("apps.stop")}<span className="sr"> {s.label}</span>
                              </button>
                            </>
                          )}
                          {s.installed && !s.ctl && <span className="small muted">{t("apps.external")}</span>}
                          {!s.installed && !s.optional && (s.id in PART_OF_SVC ? <InstallButton svc={s.id} label={s.label} onPick={setPart} /> : <span className="small muted">{t("apps.noInstall")}</span>)}
                          {s.installed && s.has_log && (
                            <button data-read className="btn btn-sm" onClick={() => setLog(s)}>
                              <ScrollText size={16} aria-hidden="true" /> {t("apps.log")}<span className="sr"> {s.label}</span>
                            </button>
                          )}
                          {s.installed && s.optional && (
                            <button className="btn btn-sm btn-danger-ghost" disabled={jobActive(t("apps.job.remove", { name: s.label }))} onClick={() => setConfirm({ s, act: "remove" })}>
                              <Trash2 size={16} aria-hidden="true" /> {t("apps.remove")}<span className="sr"> {s.label}</span>
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        ))}
        <p className="small muted">{t("apps.note")}</p>
      </State>
      <MenubarCard />

      {confirm && (
        <ConfirmDialog
          title={t(`apps.confirm.${confirm.act}` as Key, { name: confirm.s.label })}
          word={confirm.s.id}
          verb={confirm.act === "stop" ? t("apps.stop") : confirm.act === "restart" ? t("apps.restart") : t("apps.confirm.removeVerb")}
          body={
            <div className="stack">
            <p>
              {confirm.act === "remove"
                ? t("apps.confirm.removeBody")
                : confirm.act === "stop"
                  ? stopText(t, confirm.s)
                  : hasDependents(confirm.s)
                    ? t("apps.confirm.dependents")
                    : t("apps.confirm.brief")}{" "}
              {t("common.reauth")}
            </p>
            {confirm.s.id === "docker" && confirm.act !== "remove" && <DockerDependents />}
            {confirm.act === "remove" && RM_EFFECT[confirm.s.id] && <p>{t(RM_EFFECT[confirm.s.id])}</p>}
            </div>
          }
          onConfirm={async () => {
            if (confirm.act === "remove") {
              const r = await post<{ job: number }>(`/api/apps/${confirm.s.id}/remove`, { confirm: confirm.s.id });
              trackJob(r.job, t("apps.job.remove", { name: confirm.s.label }), () => void reload());
            } else {
              await post(`/api/services/${confirm.s.id}/${confirm.act}`, {});
              setNote({ tone: "ok", text: t(confirm.act === "stop" ? "apps.stopped" : "apps.restarted", { name: confirm.s.label }) });
              void reload();
            }
          }}
          onClose={() => setConfirm(null)}
        />
      )}
      {log && <LogDialog title={t("apps.logTitle", { name: log.label })} file={log.id} load={async (n) => splitLog((await get<{ log: string }>(`/api/services/${log.id}/logs?n=${n}`)).log)} onClose={() => setLog(null)} />}
    </>
  );
}
