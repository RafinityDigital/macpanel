import { useEffect, useState } from "react";
import { Download, Package, Play, Settings2, Trash2 } from "lucide-react";
import { errText, get, post } from "../api";
import { trackJob } from "../jobs";
import { Alert, Card, Chip, ConfirmDialog, Modal, PageHead, State, useLoad } from "../ui";
import PhpManage from "./PhpManage";
import { PhpVersions, type PhpDefault } from "../features/php/PhpVersions";
import { useNoteExpire } from "../features/ui/useExpire";
import { useLanding } from "../features/ui/useLanding";
import { useBusy, useJobActive } from "../features/manage/busy";
import InstallDialog from "../features/setup/InstallDialog";
import { MissingPart } from "../features/setup/Missing";
import { useAfterInstall } from "../features/setup/model";
import { useT } from "../i18n";

interface PHP {
  version: string;
  installed: boolean;
  full?: string;
  fpm: boolean;
}
interface RT {
  tool: string;
  version: string;
  default: boolean;
  pruned: boolean;
}

const TOOLS = [
  { id: "node", label: "Node.js", sample: "24" },
  { id: "go", label: "Go", sample: "1.27" },
  { id: "python", label: "Python", sample: "3.13" },
  { id: "pnpm", label: "pnpm", sample: "12" },
];

