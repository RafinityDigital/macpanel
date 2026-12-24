import { useState } from "react";
import { Play, RotateCw, Square, Trash2, Download, ScrollText, ArrowUp, ArrowDown, Container, FolderGit2, Layers } from "lucide-react";
import { errText, get, post } from "../api";
import type { GetUrl } from "../api.gen";
import { trackJob } from "../jobs";
import { useServices } from "../data";
import { FacetBar, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { useBusy, useJobActive } from "../features/manage/busy";
import { ctrState } from "../features/manage/text";
import type { Facet } from "../features/list/paging";
import { Autostart } from "../features/docker/Autostart";
import { DataLocation } from "../features/docker/DataLocation";
import { AppCatalog } from "../features/docker/AppCatalog";
import { dockerAgo, dockerStatus } from "../features/docker/when";
import { useNoteExpire } from "../features/ui/useExpire";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Modal, PageHead, State, TabPanel, Tabs, Tag, usePoll } from "../ui";
import { t, useT } from "../i18n";

interface Ctr { id: string; name: string; image: string; state: string; status: string; ports: string; project: string }
interface Img { id: string; repo: string; tag: string; size: string; created: string }
interface Proj { name: string; file: string }
interface St { installed: boolean; running: boolean; version: string; containers: number; running_containers: number; images: number }
interface Ov { status: St; containers: Ctr[]; images: Img[]; projects: Proj[] }
interface Stat { name: string; cpu: string; mem: string; memp: string }

const stateTone = (s: string) => (s === "running" ? "ok" : s === "exited" || s === "created" ? "mute" : "warn") as "ok" | "mute" | "warn";

const ctrFacets = (): Facet<Ctr>[] => [
  { id: "running", label: t("svc.state.running"), test: (c) => c.state === "running" },
  { id: "stopped", label: t("svc.state.stopped"), test: (c) => c.state !== "running" },
];

