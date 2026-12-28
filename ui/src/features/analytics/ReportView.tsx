import type { ReactNode } from "react";
import { fmtTime } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { isOperator } from "../../role";
import { Card, Chip } from "../../ui";
import { FilterTabs, ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { Bars } from "./Bars";
import { ShareList } from "./ShareList";
import { agentName, change, count, country, nameOf, num, type By, type PageCount, type Report, type Request, type SiteCount } from "./model";
import { ruleLabel } from "../waf/model";

/** The statistics of one site, or of all sites together when `d.sites` is filled. */
export function ReportView({ d }: { d: Report }) {
  const t = useT();
  const plain = d.plain ?? 0;
  // An older version did not count page views, so a period before that has next to none of them and every change would look enormous.
  const viewsBefore = d.since > 0 && d.since <= (d.series[0]?.t ?? 0) - d.days * 86400;
  const by = (kind: By, title: string, none: string, note?: string, of?: number) => (
    <ShareList title={title} none={none} note={note} of={of} rows={d.by[kind].map((x) => ({ key: x.name, name: nameOf(kind, x.name), n: x.n }))} />
  );
  const none = t("an.none");
  return (
    <div className="stack-l">
      <Card title={t("an.visits")}>
        <div className="stack">
          <dl className="kpis an-kpis">
            <Kpi label={t("an.views")} value={num(d.views)}><Change now={d.before?.views_now} was={viewsBefore ? d.before?.views : undefined} days={d.days} /></Kpi>
            <Kpi label={t("dev.traffic.visitors")} value={num(d.visitors)} />
            <Kpi label={t("dev.traffic.requests")} value={num(d.requests)}><Change now={d.before?.requests_now} was={d.before?.requests} days={d.days} /></Kpi>
            <Kpi label={t("dev.traffic.sent")} value={fmtBytes(d.bytes)} />
            <Kpi label={t("dev.traffic.avg")} value={`${num(d.avg_ms)} ms`} />
            <Kpi label={t("dev.traffic.e4")} value={num(d.e4)} />
            <Kpi label={t("dev.traffic.e5")} value={num(d.e5)} bad={d.e5 > 0} />
          </dl>
          <h3 className="h3">{t(d.days === 1 ? "an.per.hour" : d.days === 90 ? "an.per.week" : d.days === 365 ? "an.per.month" : "an.per.day")}</h3>
          <Bars days={d.days} parts={[{ label: t("an.views"), tone: "main" }, { label: t("an.otherReq"), tone: "soft" }]} rows={d.series.map((x) => ({ t: x.t, n: [x.views, x.req - x.views] }))} />
          <p className="small muted">{t("an.note")}{d.blocked > 0 && <> {t("dev.traffic.blocked", { n: count(d.blocked) })} {!isOperator() && <a href="#/waf">{t("dev.traffic.openWaf")}</a>}</>}</p>
          {d.days > d.detail_days && <p className="small muted">{t("an.detail", { n: d.detail_days })}</p>}
          {(d.since === 0 || plain > 0) && <p className="small muted">{d.since === 0 ? t("an.sinceNow") : t("an.plain", { n: count(plain) })}</p>}
        </div>
      </Card>
      {d.sites.length > 0 && <SitesTable rows={d.sites} />}
      <Card title={t("an.what")}>
        <div className="grid2 an-grid">
          <Pages title={t("dev.traffic.topPages")} rows={d.pages} value={(p) => num(p.views || p.n)} none={none} />
          <Pages title={t("dev.traffic.slow")} rows={d.slow} value={(p) => `${num(p.avg_ms)} ms`} none={t("dev.traffic.slowNone")} />
          <Pages title={t("dev.traffic.failing")} rows={d.failing} value={(p) => num(p.e5)} none={t("dev.traffic.failingNone")} />
          {by("status", t("an.status"), none, undefined, d.requests)}
        </div>
      </Card>
      <Card title={t("an.who")}>
        <div className="grid2 an-grid">
          {by("from", t("an.from"), t("an.fromNone"), t("an.fromNote"))}
          {by("country", t("an.country"), t("an.countryNone"), t("an.countryNote"))}
          {by("browser", t("an.browser"), t("an.viewNone"))}
          {by("system", t("an.system"), t("an.viewNone"))}
          {by("device", t("an.device"), t("an.viewNone"))}
          <ShareList title={t("dev.traffic.topIps")} none={none} of={d.requests} rows={d.ips.map((x) => ({ key: x.ip, name: x.ip || t("waf.others"), n: x.n, mono: true }))} />
          {by("who", t("an.botShare"), none, t("an.botNote"))}
          {by("bot", t("an.bots"), t("an.botsNone"))}
        </div>
      </Card>
      {d.recent.length > 0 && <Recent rows={d.recent} all={d.sites.length > 0} />}
    </div>
  );
}

function Kpi({ label, value, bad, children }: { label: string; value: string; bad?: boolean; children?: ReactNode }) {
  return <div><dt>{label}</dt><dd className={bad ? "bad" : undefined}>{value}</dd>{children}</div>;
}

function Change({ now, was, days }: { now?: number; was?: number; days: number }) {
  const t = useT();
  const c = now === undefined || was === undefined ? null : change(now, was);
  if (c === null) return null;
  return <p className="small muted">{t(days === 1 ? "an.vsYesterday" : "an.vsBefore", { p: `${c > 0 ? "+" : ""}${num(c)}%` })}</p>;
}

function Pages({ title, rows, value, none }: { title: string; rows: readonly PageCount[]; value: (p: PageCount) => string; none: string }) {
  const t = useT();
  return (
    <div className="stack-tight">
      <h3 className="h3">{title}</h3>
      {rows.length === 0 && <p className="small muted">{none}</p>}
      <ul className="list">{rows.map((p) => <li key={p.path} className="list-row hit-row"><span className="mono">{p.path || t("dev.traffic.otherPages")}</span><span className="mono">{value(p)}</span></li>)}</ul>
    </div>
  );
}

function SitesTable({ rows }: { rows: readonly SiteCount[] }) {
  const t = useT();
  const lv = useListView<SiteCount>(rows, (s) => s.site, 10);
  return (
    <Card title={t("an.sites")}>
      <div className="stack">
        <ListSearch lv={lv} />
        {lv.view.rows.length === 0 ? <ListEmpty lv={lv} compact /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack an-tbl">
              <caption className="sr">{t("an.sites")}</caption>
              <thead><tr><th scope="col">{t("an.site")}</th><th scope="col">{t("an.views")}</th><th scope="col">{t("an.visitors")}</th><th scope="col">{t("dev.traffic.requests")}</th><th scope="col">{t("dev.traffic.sent")}</th><th scope="col">{t("an.e5")}</th><th scope="col">{t("waf.sum.stopped")}</th></tr></thead>
              <tbody>
                {lv.view.rows.map((s) => (
                  <tr key={s.site}>
                    <th scope="row"><a className="row-link wrap-any" href={`#/website/${s.site}/trafik`}>{s.site}</a></th>
                    <td className="mono" data-label={t("an.views")}>{num(s.views)}</td>
                    <td className="mono" data-label={t("an.visitors")}>{num(s.visitors)}</td>
                    <td className="mono" data-label={t("dev.traffic.requests")}>{num(s.req)}</td>
                    <td className="mono" data-label={t("dev.traffic.sent")}>{fmtBytes(s.bytes)}</td>
                    <td className={`mono ${s.e5 ? "bad" : ""}`} data-label={t("an.e5")}>{num(s.e5)}</td>
                    <td className="mono" data-label={t("waf.sum.stopped")}>{num(s.blocked)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager lv={lv} />
      </div>
    </Card>
  );
}

function Recent({ rows, all }: { rows: readonly Request[]; all: boolean }) {
  const t = useT();
  const lv = useListView<Request>(rows, (r) => `${r.site} ${r.ip} ${r.path} ${r.s} ${r.agent} ${country(r.cc)}`, 10, [
    { id: "human", label: t("an.who.human"), test: (r) => !r.bot && !r.rule },
    { id: "bot", label: t("an.who.bot"), test: (r) => r.bot && !r.rule },
    { id: "failed", label: t("an.f.failed"), test: (r) => r.s >= 400 && !r.rule },
    { id: "stopped", label: t("waf.sum.stopped"), test: (r) => !!r.rule },
  ]);
  return (
    <Card title={t("an.recent")}>
      <div className="stack">
        <p className="small muted">{t("an.recentHelp")}</p>
        <FilterTabs lv={lv} label={t("list.filter")} />
        <ListSearch lv={lv} label={t("an.recentSearch")} />
        {lv.view.rows.length === 0 && <ListEmpty lv={lv} compact />}
        <ul className="list">
          {lv.view.rows.map((r, i) => (
            <li key={`${r.t} ${r.ip} ${r.path} ${i}`} className="list-row an-req">
              <span className="stack-tight">
                <span className="mono small wrap-any">{r.m} {r.path}</span>
                <span className="small muted wrap-any">{[all ? r.site : "", r.ip, r.cc && country(r.cc), agentName(r.agent), fmtTime(r.t)].filter(Boolean).join(" · ")}</span>
              </span>
              <span className="row">
                {r.rule && <Chip tone="bad">{ruleLabel(r.rule)}</Chip>}
                <Chip tone={r.s >= 500 ? "bad" : r.s >= 400 ? "warn" : "ok"}>{String(r.s)}</Chip>
                <span className="mono small muted">{num(r.ms)} ms</span>
              </span>
            </li>
          ))}
        </ul>
        <Pager lv={lv} />
      </div>
    </Card>
  );
}
