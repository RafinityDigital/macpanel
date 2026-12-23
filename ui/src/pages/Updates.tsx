import { useEffect, useMemo, useRef, useState } from "react";
import { ExternalLink, PackageCheck, RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { trackJob } from "../jobs";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, PageHead, State, useLoad } from "../ui";
import { useT } from "../i18n";
import { FacetBar, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { TAB_KINDS, actionPage, bulkLibs, canPin, linkedUpdate, majorApp, majorLib, originPage, rowsFor, safeHref, skipReason, tabCounts, upTarget, type Tab, type U } from "../features/updates/model";
import { needsPlan, pinnedSkipped, planTotal, type Plan, type PlanRow } from "../features/updates/plan";

interface Resp {
  updates: U[];
  pins: string[];
  errors: string[];
  checked: number;
}

const PAGE_KEY: Record<string, string> = { runtime: "nav.runtimes", database: "nav.databases", aplikasi: "nav.apps", "sistem/terpasang": "ops.up.page.installed" };

/** `sub` = nama paket dari alamat (#/pembaruan/gh, tautan dari Sistem > Paket): tab dan pencarian langsung ke paket itu. */
export default function Updates({ sub = "" }: { sub?: string }) {
  const t = useT();
  // Server menyimpan hasil cek 30 menit; tombol Cek sekarang dan selesai memperbarui meminta cek segar (?fresh=1).
  const fresh = useRef(false);
  const { data, error, loading, reload } = useLoad(() => {
    const f = fresh.current;
    fresh.current = false;
    return get<Resp>(f ? "/api/updates?fresh=1" : "/api/updates");
  });
  const recheck = () => {
    fresh.current = true;
    void reload();
  };
  const [picked, setTab] = useState<Tab | null>(null);
  const [pick, setPick] = useState<U | "libs" | null>(null);
  const [pin, setPin] = useState<U | null>(null);
  const items = useMemo(() => data?.updates ?? [], [data]);
  const goal = linkedUpdate(items, sub);
  const tab: Tab = picked ?? goal.tab;
  // Hanya untuk tampilan pertama; setelah pengguna memilih tab sendiri, daftar tidak lagi disaring ke paket dari tautan.
  const q0 = picked === null ? goal.q : "";
  const counts = useMemo(() => tabCounts(items), [items]);
  const facets = [{ id: "all", label: t("ops.up.k.all"), count: counts.all }, ...TAB_KINDS.map((k) => ({ id: k, label: t(`ops.up.k.${k}`), count: counts[k] }))];
  const active: Tab = facets.some((f) => f.id === tab && (f.count > 0 || f.id === "all")) ? tab : "all";
  return (
    <>
      <PageHead
        title={t("nav.updates")}
        desc={t("ops.up.desc")}
        action={
          <button className="btn" onClick={recheck} disabled={loading}>
            <RefreshCw size={18} aria-hidden="true" className={loading ? "spin" : ""} />
            {loading ? t("ops.checking") : t("ops.up.recheck")}
          </button>
        }
      />
      {data && data.errors.length > 0 && <Alert tone="warn">{t("ops.up.errors", { list: data.errors.join(", ") })}</Alert>}
      <Card title={t("ops.up.available")}>
        <State
          loading={loading && !data}
          error={error}
          empty={!!data && items.length === 0}
          emptyState={{
            kind: "ok",
            icon: PackageCheck,
            title: t("empty.up.t"),
            desc: data ? t("ops.up.checked", { time: fmtTime(data.checked), pins: data.pins.length ? data.pins.join(", ") : t("ops.none") }) : undefined,
            action: { label: t("ops.up.recheck"), icon: RefreshCw, onClick: recheck, disabled: loading },
          }}
          onRetry={reload}
        >
          <FacetBar facets={facets} value={active} onChange={(id) => setTab(id as Tab)} label={t("ops.up.filter")} />
          {active === "lib" ? (
            <LibPanel items={items} q0={q0} onLibs={() => setPick("libs")} onPick={setPick} />
          ) : (
            <UpdateList key={active} tab={active} items={items} q0={q0} onPick={setPick} onPin={setPin} onOpenLibs={() => setTab("lib")} />
          )}
          {data && (
            <p className="small muted">
              {t("ops.up.checked", { time: fmtTime(data.checked), pins: data.pins.length ? data.pins.join(", ") : t("ops.none") })} {t("ops.up.pinExplain")}
            </p>
          )}
        </State>
      </Card>
      {pick && <UpgradeDialog pick={pick} items={items} onClose={() => setPick(null)} onDone={recheck} />}
      {pin && <PinDialog u={pin} onClose={() => setPin(null)} onDone={recheck} />}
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

function UpdateList({ tab, items, q0, onPick, onPin, onOpenLibs }: { tab: Tab; items: U[]; q0: string; onPick: (u: U) => void; onPin: (u: U) => void; onOpenLibs: () => void }) {
  const t = useT();
  const rows = useMemo(() => rowsFor(items, tab), [items, tab]);
  const lv = useListView(rows, (u) => `${u.name} ${u.from} ${u.to} ${u.kind} ${u.source}`, undefined, undefined, { q: q0 });
  const libs = bulkLibs(items);
  const libCount = libs.ok.length + libs.skipped.length;
  return (
    <>
      {tab === "newver" && <p className="small muted">{t("ops.up.nvHint")}</p>}
      <ListSearch lv={lv} label={t("ops.up.search")} hint={t("ops.up.searchHint")} />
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
                <button className="btn" onClick={onOpenLibs}>
                  {t("ops.up.libsOpen")}
                </button>
              </div>
            </li>
          )}
          {lv.view.rows.map((u) => {
            const page = originPage(u);
            const ap = actionPage(u);
            return (
              <li key={`${u.source}:${u.name}`} className="uprow">
                <div className="up-main">
                  <span className="mono up-name">{u.name}</span>
                  <span className="small muted block">
                    {t(`ops.up.k.${u.kind === "service" ? "app" : u.kind}`)} · {t(`ops.up.src.${u.source}`)}
                    {page && (
                      <>
                        {" · "}
                        <PageLink page={page} />
                      </>
                    )}
                  </span>
                  <div className="row">
                    {u.pinned && (
                      <span title={t("ops.up.pinExplain")}>
                        <Chip tone="warn">{t("ops.up.pin")}</Chip>
                      </span>
                    )}
                    {u.major && <Chip tone="bad">{majorApp(u) ? t("ops.up.majorOk") : t("ops.up.major")}</Chip>}
                    {u.major && <Notes u={u} />}
                    {!u.major && u.note && u.note !== "pinned" && u.note !== "bulk" && <Chip tone="mute">{t(`ops.up.n.${u.note}`)}</Chip>}
                    {u.kind === "panel" && !!u.behind && <Chip tone="mute">{t("ops.up.behind", { n: u.behind })}</Chip>}
                  </div>
                </div>
                <span className="mono up-ver">{u.kind === "newver" ? t("ops.up.available2", { to: u.to }) : `${u.from} → ${u.to}`}</span>
                <div className="up-act">
                  {u.upgradable ? (
                    <button className={u.kind === "newver" ? "btn btn-primary" : "btn"} onClick={() => onPick(u)}>
                      {u.kind === "newver" ? t("ops.up.install") : majorApp(u) ? t("ops.up.upgradeMajor") : t("ops.up.upgrade")}
                      <span className="sr"> {u.name}</span>
                    </button>
                  ) : u.kind === "panel" ? (
                    <code className="small">make deploy</code>
                  ) : ap ? (
                    <a className="btn" href={`#/${ap}`}>
                      {t("ops.up.openPage", { page: t(PAGE_KEY[ap] ?? "nav.updates") })}
                      <span className="sr"> {u.name}</span>
                    </a>
                  ) : (
                    <span className="small muted">{t("ops.up.manual")}</span>
                  )}
                  {canPin(u) && (
                    <button className="btn btn-sm" onClick={() => onPin(u)} title={t("ops.up.pinExplain")}>
                      {u.pinned ? t("ops.up.unpinBtn") : t("ops.up.pinBtn")}
                      <span className="sr"> {u.name}</span>
                    </button>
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

/** Pemakai pustaka yang sendiri punya pembaruan (bukan pustaka): memperbarui mereka ikut menaikkan pustaka itu. */
function upgradableUsers(u: U, items: readonly U[]): string[] {
  const outdated = new Set(items.filter((x) => x.kind !== "lib" && x.upgradable).map((x) => x.name));
  const users = u.used_by ?? [];
  return users.length > 0 && users.every((n) => outdated.has(n)) ? users : [];
}

function skipText(u: U, via: string[], t: ReturnType<typeof useT>): string {
  const reason = skipReason(u);
  if (reason === "major" && via.length > 0) return t("ops.up.skip.majorVia", { names: via.slice(0, 5).join(", ") });
  const head = reason === "blocked" ? t("ops.up.skip.blocked", { names: (u.blocked_by ?? []).join(", ") }) : majorLib(u) ? t("ops.up.skip.majorLib") : t(`ops.up.skip.${reason}`);
  return u.used_by?.length ? `${head}. ${t("ops.up.usedBy", { names: u.used_by.slice(0, 5).join(", ") })}` : `${head}.`;
}

function LibPanel({ items, q0, onLibs, onPick }: { items: U[]; q0: string; onLibs: () => void; onPick: (u: U) => void }) {
  const t = useT();
  const libs = bulkLibs(items);
  const lv = useListView(libs.ok, (u) => `${u.name} ${(u.used_by ?? []).join(" ")}`, undefined, undefined, { q: q0 });
  return (
    <div className="stack">
      <p className="small muted">{t("ops.up.libHint")}</p>
      {libs.ok.length > 0 ? (
        <div className="row">
          <button className="btn btn-primary" onClick={onLibs}>
            {t("ops.up.libAll", { n: libs.ok.length })}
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
                    {skipText(u, upgradableUsers(u, items), t)}
                  </p>
                </div>
                <div className="row">
                  <Notes u={u} />
                  {majorLib(u) && (
                    <button className="btn" onClick={() => onPick(u)}>
                      {t("ops.up.libUpgrade")}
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

/** Rencana lengkap dari server sebelum konfirmasi: semua yang berubah, termasuk yang tidak diminta. */
function PlanView({ target }: { target: string }) {
  const t = useT();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    get<Plan>(`/api/updates/plan?target=${encodeURIComponent(target)}`)
      .then((p) => live && setPlan(p))
      .catch((e) => live && setErr(errText(e)));
    return () => {
      live = false;
    };
  }, [target]);
  if (err) return <p className="alert alert-warn">{t("ops.up.plan.err", { msg: err })}</p>;
  if (!plan) return <p className="small muted" role="status">{t("ops.up.plan.loading")}</p>;
  const skippedPins = pinnedSkipped(plan);
  return (
    <div className="stack plan" role="status">
      <p className="small">
        <strong>{t("ops.up.plan.total", { n: planTotal(plan) })}</strong>
      </p>
      <Rows title={t("ops.up.plan.requested", { n: plan.requested.length })} rows={plan.requested} />
      <Rows title={t("ops.up.plan.pinned", { n: plan.pinned.length })} rows={plan.pinned} />
      <Rows title={t("ops.up.plan.dependents", { n: plan.dependents.length })} rows={plan.dependents} />
      <Rows title={t("ops.up.plan.restart", { n: plan.restart.length })} rows={plan.restart.map((name) => ({ name, from: "", to: "" }))} />
      {plan.skipped.length > 0 && (
        <p className="small muted">
          {t("ops.up.plan.skipped", {
            list: plan.skipped.map((s) => (s.reason === "blocked" ? `${s.name} (${t("ops.up.skip.blocked", { names: s.blocked_by.join(", ") })})` : `${s.name} (${t(`ops.up.skip.${s.reason}`)})`)).join("; "),
          })}
        </p>
      )}
      {skippedPins.length > 0 && <p className="small muted">{t("ops.up.plan.pinSkipped", { names: skippedPins.join(", ") })}</p>}
      <p className="small muted">{t("ops.up.plan.after")}</p>
    </div>
  );
}

function UpgradeDialog({ pick, items, onClose, onDone }: { pick: U | "libs"; items: U[]; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const libs = bulkLibs(items);
  const target = pick === "libs" ? "lib:all" : upTarget(pick);
  const nv = pick !== "libs" && pick.kind === "newver";
  const title = pick === "libs" ? t("ops.up.libTitle", { n: libs.ok.length }) : nv ? t("ops.up.nvTitle", { name: pick.name }) : t("ops.up.title", { name: pick.name });
  const plan = needsPlan(target, pick === "libs" ? "homebrew" : pick.source);
  return (
    <ConfirmDialog
      title={title}
      word={target}
      verb={nv ? t("ops.up.install") : t("ops.up.upgrade")}
      body={
        <div className="stack">
          {pick === "libs" ? (
            <p>{t("ops.up.libBody")}</p>
          ) : nv ? (
            <p>{t(pick.source === "mise" ? "ops.up.nvBodyMise" : "ops.up.nvBodyPhp", { name: pick.name, to: pick.to })}</p>
          ) : (
            <>
              <p>{t(pick.kind === "app" ? "ops.up.bodyApp" : "ops.up.body", { from: pick.from, to: pick.to })}</p>
              {pick.pinned && <p className="alert alert-warn">{t("ops.up.pinned")}</p>}
              {pick.note === "restart" && <p className="alert alert-warn">{pick.source === "npm" ? t("ops.up.restartApp") : t("ops.up.restartService")}</p>}
              {majorApp(pick) && (
                <p className="alert alert-warn">
                  {t(pick.source === "npm" ? "ops.up.majorApp" : "ops.up.majorTool", { from: pick.from, to: pick.to })} <Notes u={pick} />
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
          {plan && <PlanView target={target} />}
        </div>
      }
      onConfirm={async () => {
        try {
          const major = pick !== "libs" && (majorApp(pick) || majorLib(pick));
          const r = await post<{ job: number }>("/api/updates/apply", { target, confirm: target, allow_pinned: pick !== "libs" && pick.pinned, allow_major: major });
          trackJob(r.job, title, onDone);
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