export default function Docker({ goto }: { goto?: (id: string) => void }) {
  const t = useT();
  const ov = usePoll(() => get<Ov>("/api/docker"), 6000);
  const svc = useServices();
  const auto = svc.data?.services.find((s) => s.id === "docker")?.autostart ?? null;
  const [autoBusy, setAutoBusy] = useState(false);
  const [tab, setTab] = useState("apps");
  // docker stats butuh ~2 detik per panggilan: hanya diminta saat tab Container terbuka, tiap 30 detik.
  const wantStats = !!ov.data?.status.running && tab === "container";
  const stats = usePoll(() => (wantStats ? get<{ stats: Stat[] }>("/api/docker/stats") : Promise.resolve({ stats: [] })), 30000, [wantStats]);
  const ctrs = useListView(ov.data?.containers ?? [], (c) => `${c.name} ${c.image} ${c.project}`, undefined, ctrFacets());
  const imgs = useListView(ov.data?.images ?? [], (i) => `${i.repo}:${i.tag}`);
  const projs = useListView(ov.data?.projects ?? [], (p) => p.name);
  const busy = useBusy();
  const jobActive = useJobActive();
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [logOf, setLogOf] = useState<{ title: string; url: GetUrl } | null>(null);
  const [rm, setRm] = useState<{ kind: "ctr" | "img"; ref: string } | null>(null);
  const [pull, setPull] = useState(false);
  const st = ov.data?.status;
  const statMap = new Map((stats.data?.stats ?? []).map((s) => [s.name, s]));

  const act = (c: Ctr, a: "start" | "stop" | "restart") => busy.run(c.name, async () => {
    setNote(null);
    try {
      await post(`/api/docker/containers/${encodeURIComponent(c.name)}/${a}`, {});
      setNote({ tone: "ok", text: t(`manage.dk.ok.${a}`, { name: c.name }) });
      await ov.reload();
    } catch (x) { setNote({ tone: "bad", text: errText(x) }); }
  });
  const setAuto = async (enabled: boolean) => {
    setNote(null);
    setAutoBusy(true);
    try {
      await post("/api/services/docker/autostart", { enabled });
      setNote({ tone: "ok", text: t(enabled ? "dev.docker.auto.setOn" : "dev.docker.auto.setOff") });
      svc.reload();
    } catch (x) { setNote({ tone: "bad", text: errText(x) }); }
    setAutoBusy(false);
  };
  // Nyalakan/matikan VM Colima sebagai job di latar: boot bisa 1 sampai 5 menit, jadi tidak terikat batas request.
  const [sent, setPower] = useState<"start" | "stop" | null>(null);
  const power = sent ?? (jobActive(t("dev.docker.start")) ? "start" : jobActive(t("dev.docker.stop")) ? "stop" : null);
  const [askStop, setAskStop] = useState(false);
  const starting = power === "start";
  const runPower = async (action: "start" | "stop") => {
    setNote(null);
    setPower(action);
    try {
      const r = await post<{ job: number }>("/api/docker/power", { action });
      trackJob(r.job, t(action === "start" ? "dev.docker.start" : "dev.docker.stop"), (j) => {
        setPower(null);
        setNote(j.status === "ok" ? { tone: "ok", text: t(action === "start" ? "dev.docker.started" : "dev.docker.stopped") } : { tone: "bad", text: t("dev.docker.powerFail") });
        ov.reload();
      });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
      setPower(null);
    }
  };
  const startDocker = () => runPower("start");
  const compose = (p: Proj, a: "up" | "down") => busy.run(`compose ${p.name}`, async () => {
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/docker/compose/${p.name}/${a}`, {});
      trackJob(r.job, t("dev.docker.composeJob", { a, name: p.name }), ov.reload);
    } catch (x) { setNote({ tone: "bad", text: errText(x) }); }
  });
  const projBusy = (p: Proj) => busy.has(`compose ${p.name}`) || ["up", "down"].some((a) => jobActive(t("dev.docker.composeJob", { a, name: p.name })));
  const prune = () => busy.run("prune", async () => {
    setNote(null);
    try {
      await post("/api/docker/images/prune", {});
      setNote({ tone: "ok", text: t("dev.docker.pruned") });
      await ov.reload();
    } catch (x) { setNote({ tone: "bad", text: errText(x) }); }
  });

  return (
    <>
      <PageHead title="Docker" desc={t("dev.docker.desc")} />
      <State loading={ov.loading && !ov.data} error={ov.error} stale={!!ov.data} onRetry={ov.reload}>
        {st && !st.installed && (
          <EmptyState kind="off" icon={Container} title={t("dev.docker.notInstalled")} desc={t("dev.docker.colima")} action={{ label: t("dev.docker.openAppsInstall"), onClick: () => goto?.("aplikasi"), primary: true }} />
        )}
        {st?.installed && ov.data && (
          <>
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {!st.running && (
              <EmptyState
                kind="off"
                icon={Container}
                title={t("dev.docker.notRunning")}
                desc={t("dev.docker.startHint")}
                action={{ label: starting ? t("dev.docker.starting") : t("dev.docker.start"), icon: Play, onClick: startDocker, disabled: starting, primary: true }}
                secondary={{ label: t("dev.docker.openApps"), onClick: () => goto?.("aplikasi"), disabled: starting }}
              />
            )}
            {st.running && (
              <div className="docker-bar">
                <div className="docker-chips">
                  <Chip tone="ok">{t("dev.docker.runningVer", { version: st.version })}</Chip>
                  <Tag>{t("dev.docker.activeCtr", { up: st.running_containers, total: st.containers })}</Tag>
                  <Tag>{t("dev.docker.imgCount", { n: st.images })}</Tag>
                </div>
                <button className="btn" disabled={power !== null} onClick={() => setAskStop(true)}>
                  <Square size={14} aria-hidden="true" /> {power === "stop" ? t("dev.docker.stopping") : t("dev.docker.stop")}
                </button>
              </div>
            )}
            {askStop && (
              <Modal title={t("dev.docker.stopTitle")} onClose={() => setAskStop(false)}>
                <div className="stack">
                  <p>{st.running_containers > 0 ? t("dev.docker.stopBody", { n: st.running_containers }) : t("dev.docker.stopBodyNone")}</p>
                  {ov.data.containers.filter((c) => c.state === "running").length > 0 && (
                    <ul className="small mono stop-list">
                      {ov.data.containers.filter((c) => c.state === "running").map((c) => <li key={c.id}>{c.name}</li>)}
                    </ul>
                  )}
                  <p className="small muted">{t("dev.docker.stopNote")}</p>
                  <div className="row-end">
                    <button className="btn" onClick={() => setAskStop(false)}>{t("common.cancel")}</button>
                    <button className="btn btn-danger" onClick={() => { setAskStop(false); void runPower("stop"); }}>{t("dev.docker.stop")}</button>
                  </div>
                </div>
              </Modal>
            )}
            <Tabs label={t("dev.docker.sections")} value={tab} onChange={setTab} tabs={[{ id: "apps", label: t("dev.docker.tab.apps") }, { id: "container", label: t("dev.docker.tab.ctr") }, { id: "compose", label: t("dev.docker.tab.compose") }, { id: "image", label: t("dev.docker.tab.img") }]} />
            <TabPanel id={tab}>
            {tab === "apps" && <AppCatalog dockerRunning={st.running} />}
            {/* Docker mati: tabnya tetap ada dan menjelaskan kenapa kosong, bukan daftar kosong yang tampak seperti "belum ada". */}
            {!st.running && tab !== "apps" && (
              <Card>
                <EmptyState kind="off" compact icon={tab === "compose" ? FolderGit2 : tab === "image" ? Layers : Container} title={t("dev.docker.off.t")} desc={t(`dev.docker.off.${tab}`)} action={{ label: t("dev.docker.recheck"), icon: RotateCw, onClick: () => void ov.reload() }} />
              </Card>
            )}
            {st.running && tab === "container" && (
              <Card>
                <FacetBar label={t("dev.docker.filterStatus")} value={ctrs.facet} onChange={ctrs.setFacet} facets={ctrs.facets} />
                <ListSearch lv={ctrs} label={t("manage.dk.searchCtr")} hint={t("manage.dk.searchCtrHint")} />
                {ov.data.containers.length === 0 ? (
                  <EmptyState kind="start" icon={Container} title={t("empty.docker.ctr.t")} desc={t("empty.docker.ctr.d")} action={{ label: t("dev.docker.tab.compose"), onClick: () => setTab("compose") }} />
                ) : ctrs.filteredCount === 0 ? (
                  <ListEmpty lv={ctrs} />
                ) : (
                  <div className="tbl-wrap">
                    <table className="tbl tbl-fixed svc-table docker-table">
                      <colgroup><col style={{ width: "30%" }} /><col style={{ width: "176px" }} /><col style={{ width: "26%" }} /><col /></colgroup>
                      <thead>
                        <tr>
                          <th scope="col">{t("dev.docker.col.container")}</th>
                          <th scope="col">{t("apps.col.status")}</th>
                          <th scope="col">{t("apps.col.port")}</th>
                          <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                        </tr>
                      </thead>
                      <tbody>
                        {ctrs.view.rows.map((c) => {
                          const s = statMap.get(c.name);
                          return (
                            <tr key={c.id}>
                              <th scope="row">
                                <span className="mono ctr-name">{c.name}</span>
                                <span className="mono small muted ctr-sub">{c.image}</span>
                                {c.project && <span className="small muted ctr-sub" style={{ fontWeight: 400 }}>{t("dev.docker.project", { name: c.project })}</span>}
                              </th>
                              <td>
                                <Chip tone={stateTone(c.state)}>{ctrState(c.state)}</Chip>
                                <span className="small muted ctr-sub" style={{ fontWeight: 400 }}>{dockerStatus(c.status)}</span>
                                {s && <span className="mono small ctr-sub">{s.cpu} · {s.mem.split(" / ")[0]}</span>}
                              </td>
                              <td className="mono small" data-label={t("apps.col.port")}>
                                {c.ports ? c.ports.split(", ").map((p) => <span key={p} className="port-line">{p}</span>) : "-"}
                              </td>
                              <td className="cell-end">
                                <div className="docker-actions">
                                  {c.state === "running" ? (
                                    <button className="btn btn-sm" disabled={busy.has(c.name)} onClick={() => void act(c, "stop")}><Square size={16} aria-hidden="true" /> {t("apps.stop")}<span className="sr"> {c.name}</span></button>
                                  ) : (
                                    <button className="btn btn-sm" disabled={busy.has(c.name)} onClick={() => void act(c, "start")}><Play size={16} aria-hidden="true" /> {t("dev.docker.run")}<span className="sr"> {c.name}</span></button>
                                  )}
                                  <button className="btn btn-sm" disabled={busy.has(c.name)} onClick={() => void act(c, "restart")}><RotateCw size={16} aria-hidden="true" /> {t("apps.restart")}<span className="sr"> {c.name}</span></button>
                                  <button className="btn btn-sm" onClick={() => setLogOf({ title: t("apps.logTitle", { name: c.name }), url: `/api/docker/containers/${encodeURIComponent(c.name)}/logs?n=200` })}><ScrollText size={16} aria-hidden="true" /> {t("apps.log")}<span className="sr"> {c.name}</span></button>
                                  <button className="btn btn-sm btn-danger-ghost" disabled={busy.has(c.name)} onClick={() => setRm({ kind: "ctr", ref: c.name })}><Trash2 size={16} aria-hidden="true" /> {t("apps.remove")}<span className="sr"> {c.name}</span></button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                <Pager lv={ctrs} />
              </Card>
            )}
            {st.running && tab === "compose" && (
              <Card>
                <p className="muted small">{t("dev.docker.composeNote1")} <span className="mono">compose.yaml</span> {t("dev.docker.composeOr")} <span className="mono">docker-compose.yml</span> {t("dev.docker.composeNote2")}</p>
                <ListSearch lv={projs} label={t("manage.dk.searchProj")} hint={t("list.hint")} />
                {ov.data.projects.length === 0 ? <EmptyState kind="start" compact icon={FolderGit2} title={t("empty.docker.proj.t")} desc={t("empty.docker.proj.d")} /> : projs.filteredCount === 0 ? <ListEmpty lv={projs} /> : (
                  <div className="tbl-wrap">
                    <table className="tbl tbl-fixed svc-table">
                      <colgroup><col style={{ width: "28%" }} /><col style={{ width: "22%" }} /><col style={{ width: "180px" }} /><col style={{ width: "1%" }} /></colgroup>
                      <thead>
                        <tr>
                          <th scope="col">{t("dev.docker.col.project")}</th>
                          <th scope="col">{t("dev.docker.col.file")}</th>
                          <th scope="col">{t("dev.docker.tab.ctr")}</th>
                          <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                        </tr>
                      </thead>
                      <tbody>
                        {projs.view.rows.map((p) => {
                          const cs = ov.data!.containers.filter((c) => c.project === p.name);
                          const up = cs.filter((c) => c.state === "running").length;
                          return (
                            <tr key={p.name}>
                              <th scope="row"><span className="mono">{p.name}</span></th>
                              <td className="mono small" data-label={t("dev.docker.col.file")}>{p.file}</td>
                              <td>{cs.length ? <Chip tone={up === cs.length ? "ok" : "warn"}>{t("dev.docker.activeCtr", { up, total: cs.length })}</Chip> : <Chip tone="mute">{t("dev.docker.notStarted")}</Chip>}</td>
                              <td className="cell-end">
                                <div className="row">
                                  <button className="btn btn-sm" disabled={projBusy(p)} onClick={() => void compose(p, "up")}><ArrowUp size={16} aria-hidden="true" /> {t("dev.docker.run")}<span className="sr"> {p.name}</span></button>
                                  <button className="btn btn-sm" disabled={projBusy(p)} onClick={() => void compose(p, "down")}><ArrowDown size={16} aria-hidden="true" /> {t("apps.stop")}<span className="sr"> {p.name}</span></button>
                                  <button className="btn btn-sm" onClick={() => setLogOf({ title: t("dev.docker.projLog", { name: p.name }), url: `/api/docker/compose/${p.name}/logs?n=200` })}><ScrollText size={16} aria-hidden="true" /> {t("apps.log")}<span className="sr"> {p.name}</span></button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                <Pager lv={projs} />
              </Card>
            )}
            {st.running && tab === "image" && (
              <Card title={t("dev.docker.tab.img")} action={<div className="row-end"><button className="btn" disabled={busy.has("prune")} onClick={() => void prune()}>{t("dev.docker.prune")}</button><button className="btn btn-primary" onClick={() => setPull(true)}><Download size={16} aria-hidden /> {t("dev.docker.pull")}</button></div>}>
                <ListSearch lv={imgs} label={t("manage.dk.searchImg")} hint={t("manage.dk.searchImgHint")} />
                {ov.data.images.length === 0 ? <EmptyState kind="start" icon={Layers} title={t("empty.docker.img.t")} desc={t("empty.docker.img.d")} action={{ label: t("dev.docker.pull"), icon: Download, onClick: () => setPull(true) }} /> : imgs.filteredCount === 0 ? <ListEmpty lv={imgs} /> : (
                  <div className="tbl-wrap">
                    <table className="tbl tbl-fixed svc-table">
                      <colgroup><col style={{ width: "32%" }} /><col style={{ width: "18%" }} /><col style={{ width: "110px" }} /><col /><col style={{ width: "1%" }} /></colgroup>
                      <thead>
                        <tr>
                          <th scope="col">{t("dev.docker.tab.img")}</th>
                          <th scope="col">Tag</th>
                          <th scope="col">{t("dev.docker.col.size")}</th>
                          <th scope="col">{t("dev.docker.col.created")}</th>
                          <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                        </tr>
                      </thead>
                      <tbody>
                        {imgs.view.rows.map((i) => {
                          // Image tanpa tag hanya bisa disebut lewat ID-nya: itulah yang tampil dan yang diketik ulang saat menghapus.
                          const named = !!i.tag && i.tag !== "<none>";
                          const ref = named ? `${i.repo}:${i.tag}` : i.id;
                          return (
                          <tr key={i.id + i.tag}>
                            <th scope="row">{i.repo === "<none>" ? <span className="muted">{t("dev.docker.imgUnnamed")}</span> : <span className="mono">{i.repo}</span>}</th>
                            <td className="mono small" data-label="Tag">{named ? i.tag : i.id}</td>
                            <td data-label={t("dev.docker.col.size")}>{i.size}</td>
                            <td className="muted small" data-label={t("dev.docker.col.created")}>{dockerAgo(i.created)}</td>
                            <td className="cell-end">
                              <button className="btn btn-sm btn-danger-ghost" onClick={() => setRm({ kind: "img", ref })}><Trash2 size={16} aria-hidden="true" /> {t("apps.remove")}<span className="sr"> {ref}</span></button>
                            </td>
                          </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                <Pager lv={imgs} />
              </Card>
            )}
            </TabPanel>
          </>
        )}
        {/* Pengaturan Docker di bawah: status dan isi (container, aplikasi) lebih sering dipakai */}
        {st?.installed && <Autostart on={auto} busy={autoBusy} onChange={setAuto} />}
        {st?.installed && <DataLocation />}
      </State>
      {logOf && <LogDialog title={logOf.title} url={logOf.url} onClose={() => setLogOf(null)} />}
      {pull && <PullDialog onClose={() => setPull(false)} onDone={ov.reload} />}
      {rm && (
        <ConfirmDialog
          title={t(rm.kind === "ctr" ? "dev.docker.rmCtrTitle" : "dev.docker.rmImgTitle", { name: rm.ref })}
          body={<p>{t(rm.kind === "ctr" ? "dev.docker.rmCtrBody" : "dev.docker.rmImgBody")}</p>}
          word={rm.ref}
          verb={t("apps.remove")}
          onClose={() => setRm(null)}
          onConfirm={async () => {
            if (rm.kind === "ctr") await post(`/api/docker/containers/${encodeURIComponent(rm.ref)}/remove`, { confirm: rm.ref });
            else await post("/api/docker/images/remove", { ref: rm.ref, confirm: rm.ref });
            setNote({ tone: "ok", text: t("manage.dk.removed", { name: rm.ref }) });
            setRm(null);
            ov.reload();
          }}
        />
      )}
    </>
  );
}

function LogDialog({ title, url, onClose }: { title: string; url: GetUrl; onClose: () => void }) {
  const t = useT();
  const { data, error, loading, reload } = usePoll(() => get<{ log: string }>(url), 5000);
  return (
    <Modal title={title} onClose={onClose} wide>
      <State loading={loading && !data} error={error} stale={!!data} empty={!!data && !data.log.trim()} emptyState={{ kind: "start", compact: true, icon: ScrollText, title: t("empty.log.t"), desc: t("empty.log.d") }} onRetry={reload}>
        <pre className="logbox mono">{data?.log}</pre>
      </State>
      <div className="row-end"><button className="btn" onClick={onClose}>{t("common.close")}</button></div>
    </Modal>
  );
}

// Sama dengan dockerRefRE di internal/docker: nama huruf kecil, tag boleh huruf besar (mis. minio/minio:RELEASE.2025-01-01T00-00-00Z).
const IMAGE_REF = "[a-z0-9][a-z0-9._\\/\\-]{0,200}(:[0-9]{1,5}\\/[a-z0-9._\\/\\-]{1,200})?(:[A-Za-z0-9_][A-Za-z0-9_.\\-]{0,127})?(@sha256:[a-f0-9]{64})?";

function PullDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const t = useT();
  const [ref, setRef] = useState("");
  const [err, setErr] = useState("");
  const [sending, setSending] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setSending(true);
    try {
      const r = await post<{ job: number }>("/api/docker/images/pull", { ref });
      trackJob(r.job, t("dev.docker.pullJob", { ref }), onDone);
      onClose();
    } catch (x) {
      setErr(errText(x));
      setSending(false);
    }
  };
  return (
    <Modal title={t("dev.docker.pull")} onClose={onClose}>
      <form className="stack" onSubmit={submit}>
        {err && <Alert>{err}</Alert>}
        <Field label={t("dev.docker.imgName")} hint={t("dev.docker.imgHint")}>
          {(id, dd) => <input id={id} aria-describedby={dd} className="mono" placeholder="nginx:1.27" required maxLength={200} pattern={IMAGE_REF} title={t("dev.docker.imgPattern")} value={ref} onChange={(e) => setRef(e.target.value.trim())} data-autofocus />}
        </Field>
        <div className="row-end">
          <button type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <button className="btn btn-primary" disabled={sending}>{t("dev.docker.pullBtn")}</button>
        </div>
      </form>
    </Modal>
  );
}
