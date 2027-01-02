import { useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, PackageCheck, Play, RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { isActive, trackJob, useTrackedJobs } from "../jobs";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, PageHead, State, TabPanel, Tabs, Tag, sentence, usePoll } from "../ui";
import { t as tr, useT } from "../i18n";
import { goTab } from "../route";
import { useServices } from "../data";
import { dockerOff, useDockerPower, type PowerNote } from "../features/docker/power";
import { FacetBar, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { TAB_KINDS, actionPage, bulkLibs, canPin, isPkg, linkedUpdate, majorApp, majorLib, originPage, rowsFor, safeHref, skipReason, tabCounts, upTarget, type Pkg, type Tab, type U } from "../features/updates/model";
import { SelfCard, SelfDialog, useSelfUpdate } from "../features/updates/SelfUpdate";
import AutoCard from "../features/updates/AutoCard";
import MacosCard, { type MacosNews } from "../features/updates/MacosCard";
import PackagesCard from "../features/updates/PackagesCard";
import SupportCard from "../features/updates/SupportCard";
import VersionsTab from "../features/updates/VersionsTab";
import { rowNote, type AutoStatus } from "../features/updates/auto";
import { useNoteExpire } from "../features/ui/useExpire";
import { useKept, type Kept } from "../features/updates/kept";
import { abiChecked, needsPlan, pinnedSkipped, planGate, planTotal, type Plan, type PlanRow } from "../features/updates/plan";

interface Resp extends Kept {
  updates: U[];
  pins: string[];
  errors: string[];
  /** MacPanel version that was compared with the latest one. "" or missing = not compared, so nothing may be said about it. */
  panel?: string;
  /** null or missing = macOS has not said anything, so nothing may be said about it either. */
  macos?: MacosNews | null;
}

const JOB = "update_apply ";
/** null = does not install automatically; "" = installs; anything else is the reason installs have stopped. */
type AutoMode = null | "" | "hold" | "backup";

/** Update targets that are queued/running (from any tab or device) -> their status. */
function useRunning(onFinished: () => void): Map<string, string> {
  const jobs = useTrackedJobs();
  const running = new Map(jobs.filter((j) => isActive(j.status) && j.action?.startsWith(JOB)).map((j) => [j.action!.slice(JOB.length), j.status]));
  const key = [...running.keys()].sort().join(" ");
  const before = useRef(key);
  const done = useRef(onFinished);
  done.current = onFinished;
  useEffect(() => {
    const now = new Set(key.split(" "));
    const ended = before.current.split(" ").some((k) => k && !now.has(k));
    before.current = key;
    if (ended) done.current();
  }, [key]);
  return running;
}

const PAGE_KEY: Record<string, string> = { runtime: "nav.runtimes", database: "nav.databases", aplikasi: "nav.apps", docker: "nav.docker", "sistem/terpasang": "ops.up.page.installed" };

// Labels are read at render time (getter) so that they follow the active language.
const TABS = [
  { id: "versi", get label() { return tr("ops.up.tab.new"); } },
  { id: "celah", get label() { return tr("ops.up.tab.vuln"); } },
  { id: "dukungan", get label() { return tr("ops.up.tab.support"); } },
  { id: "macpanel", get label() { return tr("ops.up.tab.macpanel"); } },
];

/** `sub` = a tab (#/pembaruan/celah), or the name of a package (#/pembaruan/gh, a link from System > Packages) in the first tab. */
export default function Updates({ sub = "" }: { sub?: string }) {
  const t = useT();
  const tab = sub === "celah" || sub === "dukungan" || sub === "macpanel" ? sub : "versi";
  return (
    <>
      <PageHead title={t("nav.updates")} desc={t("ops.up.desc")} />
      <Tabs tabs={TABS} value={tab} onChange={(id) => goTab(id === "versi" ? "#/pembaruan" : `#/pembaruan/${id}`)} label={t("ops.up.tabs")} />
      <TabPanel id={tab}>{tab === "celah" ? <PackagesCard /> : tab === "dukungan" ? <SupportCard /> : tab === "macpanel" ? <VersionsTab /> : <NewVersions key={sub} sub={sub} />}</TabPanel>
    </>
  );
}

function NewVersions({ sub }: { sub: string }) {
  const t = useT();
  const { data, error, busy, reload, recheck } = useKept<Resp>("/api/updates");
  const [picked, setTab] = useState<Tab | null>(null);
  const [pick, setPick] = useState<U | "libs" | null>(null);
  const [pin, setPin] = useState<U | null>(null);
  const items = useMemo(() => (data?.updates ?? []).filter(isPkg), [data]);
  const newPanel = data?.updates.find((u) => u.kind === "panel");
  const [askPanel, setAskPanel] = useState<U | null>(null);
  const auto = usePoll(() => get<AutoStatus>("/api/updates/auto"), 30_000);
  const autoOn: AutoMode = !auto.data?.enabled || auto.data.mode !== "install" ? null : auto.data.hold ? "hold" : auto.data.backup_ok ? "" : "backup";
  // The list is reloaded whenever one update finishes, also one started from another tab. The server has then taken out what was installed and checks again.
  const running = useRunning(reload);
  const runId = auto.data?.last?.id ?? 0;
  const seenRun = useRef(runId);
  useEffect(() => {
    // The automatic update runs outside the panel: first the list without what it installed, then a new check.
    if (seenRun.current && runId !== seenRun.current) void reload().then(recheck);
    seenRun.current = runId;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);
  const self = useSelfUpdate(recheck);
  // The package from the link decides about the first list only: a newer one must not move the user to another tab.
  const linked = useRef<ReturnType<typeof linkedUpdate>>(undefined);
  if (data && !linked.current) linked.current = linkedUpdate(items, sub);
  const goal = linked.current ?? linkedUpdate([], "");
  const active: Tab = picked ?? goal.tab;
  // Only for the first view; once the user picks a tab, the list is no longer filtered to the package from the link.
  const q0 = picked === null ? goal.q : "";
  const counts = useMemo(() => tabCounts(items), [items]);
  const facets = [{ id: "all", label: t("ops.up.k.all"), count: counts.all }, ...TAB_KINDS.map((k) => ({ id: k, label: t(`ops.up.k.${k}`), count: counts[k] }))];
  return (
    <>
      {data && data.errors.length > 0 && <Alert tone="warn">{t("ops.up.errors", { list: data.errors.join(", ") })}</Alert>}
      <SelfCard data={self.data} offline={self.offline} up={newPanel} onUpdate={() => newPanel && setAskPanel(newPanel)} />
      <MacosCard data={data?.macos} />
      <AutoCard data={auto.data} error={auto.error} loading={auto.loading} reload={auto.reload} />
      <Card
        title={t("ops.up.available")}
        action={
          <button data-read className="btn" onClick={recheck} disabled={busy}>
            <RefreshCw size={18} aria-hidden="true" className={busy ? "spin" : ""} />
            {busy ? t("ops.checking") : t("ops.up.recheck")}
          </button>
        }
      >
        <p className="small muted">{t("ops.up.oneByOne")}</p>
        {data && <p className="small" role="status">{t(data.checking ? "ops.up.renewing" : "ops.up.checked", { time: fmtTime(data.checked) })}</p>}
        {data?.failed && !data.checking && <Alert tone="warn">{t("ops.up.failed")}</Alert>}
        {data?.panel && !newPanel && <p className="small">{t("ops.up.panelOk", { version: data.panel })}</p>}
        {data?.macos && data.macos.updates.length === 0 && <p className="small">{t("ops.mac.ok", { version: data.macos.version })}</p>}
        <State
          loading={busy && !data}
          error={error}
          stale={!!data}
          empty={!!data && items.length === 0}
          emptyState={{
            kind: "ok",
            icon: PackageCheck,
            title: t("empty.up.t"),
            desc: data ? t("ops.up.pins", { pins: data.pins.length ? data.pins.join(", ") : t("ops.none") }) : undefined,
            action: { label: t("ops.up.recheck"), icon: RefreshCw, onClick: recheck, disabled: busy },
          }}
          onRetry={reload}
        >
          <FacetBar facets={facets} value={active} onChange={(id) => setTab(id as Tab)} label={t("ops.up.filter")} />
          {active === "lib" ? (
            <LibPanel items={items} running={running} auto={autoOn} q0={q0} onLibs={() => setPick("libs")} onPick={setPick} />
          ) : (
            <UpdateList key={active} tab={active} items={items} checking={busy} running={running} auto={autoOn} q0={q0} onPick={setPick} onPin={setPin} onOpenLibs={() => setTab("lib")} />
          )}
          {data && (
            <p className="small muted">
              {t("ops.up.pins", { pins: data.pins.length ? data.pins.join(", ") : t("ops.none") })} {t("ops.up.pinExplain")}
            </p>
          )}
        </State>
      </Card>
      {askPanel && <SelfDialog u={askPanel} onClose={() => setAskPanel(null)} onStarted={self.reload} />}
      {pick && <UpgradeDialog pick={pick} items={items} onClose={() => setPick(null)} />}
      {pin && <PinDialog u={pin} onClose={() => setPin(null)} onDone={reload} />}
    </>
  );
}

function PageLink({ page }: { page: string }) {
  const t = useT();
  return (
    <a className="row-link" href={`#/${page}`}>
      {t("ops.up.openPage", { page: t(PAGE_KEY[page] ?? "nav.updates") })}
    </a>
  );
}

function Notes({ u }: { u: U }) {
  const t = useT();
  const href = safeHref(u.homepage);
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="small row-link">
      {t("ops.up.notes")} <ExternalLink size={12} aria-hidden="true" />
      <span className="sr"> {u.name}</span>
    </a>
  );
}

function UpdateList({ tab, items, checking, running, auto, q0, onPick, onPin, onOpenLibs }: { tab: Tab; items: Pkg[]; checking: boolean; running: Map<string, string>; auto: AutoMode; q0: string; onPick: (u: U) => void; onPin: (u: U) => void; onOpenLibs: () => void }) {
  const t = useT();
  const rows = useMemo(() => rowsFor(items, tab), [items, tab]);
  const lv = useListView(rows, (u) => `${u.name} ${u.from} ${u.to} ${u.kind} ${u.source}`, undefined, undefined, { q: q0 });
  const libs = bulkLibs(items);
  const libCount = libs.ok.length + libs.skipped.length;
  // A Docker app cannot be updated while Docker is off, so its row offers to start Docker instead of an update that fails.
  const services = useServices();
  const [note, setNote] = useState<PowerNote | null>(null);
  useNoteExpire(note, () => setNote(null));
  const docker = useDockerPower(setNote, services.reload);
  const noDocker = dockerOff(services.data?.services);
  return (
    <>
      {tab === "newver" && <p className="small muted">{t("ops.up.nvHint")}</p>}
      <ListSearch lv={lv} label={t("ops.up.search")} hint={t("ops.up.searchHint")} />
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      {rows.length === 0 && !(tab === "all" && libCount > 0) ? (
        <EmptyState kind="ok" compact icon={PackageCheck} title={tab === "all" ? t("empty.up.t") : t("empty.up.tab", { kind: t(`ops.up.k.${tab}`) })} />
      ) : lv.filteredCount === 0 && rows.length > 0 ? (
        <ListEmpty lv={lv} compact />
      ) : (
        <ul className="uplist">
          {tab === "all" && libCount > 0 && lv.q.trim() === "" && lv.view.page === 1 && (
            <li className="uprow">
              <div className="up-main">
                <span className="up-name">{t("ops.up.libRow", { n: libCount })}</span>
                <span className="small muted block">{t("ops.up.libRowSub", { ok: libs.ok.length, skip: libs.skipped.length })}</span>
              </div>
              <span />
              <div className="up-act">
                <button data-read className="btn" onClick={onOpenLibs}>
                  {t("ops.up.libsOpen")}
                </button>
              </div>
            </li>
          )}
          {lv.view.rows.map((u) => {
            const page = originPage(u);
            const ap = actionPage(u);
            const job = running.get(upTarget(u));
            const held = u.blocked_libs?.length ? t("ops.up.heldWhy", { libs: u.blocked_libs.join(", "), users: (u.blocked_by ?? []).join(", ") }) : u.needs?.length ? t("ops.up.needsWhy", { names: u.needs.join(", ") }) : "";
            const why = auto === null || u.pinned ? "" : rowNote(t, u, auto);
            const waits = noDocker && u.source === "docker" && u.upgradable && !job && !u.changed;
            return (
              <li key={`${u.source}:${u.name}`} className="uprow">
                <div className="up-main">
                  <span className="mono up-name">{u.name}</span>
                  <span className="small muted block">
                    {t(`ops.up.k.${u.kind === "service" ? "app" : u.kind}`)} · {t(`ops.up.src.${u.source}`)}
                    {page && page !== ap && (
                      <>
                        {" · "}
                        <PageLink page={page} />
                      </>
                    )}
                  </span>
                  <div className="row">
                    {u.pinned && <Chip tone="mute">{t("ops.up.pin")}</Chip>}
                    {canPin(u) && !job && !u.changed && (
                      <button type="button" className="linklike" onClick={() => onPin(u)}>
                        {t(u.pinned ? "ops.up.unpinBtn" : "ops.up.pinBtn")}
                        <span className="sr"> {u.name}</span>
                      </button>
                    )}
                    {u.major && <Chip tone="warn">{majorApp(u) ? t("ops.up.majorOk") : t("ops.up.major")}</Chip>}
                    {u.major && <Notes u={u} />}
                    {!u.major && !held && u.note && u.note !== "pinned" && u.note !== "bulk" && <Tag>{t(`ops.up.n.${u.note}`)}</Tag>}
                  </div>
                  {held && <p className="small">{held}</p>}
                  {waits && <p className="small">{t(docker.power === "start" ? "ops.up.dockerWait" : "ops.up.dockerOff")}</p>}
                  {why && <p className="small muted">{why}</p>}
                </div>
                <span className="mono up-ver">{u.kind === "newver" ? t("ops.up.available2", { to: u.to }) : `${u.from} → ${u.to}`}</span>
                <div className="up-act">
                  {job ? (
                    <button className="btn" disabled>
                      {t(job === "antre" ? "ops.up.queued" : "ops.up.running")}
                      <span className="sr"> {u.name}</span>
                    </button>
                  ) : u.changed ? (
                    <button className="btn" disabled>
                      {t(checking ? "ops.checking" : "ops.up.checkFirst")}
                      <span className="sr"> {u.name}</span>
                    </button>
                  ) : waits ? (
                    <button className="btn" disabled={docker.power !== null} onClick={() => void docker.run("start")}>
                      <Play size={18} aria-hidden="true" /> {t(docker.power === "start" ? "ops.up.dockerStarting" : "dev.docker.start")}
                      <span className="sr"> ({u.name})</span>
                    </button>
                  ) : held ? null : u.upgradable ? (
                    <button className="btn" onClick={() => onPick(u)}>
                      {u.kind === "newver" ? t("ops.up.install") : majorApp(u) ? t("ops.up.upgradeMajor") : t("ops.up.upgrade")}
                      <span className="sr"> {u.name}</span>
                    </button>
                  ) : ap ? (
                    <a className="btn" href={`#/${ap}`}>
                      {t("ops.up.openPage", { page: t(PAGE_KEY[ap] ?? "nav.updates") })}
                      <span className="sr"> {u.name}</span>
                    </a>
                  ) : (
                    <span className="small muted">{t("ops.up.manual")}</span>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <Pager lv={lv} />
    </>
  );
}

function UsedBy({ names }: { names?: string[] }) {
  const t = useT();
  if (!names?.length) return <span className="muted">-</span>;
  const shown = names.slice(0, 3);
  return (
    <span className="mono small">
      {shown.join(", ")}
      {names.length > shown.length ? ` ${t("ops.up.more", { n: names.length - shown.length })}` : ""}
    </span>
  );
}

/** Users of a library that have an update themselves (and are not libraries): updating them raises that library too. */
function upgradableUsers(u: U, items: readonly U[]): string[] {
  const outdated = new Set(items.filter((x) => x.kind !== "lib" && x.upgradable).map((x) => x.name));
  const users = u.used_by ?? [];
  return users.length > 0 && users.every((n) => outdated.has(n)) ? users : [];
}

type Held = Pick<U, "blocked_by" | "blocked_libs" | "needs">;
/** The reason a library is held by a pin or waits for another package, the same in the Libraries tab and in the plan. */
function heldText(u: Held, t: ReturnType<typeof useT>): string {
  if (u.needs?.length) return t("ops.up.skip.needs", { names: u.needs.join(", ") });
  const names = (u.blocked_by ?? []).join(", ");
  return u.blocked_libs?.length ? t("ops.up.skip.blockedVia", { libs: u.blocked_libs.join(", "), names }) : t("ops.up.skip.blocked", { names });
}

function skipText(u: U, via: string[], t: ReturnType<typeof useT>): string {
  const reason = skipReason(u);
  if (reason === "major" && via.length > 0) return t("ops.up.skip.majorVia", { names: via.slice(0, 5).join(", ") });
  const head = reason === "blocked" || reason === "needs" ? heldText(u, t) : majorLib(u) ? t("ops.up.skip.majorLib") : t(`ops.up.skip.${reason}`);
  return u.used_by?.length ? `${head}. ${t("ops.up.usedBy", { names: u.used_by.slice(0, 5).join(", ") })}` : `${head}.`;
}

function LibPanel({ items, running, auto, q0, onLibs, onPick }: { items: U[]; running: Map<string, string>; auto: AutoMode; q0: string; onLibs: () => void; onPick: (u: U) => void }) {
  const t = useT();
  const libs = bulkLibs(items);
  const lv = useListView(libs.ok, (u) => `${u.name} ${(u.used_by ?? []).join(" ")}`, undefined, undefined, { q: q0 });
  return (
    <div className="stack">
      <p className="small muted">
        {t("ops.up.libHint")} {auto !== null && t("ops.up.autoLibs")}
      </p>
      {libs.ok.length > 0 ? (
        <div className="row">
          <button className="btn btn-primary" disabled={running.has("lib:all")} onClick={onLibs}>
            {running.has("lib:all") ? t(running.get("lib:all") === "antre" ? "ops.up.queued" : "ops.up.running") : t("ops.up.libAll", { n: libs.ok.length })}
          </button>
          {libs.withPinned.length > 0 && <span className="small muted">{t("ops.up.libWithPinned", { names: libs.withPinned.join(", ") })}</span>}
        </div>
      ) : (
        <EmptyState kind="ok" compact icon={PackageCheck} title={t("empty.up.lib.t")} desc={libs.skipped.length > 0 ? t("empty.up.lib.dSkip") : t("empty.up.lib.d")} />
      )}
      {libs.ok.length > 0 && (
        <>
          <ListSearch lv={lv} label={t("ops.up.search")} hint={t("ops.up.searchHint")} />
          <div className="tbl-wrap">
            <table className="tbl tbl-stack lib-tbl">
              <caption className="sr">{t("ops.up.libCaption")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("ops.up.col.name")}</th>
                  <th scope="col">{t("ops.up.col.ver")}</th>
                  <th scope="col">{t("ops.up.col.usedBy")}</th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((u) => (
                  <tr key={u.name}>
                    <td data-label={t("ops.up.col.name")} className="mono">{u.name}</td>
                    <td data-label={t("ops.up.col.ver")} className="mono">{`${u.from} → ${u.to}`}</td>
                    <td data-label={t("ops.up.col.usedBy")}><UsedBy names={u.used_by} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager lv={lv} />
        </>
      )}
      {libs.skipped.length > 0 && (
        <section className="stack" aria-labelledby="up-skipped">
          <h3 id="up-skipped" className="h3">{t("ops.up.skippedTitle", { n: libs.skipped.length })}</h3>
          <ul className="list">
            {libs.skipped.map((u) => (
              <li key={u.name} className="list-row">
                <div>
                  <p>
                    <span className="mono">{u.name}</span> <span className="mono small muted">{`${u.from} → ${u.to}`}</span>
                  </p>
                  <p className="small muted">
                    {sentence(skipText(u, upgradableUsers(u, items), t))}
                  </p>
                </div>
                <div className="row">
                  <Notes u={u} />
                  {majorLib(u) && (
                    <button className="btn" disabled={running.has(upTarget(u)) || u.changed} onClick={() => onPick(u)}>
                      {running.has(upTarget(u)) ? t("ops.up.running") : t("ops.up.libUpgrade")}
                      <span className="sr"> {u.name}</span>
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Rows({ title, rows }: { title: string; rows: PlanRow[] }) {
  if (rows.length === 0) return null;
  return (
    <div>
      <p className="small">
        <strong>{title}</strong>
      </p>
      <ul className="plan-list mono small">
        {rows.map((r) => (
          <li key={r.name}>{r.from || r.to ? `${r.name} ${r.from} → ${r.to}` : r.name}</li>
        ))}
      </ul>
    </div>
  );
}

/** The complete plan from the server before confirming: everything that changes, including what was not asked for, and whether a backup will be made. */
function PlanView({ target, plan, err, agreed, onAgree }: { target: string; plan: Plan | null; err: string; agreed: boolean; onAgree: (v: boolean) => void }) {
  const t = useT();
  if (err) return <p className="alert alert-warn">{t("ops.up.plan.err", { msg: err })}</p>;
  if (!plan) return <p className="small muted" role="status">{t("ops.up.plan.loading")}</p>;
  if (plan.notes.includes("current")) return <p className="alert alert-ok">{t("ops.up.plan.current")}</p>;
  const skippedPins = pinnedSkipped(plan);
  const abi = abiChecked(plan);
  const bk = plan.backup;
  return (
    <div className="stack plan" data-target={target}>
      <p className="small">
        <strong>{t("ops.up.plan.total", { n: planTotal(plan) })}</strong>
      </p>
      <Rows title={t("ops.up.plan.requested", { n: plan.requested.length })} rows={plan.requested} />
      <Rows title={t("ops.up.plan.pinned", { n: plan.pinned.length })} rows={plan.pinned} />
      <Rows title={t("ops.up.plan.dependents", { n: plan.dependents.length })} rows={plan.dependents} />
      <Rows title={t("ops.up.plan.restart", { n: plan.restart.length })} rows={plan.restart.map((name) => ({ name, from: "", to: "" }))} />
      {plan.skipped.length > 0 && (
        <p className="small muted">
          {t("ops.up.plan.skipped", { list: plan.skipped.map((s) => `${s.name} (${s.reason === "blocked" || s.reason === "needs" ? heldText(s, t) : t(`ops.up.skip.${s.reason}`)})`).join("; ") })}
        </p>
      )}
      {skippedPins.length > 0 && <p className="small muted">{t("ops.up.plan.pinSkipped", { names: skippedPins.join(", ") })}</p>}
      {abi.length > 0 && <p className="small">{t("ops.up.plan.checkAbi", { libs: abi.join(", ") })}</p>}
      {plan.notes.includes("dry-run-failed") && <p className="alert alert-warn">{t("ops.up.plan.differs")}</p>}
      <p className="small muted">{t("ops.up.plan.after")}</p>
      {bk?.ok && <p className="small">{t(plan.databases?.length ? "ops.up.plan.backupOk" : "ops.up.plan.backupReuse")}</p>}
      {bk && !bk.ok && (plan.databases?.length ?? 0) > 0 && <p className="alert alert-bad">{t("ops.up.plan.noBackupDb", { names: plan.databases!.join(", "), disk: bk.loc })}</p>}
      {bk && !bk.ok && !plan.databases?.length && (
        <div className="alert alert-warn stack">
          <p>{t("ops.up.plan.noBackup", { disk: bk.loc })}</p>
          <label className="check">
            <input type="checkbox" checked={agreed} onChange={(e) => onAgree(e.target.checked)} />
            {t("ops.up.plan.noBackupAgree")}
          </label>
        </div>
      )}
    </div>
  );
}

function UpgradeDialog({ pick, items, onClose }: { pick: U | "libs"; items: U[]; onClose: () => void }) {
  const t = useT();
  const [libs] = useState(() => bulkLibs(items)); // as it was when the dialog opened, also when a newer list arrives behind it
  const target = pick === "libs" ? "lib:all" : upTarget(pick);
  const nv = pick !== "libs" && pick.kind === "newver";
  const title = pick === "libs" ? t("ops.up.libTitle", { n: libs.ok.length }) : nv ? t("ops.up.nvTitle", { name: pick.name }) : t("ops.up.title", { name: pick.name });
  const wantPlan = needsPlan(target, pick === "libs" ? "homebrew" : pick.source);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planErr, setPlanErr] = useState("");
  const [agreed, setAgreed] = useState(false);
  useEffect(() => {
    if (!wantPlan) return;
    let live = true;
    get<Plan>(`/api/updates/plan?target=${encodeURIComponent(target)}`)
      .then((p) => live && setPlan(p))
      .catch((e) => live && setPlanErr(errText(e)));
    return () => {
      live = false;
    };
  }, [target, wantPlan]);
  // No blind confirmation: the button only becomes active once the plan is shown and, without a backup, once it has been explicitly approved.
  const gate = plan ? planGate(plan) : "no";
  const why = !wantPlan || gate === "ok" || (gate === "agree" && agreed) ? "" : gate === "agree" ? t("form.lacks", { what: t("form.ack") }) : t(plan || planErr ? "form.above" : "ops.up.plan.why.wait");
  return (
    <ConfirmDialog
      title={title}
      word={target}
      verb={nv ? t("ops.up.install") : t("ops.up.upgrade")}
      blocked={why}
      body={
        <div className="stack">
          {pick === "libs" ? (
            <p>{t("ops.up.libBody")}</p>
          ) : nv ? (
            <p>{t(pick.source === "mise" ? "ops.up.nvBodyMise" : "ops.up.nvBodyPhp", { name: pick.name, to: pick.to })}</p>
          ) : (
            <>
              <p>{t(pick.source === "docker" ? "ops.up.bodyDocker" : pick.kind === "app" ? "ops.up.bodyApp" : "ops.up.body", { from: pick.from, to: pick.to })}</p>
              {pick.source === "docker" && (
                <>
                  <p>{t("ops.up.dockerInside")}</p>
                  <p>{t("ops.up.dockerTime")}</p>
                </>
              )}
              {pick.pinned && <p className="alert alert-warn">{t("ops.up.pinned")}</p>}
              {pick.note === "restart" && <p className="alert alert-warn">{pick.source === "npm" ? t("ops.up.restartApp") : t("ops.up.restartService")}</p>}
              {majorApp(pick) && (
                <p className="alert alert-warn">
                  {t(pick.source === "npm" || pick.source === "docker" ? "ops.up.majorApp" : "ops.up.majorTool", { from: pick.from, to: pick.to })} <Notes u={pick} />
                </p>
              )}
              {majorLib(pick) && (
                <div className="alert alert-warn stack">
                  <p>
                    {t("ops.up.majorLib", { from: pick.from, to: pick.to })} <Notes u={pick} />
                  </p>
                  <p>{pick.used_by?.length ? t("ops.up.majorLibUsers", { names: pick.used_by.join(", ") }) : t("ops.up.majorLibNoUsers")}</p>
                </div>
              )}
            </>
          )}
          {wantPlan && <PlanView target={target} plan={plan} err={planErr} agreed={agreed} onAgree={setAgreed} />}
        </div>
      }
      onConfirm={async () => {
        try {
          const major = pick !== "libs" && (majorApp(pick) || majorLib(pick));
          const r = await post<{ job: number }>("/api/updates/apply", { target, confirm: target, allow_pinned: pick !== "libs" && pick.pinned, allow_major: major, ...(gate === "agree" && agreed ? { no_backup: true } : {}) });
          trackJob(r.job, title);
        } catch (x) {
          throw new Error(errText(x));
        }
      }}
      onClose={onClose}
    />
  );
}

function PinDialog({ u, onClose, onDone }: { u: U; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const on = !u.pinned;
  const title = on ? t("ops.up.pinTitle", { name: u.name }) : t("ops.up.unpinTitle", { name: u.name });
  return (
    <ConfirmDialog
      title={title}
      word={u.name}
      verb={on ? t("ops.up.pinDo") : t("ops.up.unpinDo")}
      body={<p>{on ? t("ops.up.pinBody", { name: u.name }) : t("ops.up.unpinBody", { name: u.name })}</p>}
      onConfirm={async () => {
        try {
          const r = await post<{ job: number }>("/api/updates/pin", { name: u.name, pin: on });
          trackJob(r.job, title, onDone);
        } catch (x) {
          throw new Error(errText(x));
        }
      }}
      onClose={onClose}
    />
  );
}
