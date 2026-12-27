import { useState } from "react";
import { ChartColumn } from "lucide-react";
import { get } from "../../api";
import { isOperator } from "../../role";
import { fmtBytes, fmtClock } from "../../lib";
import { localeTag, useT } from "../../i18n";
import { Alert, Card, State, usePoll } from "../../ui";
import { PeriodPicker } from "../waf/PeriodPicker";
import type { Period } from "../waf/model";
import type { SiteTraffic, TrafficPage } from "./types";

/** Visits of one site, added up by the panel from the nginx log. */
export function Traffic({ name }: { name: string }) {
  const t = useT();
  const [days, setDays] = useState<Period>(7);
  const q = usePoll(() => get<SiteTraffic>(`/api/sites/${name}/traffic?days=${days}`), 30000, [name, days]);
  const d = q.data;
  const n = (x: number) => x.toLocaleString(localeTag());
  return (
    <Card title={t("dev.traffic.title")} action={<PeriodPicker value={days} onChange={setDays} />}>
      {d && !d.on && <Alert tone="warn">{t("dev.traffic.off")} {isOperator() ? t("nav.waf") : <a href="#/waf">{t("nav.waf")}</a>}</Alert>}
      <State loading={q.loading && !d} error={q.error} stale={!!d} empty={!!d && d.requests === 0 && d.blocked === 0} emptyState={{ kind: "start", compact: true, icon: ChartColumn, title: t(d?.first ? "dev.traffic.noneNow" : "dev.traffic.none"), desc: t("empty.traffic.d") }} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <dl className="kpis">
              <div><dt>{t("dev.traffic.requests")}</dt><dd>{n(d.requests)}</dd></div>
              <div><dt>{t("dev.traffic.visitors")}</dt><dd>{n(d.visitors)}</dd></div>
              <div><dt>{t("dev.traffic.sent")}</dt><dd>{fmtBytes(d.bytes)}</dd></div>
              <div><dt>{t("dev.traffic.avg")}</dt><dd>{n(d.avg_ms)} ms</dd></div>
              <div><dt>{t("dev.traffic.e4")}</dt><dd>{n(d.e4)}</dd></div>
              <div><dt>{t("dev.traffic.e5")}</dt><dd className={d.e5 ? "bad" : undefined}>{n(d.e5)}</dd></div>
            </dl>
            <h3 className="h3">{t(days === 1 ? "dev.traffic.perHour" : "dev.traffic.perDay")}</h3>
            <Columns d={d} />
            <div className="grid2">
              <Pages title={t("dev.traffic.topPages")} rows={d.pages} value={(p) => n(p.n)} />
              <Pages title={t("dev.traffic.slow")} rows={d.slow} value={(p) => `${n(p.avg_ms)} ms`} none={t("dev.traffic.slowNone")} />
              <Pages title={t("dev.traffic.failing")} rows={d.failing} value={(p) => n(p.e5)} none={t("dev.traffic.failingNone")} />
              <div><h3 className="h3">{t("dev.traffic.topIps")}</h3><ul className="list">{d.ips.map((x) => <li key={x.ip} className="list-row hit-row"><span className="mono">{x.ip || t("waf.others")}</span><span className="mono">{n(x.n)}</span></li>)}</ul></div>
            </div>
            <p className="small muted">{t("dev.traffic.note")}{d.blocked > 0 && <> {t("dev.traffic.blocked", { n: d.blocked })} {!isOperator() && <a href="#/waf">{t("dev.traffic.openWaf")}</a>}</>}</p>
          </div>
        )}
      </State>
    </Card>
  );
}

function Pages({ title, rows, value, none }: { title: string; rows: TrafficPage[]; value: (p: TrafficPage) => string; none?: string }) {
  const t = useT();
  return (
    <div>
      <h3 className="h3">{title}</h3>
      {rows.length === 0 && none && <p className="small muted">{none}</p>}
      <ul className="list">{rows.map((p) => <li key={p.path} className="list-row hit-row"><span className="mono">{p.path || t("dev.traffic.otherPages")}</span><span className="mono">{value(p)}</span></li>)}</ul>
    </div>
  );
}

function Columns({ d }: { d: SiteTraffic }) {
  const t = useT();
  const max = Math.max(1, ...d.series.map((x) => x.req));
  const label = (at: number) => (d.days === 1 ? fmtClock(at, false) : new Date(at * 1000).toLocaleDateString(localeTag(), { day: "numeric", month: "short" }));
  const every = Math.ceil(d.series.length / 7); // room for seven labels on a phone
  return (
    <ul className="cols">
      {d.series.map((x, i) => {
        const text = t("dev.traffic.col", { time: label(x.t), n: x.req, e: x.e5 });
        return (
          <li key={x.t} title={text}>
            <span className="sr">{text}</span>
            <span className="cols-bar" aria-hidden="true"><span style={{ height: `${(x.req / max) * 100}%` }} /></span>
            <span className="cols-x" aria-hidden="true">{i % every === 0 ? label(x.t) : ""}</span>
          </li>
        );
      })}
    </ul>
  );
}
