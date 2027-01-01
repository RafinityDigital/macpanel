import { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { useT } from "../i18n";
import { goTab } from "../route";
import { Alert, Card, Chip, EmptyState, PageHead, Skeleton, State, TabPanel, Tabs, usePoll } from "../ui";
import { Bars } from "../features/analytics/Bars";
import { ShareList } from "../features/analytics/ShareList";
import { country, num } from "../features/analytics/model";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { ActionNote } from "../features/ui/ActionNote";
import { Fold } from "../features/ui/Fold";
import { useNoteExpire } from "../features/ui/useExpire";
import { useRefocus } from "../features/ui/useRefocus";
import { AllowDialog } from "../features/waf/AllowDialog";
import { AutoCard } from "../features/waf/AutoCard";
import { BlockDialog } from "../features/waf/BlockDialog";
import { BodySites } from "../features/waf/BodySites";
import { BlocksCard, type Act } from "../features/waf/BlocksCard";
import { DamagedNote } from "../features/waf/DamagedNote";
import { EmergencyCard } from "../features/waf/EmergencyCard";
import { HistoryCard } from "../features/waf/HistoryCard";
import { ListsCard } from "../features/waf/ListsCard";
import { NumberCard } from "../features/waf/NumberCard";
import { PeriodPicker } from "../features/waf/PeriodPicker";
import { TestDialog } from "../features/waf/TestDialog";
import { VisitorsCard } from "../features/waf/VisitorsCard";
import { listed, openTo, ruleLabel, total, type Count, type Hit, type Mode, type Period, type Waf, type WafIP, type WafSite } from "../features/waf/model";

type Note = { tone: "ok" | "bad"; text: string; gone?: boolean } | null;
const TABS = ["ringkas", "blokir", "riwayat", "situs"] as const;
type Tab = (typeof TABS)[number];
const MODES = [["waf.mode.log", "waf.mode.logD"], ["waf.mode.block", "waf.mode.blockD"], ["waf.mode.off", "waf.mode.offD"]] as const;

export default function WafPage({ sub = "" }: { sub?: string }) {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<Waf>(`/api/waf?days=${days}`), 30000, [days]);
  const d = q.data;
  // Not the numbers of the period before while the new ones are on their way.
  const fresh = d?.days === days;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  useRefocus();
  const [block, setBlock] = useState<{ ip: string; sites: string[] } | null>(null);
  const [allow, setAllow] = useState("");
  const tab: Tab = TABS.find((x) => x === sub) ?? "ringkas";
  const act: Act = async (path, body, ok, gone, onFail) => {
    setBusy(true);
    setNote(null);
    try {
      await post(path, body);
      await q.reload();
      setNote({ tone: "ok", text: ok, gone });
      return true;
    } catch (e) {
      if (onFail) onFail(errText(e));
      else setNote({ tone: "bad", text: errText(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const late = d?.sites.filter((s) => s.covered === false) ?? [];
  return (
    <>
      <PageHead title={t("nav.waf")} desc={t("waf.desc")} action={tab === "situs" ? undefined : <PeriodPicker value={days} onChange={setDays} />} />
      <Tabs tabs={[{ id: "ringkas", label: t("waf.tab.sum") }, { id: "blokir", label: t("waf.tab.blocks") }, { id: "riwayat", label: t("guard.tab.hist") }, { id: "situs", label: t("waf.tab.sites") }]} value={tab} onChange={(id) => goTab(id === "ringkas" ? "#/waf" : `#/waf/${id}`)} label={t("waf.tabs")} />
      <TabPanel id={tab}>
        <div className="stack-l">
          <ActionNote note={note} focus={!!note?.gone} />
          {tab === "ringkas" && <EmergencyCard />}
          <State loading={q.loading && !d} error={q.error} stale={tab === "ringkas" ? fresh : !!d} onRetry={q.reload}>
            {d && !d.on && (
              <Card title={t("waf.off.title")} icon={ShieldAlert}>
                <div className="stack">
                  <p>{t("waf.off.body")}</p>
                  <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void act("/api/waf/install", {}, t("waf.installed"))}>{t("waf.install")}</button></div>
                </div>
              </Card>
            )}
            {d?.on && (
              <div className="stack-l">
                {d.damaged && <DamagedNote path={d.damaged} />}
                {late.length > 0 && (
                  <Alert tone="warn">
                    <span className="waf-late">
                      <span>{t("waf.late", { names: late.map((s) => s.name).join(", ") })}</span>
                      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act("/api/waf/install", {}, t("waf.lateDone"))}>{t("waf.lateFix")}</button>
                    </span>
                  </Alert>
                )}
                {tab === "ringkas" && (fresh ? <Overview d={d} busy={busy} onBlock={setBlock} onAllow={setAllow} /> : <Skeleton />)}
                {tab === "blokir" && (
                  <>
                    {d.auto && <AutoCard auto={d.auto} busy={busy} act={act} />}
                    <ListsCard />
                    {d.visitors && <VisitorsCard rows={d.visitors} busy={busy} onBlock={(v) => setBlock({ ip: v.ip, sites: v.sites })} onAllow={setAllow} />}
                    <BlocksCard d={d} busy={busy} act={act} />
                  </>
                )}
                {tab === "riwayat" && <HistoryCard days={days} />}
                {tab === "situs" && (
                  <>
                    <SitesCard d={d} busy={busy} act={act} />
                    <BodySites />
                    <Fold title={t("waf.how.title")}>
                      <div className="stack">
                        <p>{t("waf.how.1")}</p>
                        <p>{t("waf.how.5")}</p>
                        <p>{t("waf.how.2")}</p>
                        <p>{t("waf.how.3")}</p>
                        <p>{t("waf.how.4")}</p>
                      </div>
                    </Fold>
                  </>
                )}
              </div>
            )}
          </State>
        </div>
      </TabPanel>
      {block && d && <BlockDialog ip={block.ip} sites={block.sites} kept={openTo(d, block.ip)} onClose={() => setBlock(null)} onBlock={(what, sites) => act("/api/waf/ip", { action: "block", ip: what, sites }, t("waf.blocked", { ip: what }))} />}
      {allow && <AllowDialog ip={allow} onClose={() => setAllow("")} onGo={(ip) => { setAllow(""); void act("/api/waf/ip", { action: "allow", ip, sites: [] }, t("waf.allowed", { ip }), true); }} />}
    </>
  );
}

function Overview({ d, busy, onBlock, onAllow }: { d: Waf; busy: boolean; onBlock: (x: { ip: string; sites: string[] }) => void; onAllow: (ip: string) => void }) {
  const t = useT();
  const sum = total(d.by_rule);
  const n = (c: Count) => c.stopped + c.seen;
  const list = (rows: readonly Count[] = [], label: (name: string) => string, mono?: boolean) => ({ of: rows.reduce((a, r) => a + n(r), 0), rows: rows.slice(0, 8).map((r) => ({ key: r.name, name: label(r.name), n: n(r), mono })) });
  const paths = d.paths ?? [];
  const none = t("an.none");
  const all = sum.stopped + sum.seen;
  return (
    <>
      <Card title={t("waf.sum.title")} icon={ShieldCheck}>
        <div className="stack">
          <dl className="kpis waf-sum">
            <div><dt>{t("waf.sum.stopped")}</dt><dd>{num(sum.stopped)}</dd></div>
            <div><dt>{t("waf.sum.seen")}</dt><dd>{num(sum.seen)}</dd></div>
            {!!d.held && <div><dt>{t("waf.sum.held")}</dt><dd>{t("waf.sum.about", { n: num(d.held) })}</dd></div>}
          </dl>
          {all === 0 ? <EmptyState kind="ok" compact title={t("waf.none.t")} desc={t("waf.none.d")} /> : (
            <>
              {d.series && <Bars days={d.days} parts={[{ label: t("waf.sum.stopped"), tone: "bad" }, { label: t("waf.sum.seen"), tone: "soft" }]} rows={d.series.map((x) => ({ t: x.t, n: [x.stopped, x.seen] }))} />}
              <div className="grid2 an-grid part">
                <ShareList title={t("waf.byRule")} {...list(d.by_rule, ruleLabel)} none={none} />
                <ShareList title={t("waf.bySite")} {...list(d.by_site, (x) => x)} none={none} />
                <ShareList title={t("waf.byIp")} {...list(d.by_ip, (x) => x || t("waf.others"), true)} none={none} />
                <ShareList title={t("waf.byPath")} of={paths.reduce((a, x) => a + x.n, 0)} rows={paths.slice(0, 8).map((x) => ({ key: x.name, name: x.name || t("dev.traffic.otherPages"), n: x.n, mono: true }))} none={none} />
                <ShareList title={t("waf.byCountry")} {...list(d.by_country, (x) => country(x) || t("waf.noCountry"))} none={none} note={t("an.countryNote")} />
              </div>
              {d.detail_days !== undefined && d.days > d.detail_days && <p className="small muted">{t("waf.detail", { n: d.detail_days })}</p>}
            </>
          )}
        </div>
      </Card>
      <NumberCard />
      {d.recent.length > 0 && <Hits rows={d.recent} ips={d.ips} busy={busy} onBlock={onBlock} onAllow={onAllow} />}
    </>
  );
}

function Hits({ rows, ips, busy, onBlock, onAllow }: { rows: Hit[]; ips: WafIP[]; busy: boolean; onBlock: (x: { ip: string; sites: string[] }) => void; onAllow: (ip: string) => void }) {
  const t = useT();
  const lv = useListView<Hit>(rows, (r) => `${r.ip} ${r.site} ${ruleLabel(r.rule)} ${r.path} ${r.ua}`, 10, [
    { id: "stopped", label: t("waf.sum.stopped"), test: (r) => r.verdict !== "log" },
    { id: "log", label: t("waf.sum.seen"), test: (r) => r.verdict === "log" },
  ]);
  return (
    <Card title={t("waf.hits.title")}>
      <div className="stack">
        <FilterTabs lv={lv} label={t("dev.runs.filter")} />
        <ListSearch lv={lv} label={t("waf.hits.search")} />
        {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack waf-tbl">
              <caption className="sr">{t("waf.hits.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("waf.col.hit")}</th>
                  <th scope="col">{t("waf.col.result")}</th>
                  <th scope="col">{t("waf.col.site")}</th>
                  <th scope="col">{t("waf.k.ip")}</th>
                  <th scope="col" className="num">{t("waf.col.times")}</th>
                  <th scope="col">{t("waf.col.last")}</th>
                  <th scope="col"><span className="sr">{t("dev.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((r) => {
                  const onList = listed(ips, r.ip, r.site);
                  return (
                    <tr key={`${r.site} ${r.ip} ${r.rule} ${r.verdict} ${r.last}`}>
                      <th scope="row">{ruleLabel(r.rule)}<span className="mono small muted block wrap-any">{r.path}</span></th>
                      <td data-label={t("waf.col.result")}><Chip tone={r.verdict === "log" ? "warn" : "ok"}>{t(r.verdict === "log" ? "waf.v.log" : "waf.v.stopped")}</Chip></td>
                      <td data-label={t("waf.col.site")} className="wrap-any">{r.site}</td>
                      <td data-label={t("waf.k.ip")}>
                        <span className={r.ip ? "mono wrap-any" : ""}>{r.ip || t("waf.others")}</span>
                        {r.cc && <span className="small muted block">{country(r.cc)}</span>}
                        {onList && <span className="block"><Chip tone={onList === "deny" ? "bad" : "ok"}>{t(onList === "deny" ? "waf.hits.denied" : "waf.hits.allowed")}</Chip></span>}
                      </td>
                      <td data-label={t("waf.col.times")} className="num">{num(r.n)}</td>
                      <td data-label={t("waf.col.last")}>{fmtTime(r.last)}</td>
                      <td className="cell-end">{r.ip && !onList && r.rule === "list" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAllow(r.ip)}>{t("waf.allow")}<span className="sr"> {r.ip}</span></button>}{r.ip && !onList && r.rule !== "list" && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onBlock({ ip: r.ip, sites: [r.site] })}>{t("waf.block")}<span className="sr"> {r.ip}</span></button>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function SitesCard({ d, busy, act }: { d: Waf; busy: boolean; act: Act }) {
  const t = useT();
  const lv = useListView<WafSite>(d.sites, (s) => s.name, 10);
  const [testing, setTesting] = useState("");
  const save = (s: WafSite, body: object) => void act(`/api/sites/${s.name}/waf`, body, t("waf.site.saved", { name: s.name }));
  return (
    <Card title={t("waf.sites.title")}>
      <div className="stack">
        <p className="small muted">{t("waf.sites.help")}</p>
        <dl className="kv small">
          {MODES.map(([mode, what]) => <div key={mode}><dt>{t(mode)}</dt><dd>{t(what)}</dd></div>)}
        </dl>
        <p className="small muted">{t("waf.sites.start")}</p>
        <p className="small muted">{t("waf.sites.list")} <a href="#/waf/blokir">{t("waf.no.open")}</a></p>
        {d.sites.length === 0 && <EmptyState kind="start" compact title={t("waf.sites.none")} />}
        <ListSearch lv={lv} />
        <ul className="list">
          {lv.view.rows.map((s) => (
            <li key={s.name} className="list-row waf-site">
              <span className="row"><b className="wrap-any">{s.name}</b>{s.covered === false && <Chip tone="warn">{t("waf.uncovered")}</Chip>}</span>
              <span className="waf-set" role="group" aria-label={s.name}>
                <label><span className="small muted">{t("waf.mode")}</span>
                  <select value={s.mode} disabled={busy} onChange={(e) => save(s, { mode: e.target.value as Mode })}>
                    <option value="log">{t("waf.mode.log")}</option><option value="block">{t("waf.mode.block")}</option><option value="off">{t("waf.mode.off")}</option>
                  </select>
                </label>
                <label><span className="small muted">{t("waf.rate")}</span>
                  <select value={s.rate} disabled={busy || s.mode === "off"} onChange={(e) => save(s, { rate: Number(e.target.value) })}>
                    <option value={0}>{t("waf.rate.0")}</option>
                    {d.rates.map((r) => <option key={r} value={r}>{t("waf.rate.n", { n: r })}</option>)}
                  </select>
                </label>
                <label className="check"><input type="checkbox" checked={s.login} disabled={busy || s.mode === "off"} onChange={(e) => save(s, { login: e.target.checked })} /><span>{t("waf.login")}</span></label>
                <button type="button" className="btn" disabled={busy} onClick={() => setTesting(s.name)}>{t("guard.test")}<span className="sr"> {s.name}</span></button>
              </span>
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
      {testing && <TestDialog site={testing} act={act} onClose={() => setTesting("")} />}
    </Card>
  );
}