export default function Runtimes({ sub = "" }: { sub?: string }) {
  const t = useT();
  useLanding(sub, sub === "composer" || sub === "mise"); // links from the "Start here" card
  const php = useLoad(() => get<{ php: PHP[] }>("/api/php"));
  const rt = useLoad(() => get<{ runtimes: RT[]; missing?: boolean }>("/api/runtime"));
  const [addMise, setAddMise] = useState(false);
  useAfterInstall(() => void rt.reload());
  // FPM needs a few seconds to come up after an install; check again until it is active, so that no stale "off" is shown.
  const fpmDown = !!php.data?.php.some((p) => p.installed && !p.fpm);
  useEffect(() => {
    if (!fpmDown) return;
    const iv = setInterval(php.reload, 4000);
    return () => clearInterval(iv);
  }, [fpmDown, php.reload]);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [rmPhp, setRmPhp] = useState<string | null>(null);
  const [manage, setManage] = useState<string | null>(null);
  const comp = useLoad(() => get<{ installed: boolean; version: string; php: string; outdated: boolean; latest: string }>("/api/composer"));
  const [rmRt, setRmRt] = useState<RT | null>(null);
  const [ver, setVer] = useState<Record<string, string>>({});

  const busy = useBusy();
  const jobActive = useJobActive();
  const [phpRev, setPhpRev] = useState(0);
  const phpDef = useLoad(() => get<PhpDefault>("/api/php/default"), [phpRev]);
  const phpSites = (phpDef.data?.sites ?? []).filter((s) => s.version === rmPhp).map((s) => s.site);
  const phpChanged = () => {
    void php.reload();
    setPhpRev((n) => n + 1);
  };

  const installPhp = (v: string) => busy.run(`php ${v}`, async () => {
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/php/${v}/install`, {});
      trackJob(r.job, t("dev.rt.installPhp", { v }), phpChanged);
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  const composerAct = (a: "install" | "update") => busy.run("composer", async () => {
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/composer/${a}`, {});
      trackJob(r.job, a === "install" ? t("dev.rt.composerInstall") : t("dev.rt.composerUpdate"), comp.reload);
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  // FPM can be off because it was stopped on the Apps page or failed to start; it can simply be started from the row of its version.
  const startFpm = (v: string) => busy.run(`fpm ${v}`, async () => {
    setNote(null);
    try {
      await post(`/api/services/php-${v}/start`, {});
      setNote({ tone: "ok", text: t("dev.rt.fpmStarted", { v }) });
      await php.reload();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  const compBusy = busy.has("composer") || jobActive(t("dev.rt.composerInstall")) || jobActive(t("dev.rt.composerUpdate"));
  const installRt = (tool: string) => busy.run(tool, async () => {
    const v = (ver[tool] ?? "").trim();
    if (!v) return;
    setNote(null);
    try {
      const r = await post<{ job: number }>(`/api/runtime/${tool}/${v}/install`, {});
      trackJob(r.job, t("dev.rt.installTool", { tool, v }), rt.reload);
      setVer((p) => ({ ...p, [tool]: "" }));
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  const makeDefault = (r: RT) => busy.run(`use ${r.tool}`, async () => {
    setNote(null);
    try {
      await post(`/api/runtime/${r.tool}/${r.version}/use`, {});
      setNote({ tone: "ok", text: t("dev.rt.madeDefault", { tool: r.tool, v: r.version }) });
      await rt.reload();
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
    }
  });
  return (
    <>
      <PageHead title={t("nav.runtimes")} desc={t("dev.rt.desc")} />
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      <PhpVersions q={phpDef} />
      <Card title="PHP">
        <State loading={php.loading && !php.data} error={php.error} stale={!!php.data} onRetry={php.reload}>
          <ul className="list">
            {php.data?.php.map((p) => (
              <li key={p.version} className="list-row">
                <div>
                  <p>
                    <strong>PHP {p.version}</strong>{p.installed ? <span className="mono muted ver-gap">{p.full}</span> : null}
                  </p>
                  <p className="small muted">{p.installed ? (p.fpm ? t("dev.rt.fpmSock") : t("dev.rt.fpmNotYet", { v: p.version })) : t("svc.state.not_installed")}</p>
                </div>
                <div className="row">
                  {p.installed ? (
                    <>
                      <Chip tone={p.fpm ? "ok" : "warn"}>{p.fpm ? t("dev.rt.installed") : t("dev.rt.fpmOff")}</Chip>
                      {!p.fpm && (
                        <button className="btn" disabled={busy.has(`fpm ${p.version}`)} onClick={() => void startFpm(p.version)}>
                          <Play size={18} aria-hidden="true" />
                          {t("dev.rt.fpmStart")}<span className="sr"> {p.version}</span>
                        </button>
                      )}
                      <button data-read className="btn" onClick={() => setManage(p.version)}>
                        <Settings2 size={18} aria-hidden="true" />
                        {t("dev.rt.manage")}<span className="sr"> PHP {p.version}</span>
                      </button>
                      <button className="btn btn-danger-ghost" disabled={jobActive(t("dev.rt.rmPhpTitle", { v: p.version }))} onClick={() => setRmPhp(p.version)}>
                        <Trash2 size={18} aria-hidden="true" />
                        {t("apps.remove")}
                        <span className="sr"> PHP {p.version}</span>
                      </button>
                    </>
                  ) : (
                    <button className="btn" disabled={busy.has(`php ${p.version}`) || jobActive(t("dev.rt.installPhp", { v: p.version }))} onClick={() => void installPhp(p.version)}>
                      <Download size={18} aria-hidden="true" />
                      {t("apps.install")}
                      <span className="sr"> PHP {p.version}</span>
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </State>
      </Card>
      <Card title={<span id="composer" className="swap-anchor">Composer</span>}>
        <State loading={comp.loading && !comp.data} error={comp.error} stale={!!comp.data} onRetry={comp.reload}>
          <div className="list">
            <div className="list-row">
              <div>
                <p>{comp.data?.installed ? <span className="mono">{comp.data.version}</span> : <strong>{t("svc.state.not_installed")}</strong>}</p>
                <p className="small muted">
                  {comp.data?.installed && <>{comp.data.outdated ? t("dev.rt.verAvail", { v: comp.data.latest }) : t("dev.rt.latest")} </>}{t("dev.rt.composerNote")}
                </p>
              </div>
              <div className="row">
                {!comp.data?.installed ? (
                  <button className="btn" disabled={compBusy} onClick={() => void composerAct("install")}>
                    <Download size={18} aria-hidden="true" />
                    {t("dev.rt.composerInstall")}
                  </button>
                ) : (
                  <button className="btn" disabled={compBusy || !comp.data.outdated} onClick={() => void composerAct("update")}>
                    <Download size={18} aria-hidden="true" />
                    {t("dev.rt.composerUpdate")}
                  </button>
                )}
              </div>
            </div>
          </div>
        </State>
      </Card>
      {rt.data?.missing && <MissingPart part="mise" heading={TOOLS.map((x) => x.label).join(", ")} title={t("setup.mise.t")} desc={t("setup.mise.d")} onPick={() => setAddMise(true)} />}
      {addMise && <InstallDialog part="mise" onClose={() => setAddMise(false)} onEnd={setNote} />}
      {!rt.data?.missing && TOOLS.map((tl) => {
        const items = rt.data?.runtimes.filter((r) => r.tool === tl.id) ?? [];
        return (
          <Card key={tl.id} title={tl.label}>
            <State loading={rt.loading && !rt.data} error={rt.error} stale={!!rt.data} empty={!!rt.data && items.length === 0} emptyState={{ kind: "start", compact: true, icon: Package, title: t("empty.rt.t", { label: tl.label }), desc: t("empty.rt.d") }} onRetry={rt.reload}>
              <ul className="list">
                {items.map((r) => (
                  <li key={r.version} className="list-row">
                    <div>
                      <span className="mono">{r.version}</span>
                      {r.pruned && !r.default && <p className="small muted">{t("dev.rt.pruneWhy")}</p>}
                    </div>
                    <div className="row">
                      {r.default && (
                        <Chip tone="info">{t("manage.rt.default")}</Chip>
                      )}
                      {r.pruned && <Chip tone="warn">{t("dev.rt.willPrune")}</Chip>}
                      {!r.default && (
                        <button className="btn" disabled={busy.has(`use ${r.tool}`)} onClick={() => void makeDefault(r)}>
                          {t("dev.rt.makeDefault")}
                          <span className="sr">
                            {" "}
                            {tl.label} {r.version}
                          </span>
                        </button>
                      )}
                      <button className="btn btn-danger-ghost" onClick={() => setRmRt(r)}>
                        <Trash2 size={18} aria-hidden="true" />
                        {t("apps.remove")}
                        <span className="sr">
                          {" "}
                          {tl.label} {r.version}
                        </span>
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </State>
            <form
              className="inline-form"
              onSubmit={(e) => {
                e.preventDefault();
                void installRt(tl.id);
              }}
            >
              <label className="sr" htmlFor={`v-${tl.id}`}>
                {t("dev.rt.verInstalled", { label: tl.label })}
              </label>
              <input id={`v-${tl.id}`} className="mono" placeholder={t("dev.rt.verPh", { sample: tl.sample })} value={ver[tl.id] ?? ""} onChange={(e) => setVer((p) => ({ ...p, [tl.id]: e.target.value }))} pattern="(latest|lts|[0-9]+(\.[0-9]+){0,2})" title={t("dev.rt.verTitle", { sample: tl.sample })} required />
              <button className="btn" disabled={busy.has(tl.id) || jobActive(t("dev.rt.installTool", { tool: tl.id, v: (ver[tl.id] ?? "").trim() }))}>
                <Download size={18} aria-hidden="true" />
                {t("dev.rt.installVer")}<span className="sr"> {tl.label}</span>
              </button>
            </form>
          </Card>
        );
      })}
      {manage && <PhpManage version={manage} onClose={() => { setManage(null); php.reload(); }} />}
      {/* The server refuses to remove a version that is still in use: said before the user types the version name and the password again. */}
      {rmPhp && phpSites.length > 0 && (
        <Modal title={t("dev.rt.rmPhpTitle", { v: rmPhp })} onClose={() => setRmPhp(null)}>
          <div className="stack">
            <p>{t("dev.rt.rmPhpUsed", { v: rmPhp, names: phpSites.join(", ") })}</p>
            <div className="row-end">
              <button type="button" className="btn" onClick={() => setRmPhp(null)}>{t("common.close")}</button>
              <a className="btn btn-primary" href="#/website">{t("dev.rt.goSites")}</a>
            </div>
          </div>
        </Modal>
      )}
      {rmPhp && phpSites.length === 0 && (
        <ConfirmDialog
          title={t("dev.rt.rmPhpTitle", { v: rmPhp })}
          word={rmPhp}
          verb={t("dev.rt.rmPhp")}
          body={<p>{t("dev.rt.rmPhpBody")}</p>}
          onConfirm={async () => {
            const r = await post<{ job: number }>(`/api/php/${rmPhp}/remove`, { confirm: rmPhp });
            trackJob(r.job, t("dev.rt.rmPhpTitle", { v: rmPhp }), phpChanged);
          }}
          onClose={() => setRmPhp(null)}
        />
      )}
      {rmRt && (
        <ConfirmDialog
          title={t("dev.rt.rmRtTitle", { tool: rmRt.tool, v: rmRt.version })}
          word={`${rmRt.tool}@${rmRt.version}`}
          verb={t("dev.rt.rmVer")}
          body={<p>{t("dev.rt.rmRtBody")}</p>}
          onConfirm={async () => {
            await post(`/api/runtime/${rmRt.tool}/${rmRt.version}/remove`, { confirm: `${rmRt.tool}@${rmRt.version}` });
            setNote({ tone: "ok", text: t("manage.rt.removed", { tool: rmRt.tool, v: rmRt.version }) });
            rt.reload();
          }}
          onClose={() => setRmRt(null)}
        />
      )}
    </>
  );
}
