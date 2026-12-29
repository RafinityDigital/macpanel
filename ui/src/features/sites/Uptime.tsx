import { useState, type CSSProperties } from "react";
import { HeartPulse } from "lucide-react";
import { get } from "../../api";
import { localeTag, useT } from "../../i18n";
import { fmtClock, fmtUptime } from "../../lib";
import { Card, Chip, EmptyState, State, usePoll } from "../../ui";
import { columnLabel, count, num } from "../analytics/model";
import { Pager, useListView } from "../list/ListTools";

// Icon: HeartPulse = whether the site is alive.

/** `pct` is null for a time that was not recorded. The server rounds it down, so 100 means that no check failed. */
interface Bar { t: number; pct: number | null; ok: number; fail: number }
/** `back`: when the site answered again; 0 = it is still down, -1 = nobody looked after `last`. `code` 0 = no answer. */
interface Outage { start: number; last: number; back: number; code: number }
export interface UptimeData { days: number; pct: number | null; ms: number | null; ok: number; fail: number; first: number; missing: number; bars: Bar[]; outages: Outage[]; outages_total: number }

const RANGES = [1, 7, 30, 90] as const;
type Range = (typeof RANGES)[number];
const EVERY = 60000; // the server checks once a minute

const pct = (p: number): string => `${p.toLocaleString(localeTag(), { maximumFractionDigits: 2 })}%`;

/** The striped part of a column. One failed check in a day must still be seen. */
const height = (b: Bar) => ({ "--f": `${Math.max(20, (100 * b.fail) / (b.ok + b.fail))}%` }) as CSSProperties;

/** Whether the site answered, from the checks that the panel makes once a minute. */
export function Uptime({ name }: { name: string }) {
  const t = useT();
  const [days, setDays] = useState<Range>(7);
  const q = usePoll(() => get<UptimeData>(`/api/sites/${name}/uptime?days=${days}`), EVERY, [name, days]);
  const d = q.data?.days === days ? q.data : null; // not the numbers of the period before while the new ones are on their way
  const label = (r: Range) => (r === 1 ? t("fmt.hour", { n: 24 }) : t("fmt.day", { n: r }));
  return (
    <Card
      title={t("up.title")}
      action={
        <div className="seg" role="group" aria-label={t("waf.period")}>
          {RANGES.map((r) => <button key={r} type="button" aria-pressed={days === r} className={days === r ? "on" : undefined} onClick={() => setDays(r)}>{label(r)}</button>)}
        </div>
      }
    >
      <State loading={!d} error={q.error} stale={!!d} empty={!!d && d.pct === null} emptyState={{ kind: "start", compact: true, icon: HeartPulse, title: t(d?.first ? "up.gap.t" : "up.new.t"), desc: t(d?.first ? "up.gap.d" : "up.new.d") }} onRetry={q.reload}>
        {d && d.pct !== null && <Report d={d} total={d.pct} />}
      </State>
    </Card>
  );
}

function Report({ d, total }: { d: UptimeData; total: number }) {
  const t = useT();
  const every = Math.ceil(d.bars.length / 7); // room for seven labels on a phone
  const seen = { ok: d.bars.some((b) => b.pct === 100), bad: d.fail > 0, none: d.bars.some((b) => b.pct === null) };
  return (
    <div className="stack">
      <dl className="kpis up-kpis">
        <div><dt>{t("up.pct")}</dt><dd>{pct(total)}</dd></div>
        <div><dt>{t("dev.traffic.avg")}</dt><dd>{d.ms === null ? "-" : `${num(d.ms)} ms`}</dd></div>
        <div><dt>{t("up.outages")}</dt><dd>{num(d.outages_total)}</dd></div>
      </dl>
      <div className="stack-tight">
        <ul className={`cols up-cols${d.bars.length > 31 ? " up-many" : ""}`}>
          {d.bars.map((b, i) => {
            const kind = b.pct === null ? "none" : b.fail > 0 ? "bad" : "ok";
            const text = `${columnLabel(b.t, d.days)}: ${b.pct === null ? t("up.none") : b.fail > 0 ? t("up.bar", { pct: pct(b.pct), n: count(b.fail), of: num(b.ok + b.fail) }) : pct(b.pct)}`;
            return (
              <li key={b.t} title={text}>
                <span className="sr">{text}</span>
                <span className={`up-bar up-${kind}`} style={kind === "bad" ? height(b) : undefined} aria-hidden="true" />
                <span className="cols-x" aria-hidden="true">{i % every === 0 ? columnLabel(b.t, d.days) : ""}</span>
              </li>
            );
          })}
        </ul>
        <ul className="legend up-legend">
          {seen.ok && <li><span className="up-bar up-ok" aria-hidden="true" />{t("up.key.ok")}</li>}
          {seen.bad && <li><span className="up-bar up-bad" aria-hidden="true" />{t("up.key.bad")}</li>}
          {seen.none && <li><span className="up-bar up-none" aria-hidden="true" />{t("up.key.none")}</li>}
        </ul>
      </div>
      <p className="small muted">
        {t("up.how")}
        {d.first > d.bars[0].t && <> {t("up.since", { at: fmtClock(d.first, true) })}</>}
        {d.missing > 0 && <> {t("up.missing", { time: d.missing < 48 ? t("fmt.hour", { n: d.missing }) : t("fmt.day", { n: Math.floor(d.missing / 24) }) })}</>}
      </p>
      <h3 className="h3">{t("up.last")}</h3>
      {d.outages.length > 0
        ? <Outages rows={d.outages} total={d.outages_total} />
        : <EmptyState kind="ok" compact title={t("up.calm.t")} desc={d.fail > 0 ? t("up.calm.single", { n: count(d.fail) }) : undefined} />}
    </div>
  );
}

const sameDay = (a: number, b: number): boolean => new Date(a * 1000).toDateString() === new Date(b * 1000).toDateString();

function Outages({ rows, total }: { rows: readonly Outage[]; total: number }) {
  const t = useT();
  const lv = useListView<Outage>(rows, (o) => String(o.start), 5);
  return (
    <div className="stack">
      <ul className="list">
        {lv.view.rows.map((o) => {
          const end = o.back > 0 ? o.back : o.last;
          const from = fmtClock(o.start, true);
          const to = fmtClock(end, !sameDay(o.start, end));
          return (
            <li key={o.start} className="list-row up-row">
              <span>{o.back === 0 ? t("up.from", { from }) : t(o.back > 0 ? "up.range" : "up.lost", { from, to })} <span className="small muted nowrap">({fmtUptime(end - o.start)})</span></span>
              <span className="row">
                {o.back === 0 && <Chip tone="bad">{t("up.now")}</Chip>}
                <Chip>{o.code ? t("dev.site.httpErr", { code: o.code }) : t("dev.site.noReply")}</Chip>
              </span>
            </li>
          );
        })}
      </ul>
      <Pager lv={lv} />
      {total > rows.length && <p className="small muted">{t("up.more", { n: rows.length, total: num(total) })}</p>}
    </div>
  );
}
