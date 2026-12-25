import { heroOf, readBad, todoOf } from "../features/overview/hero";
import ExtraVolumes from "../features/volumes/ExtraVolumes";
import { Activity, Boxes, ChevronRight, Cpu, Database, Download, Globe, HardDrive, MemoryStick, Monitor, Network, Server, Timer } from "lucide-react";
import { get } from "../api";
import { CountUp, LineChart, RangePicker, Ring, Sparkline, toneOf } from "../charts";
import { serviceView, useAlerts, useMetrics, useServices, useSystem } from "../data";
import { fmtAgo, fmtBytes, fmtMem, fmtRate, fmtUptime, type RangeKey } from "../lib";
import { Card, Chip, Mark, State, usePoll } from "../ui";
import { alertDetail, alertTitle } from "../serverText";
import HealthCard from "../features/hardware/HealthCard";
import MemBreakdown from "../features/overview/MemBreakdown";
import { CpuDetail, MemTop, NetHourTotals, physSeries } from "../features/overview/KpiDetail";
import StartCard from "../features/setup/StartCard";
import { useState } from "react";
import { decimalSep, useT } from "../i18n";
import { ScrollRow } from "../tabicons";

/** The items written in the hero; the rest are in the Alerts menu. */
const TODO_MAX = 4;

/** null = not read yet. A real zero and a failed read must not look the same. */
interface Counts {
  sites: { on: number; n: number } | null;
  db: number | null;
  tasks: { w: number; j: number } | null;
  php: number | null;
}

async function loadCounts(): Promise<Counts> {
  const [s, d, p, w, j] = await Promise.allSettled([get<any>("/api/sites"), get<any>("/api/db"), get<any>("/api/php"), get<any>("/api/tasks/worker"), get<any>("/api/tasks/job")]);
  const v = <T,>(r: PromiseSettledResult<T>): any => (r.status === "fulfilled" ? r.value : null);
  const sites = v(s)?.sites?.filter((x: any) => !x.system);
  const db = v(d)?.databases;
  const sys: string[] = v(d)?.system ?? ["dev"];
  return {
    sites: sites ? { on: sites.filter((x: any) => x.enabled).length, n: sites.length } : null,
    // The server's own databases are not counted, same as the number on the Databases page.
    db: db ? [...(db.mariadb ?? []), ...(db.mysql ?? []), ...(db.pgsql ?? [])].filter((n: string) => !sys.includes(n)).length : null,
    tasks: v(w)?.tasks && v(j)?.tasks ? { w: v(w).tasks.length, j: v(j).tasks.length } : null,
    php: v(p)?.php ? v(p).php.filter((x: any) => x.installed).length : null,
  };
}

export default function Overview() {
  const t = useT();
  const sys = useSystem();
  const svc = useServices();
  const [range, setRange] = useState<RangeKey>("1h");
  const met = useMetrics(range);
  const spark = useMetrics("1h");
  const counts = usePoll(loadCounts, 60000);

  const services = svc.data?.services ?? [];
  const { kind: heroKind, bad, off, running, total } = heroOf(services);
  const si = sys.data;
  const hasSample = !!si && si.sample_at > 0;
  const nets = si?.nets ?? [];
  // The main numbers come only from physical network interfaces: Tailscale traffic also passes there (encrypted), so adding utun would count it twice.
  const phys = nets.filter((n) => !n.ip.startsWith("100."));
  const rx = phys.reduce((a, n) => a + n.rx_bps, 0);
  const tx = phys.reduce((a, n) => a + n.tx_bps, 0);
  const now = Math.floor(Date.now() / 1000);
  const netHour = physSeries(spark.data?.nets);
  const netPeak = netHour.rx.reduce((m, p) => Math.max(m, p[1]), 0);

  // Without the list of services nothing can be declared "all running".
  const unknown = !svc.data;
  const alerts = useAlerts();
  // The title answers "is my server healthy": services alone are not enough, a full disk or a site that is down must be readable here too.
  const todo = todoOf(bad, alerts.data?.alerts ?? []);
  const hidden = readBad(alerts.data?.alerts ?? []);
  const none = heroKind === "none";
  const tone = unknown ? "warn" : todo.length ? todo[0].tone : none ? "warn" : "ok";
  const heroLoading = (svc.loading && !svc.data) || (sys.loading && !sys.data) || (alerts.loading && !alerts.data);
  const hero = heroLoading ? (
    <section className="hero" aria-label={t("ov.hero.aria")} role="status" aria-busy="true">
      <span className="sr">{t("state.loading")}</span>
      <div aria-hidden="true" className="sk-hero">
        <span className="sk sk-title" />
        <span className="sk sk-line" style={{ width: "70%" }} />
      </div>
      <div aria-hidden="true" className="sk-hero-facts">
        {[0, 1, 2].map((i) => <span key={i} className="sk sk-fact" />)}
      </div>
    </section>
  ) : (
    <section className={`hero ${tone === "bad" ? "hero-bad" : ""}`} aria-label={t("ov.hero.aria")}>
      <div>
        <h1 className="hero-title">
          <Mark tone={tone} />
          {unknown ? t("manage.ov.unknown") : todo.length ? t("ov.todo", { n: todo.length }) : none ? t("ov.nosvc") : heroKind === "chosen" ? t("ov.chosenok") : heroKind === "core" ? t("ov.coreok") : t("ov.allok")}
        </h1>
        <p className="hero-sub">
          {unknown ? t("manage.ov.unknownBody", { err: svc.error }) : none ? t("ov.nosvc.d") : t("ov.running", { running, total, host: si?.host ?? t("common.thisMac") }) + (off.length ? " " + t(heroKind === "core" ? "ov.optOff" : "ov.off", { names: off.map((b) => b.label).join(", ") }) : "")}
        </p>
        {todo.length > 0 && (
          <ul className="hero-todo" aria-label={t("ov.todo.aria")}>
            {todo.slice(0, TODO_MAX).map((x) => {
              const detail = x.alert ? alertDetail(x.alert) : t("ov.todo.start");
              return (
                <li key={x.id}>
                  <a href={x.href}>
                    <Mark tone={x.tone} />
                    <span><b>{x.alert ? alertTitle(x.alert) : t("ov.todo.svc", { name: x.name ?? "" })}</b>{detail && <> <span className="hero-det">{detail}</span></>}</span>
                    <ChevronRight size={16} aria-hidden="true" />
                  </a>
                </li>
              );
            })}
          </ul>
        )}
        {todo.length > TODO_MAX && <p className="hero-more">{t("ov.todo.more", { n: todo.length - TODO_MAX })}</p>}
        {hidden > 0 && <p className="hero-more">{t("ov.todo.read", { n: hidden })}</p>}
      </div>
      <dl className="hero-facts">
        <div>
          <dt>{t("ov.uptime")}</dt>
          <dd>{si?.boot ? fmtUptime(now - si.boot) : t("fmt.na")}</dd>
        </div>
        <div>
          <dt>{t("ov.tailnet")}</dt>
          <dd className="mono">{si ? si.tailnet_ip || t("ov.notconn") : t("fmt.na")}</dd>
        </div>
        <div>
          <dt>{t("ov.load")}</dt>
          <dd>{hasSample ? si!.load[0].toFixed(2).replace(".", decimalSep()) : t("fmt.na")}</dd>
        </div>
      </dl>
    </section>
  );

  const tiles = [
    { href: "#/website", icon: Globe, label: t("nav.websites"), ds: t("ov.tile.web"), chip: counts.data?.sites ? (counts.data.sites.n ? t("ov.chip.sites", counts.data.sites) : t("ov.chip.nosites")) : "" },
    { href: "#/aplikasi", icon: Server, label: t("nav.apps"), ds: t("ov.tile.apps"), chip: svc.data ? t("ov.chip.running", { r: running, t: total }) : "" },
    { href: "#/database", icon: Database, label: t("nav.databases"), ds: t("ov.tile.db"), chip: counts.data?.db != null ? t("ov.chip.projects", { n: counts.data.db }) : "" },
    { href: "#/tugas", icon: Timer, label: t("nav.tasks"), ds: t("ov.tile.tasks"), chip: counts.data?.tasks ? t("ov.chip.tasks", counts.data.tasks) : "" },
    { href: "#/runtime", icon: Boxes, label: t("nav.runtimes"), ds: t("ov.tile.rt"), chip: counts.data?.php != null ? t("ov.chip.php", { n: counts.data.php }) : "" },
    { href: "#/pembaruan", icon: Download, label: t("nav.updates"), ds: t("ov.tile.upd"), chip: "" },
  ];

  return (
    <>
      <StartCard />
      {hero}
      <nav aria-label={t("ov.quick")}>
        <ScrollRow className="qa" role="list" activeKey="" prevLabel={t("ov.quick.prev")} nextLabel={t("ov.quick.next")}>
          {tiles.map((tile) => (
            <div role="listitem" key={tile.href}>
              <a className="qa-item" href={tile.href} title={tile.ds}>
                <span className="qa-ic">
                  <tile.icon size={18} aria-hidden="true" />
                </span>
                <span className="qa-txt">
                  <b>{tile.label}</b>
                  <span className="qa-st">{tile.chip || tile.ds}</span>
                </span>
              </a>
            </div>
          ))}
        </ScrollRow>
      </nav>
      <State loading={sys.loading && !sys.data} skeleton="cards" error={sys.error} stale={!!si} onRetry={sys.reload}>
        {si && (
          <ul className="kpis" aria-label={t("ov.res")}>
            <li className="card kpi">
              <h2 className="kpi-h"><Cpu size={16} aria-hidden="true" /> CPU</h2>
              <div className="kpi-body">
                <Ring pct={hasSample ? si.cpu : null} label={t("ov.cpu.used")} tone={toneOf(hasSample ? si.cpu : null)} />
                <div>
                  <p className="big">{hasSample ? <CountUp value={si.cpu} decimals={0} suffix="%" /> : t("fmt.na")}</p>
                  <p className="small muted">{t("ov.cores", { n: si.cores })}</p>
                </div>
              </div>
              <CpuDetail load={si.load} cores={si.cores} top={si.top} />
              <div className="kpi-foot">
                <Sparkline pts={spark.data?.cpu ?? []} label={t("ov.cpu.hour")} />
              </div>
            </li>
            <li className="card kpi">
              <h2 className="kpi-h"><MemoryStick size={16} aria-hidden="true" /> {t("ov.mem")}</h2>
              <div className="kpi-body">
                <Ring pct={hasSample ? si.mem : null} label={t("ov.mem.used")} tone={toneOf(hasSample ? si.mem : null)} />
                <div>
                  <p className="big">{hasSample ? <CountUp value={si.mem} decimals={0} suffix="%" /> : t("fmt.na")}</p>
                  <p className="small muted">{t("ov.mem.of", { size: fmtMem(si.mem_total) })}</p>
                </div>
              </div>
              <MemBreakdown d={si.mem_detail} total={si.mem_total} />
              <MemTop top={si.top_mem} />
              <div className="kpi-foot">
                <Sparkline pts={spark.data?.mem ?? []} label={t("ov.mem.hour")} />
              </div>
            </li>
            <li className="card kpi">
              <h2 className="kpi-h"><HardDrive size={16} aria-hidden="true" /> {t("ov.disk")}</h2>
              <div className="kpi-body">
                <Ring pct={si.disk_total ? si.disk : null} label={t("ov.disk.used")} tone={toneOf(si.disk)} />
                <div>
                  <p className="big">{si.disk_total ? <CountUp value={si.disk} decimals={0} suffix="%" /> : t("fmt.na")}</p>
                  <p className="small muted">{t("ov.disk.usedOf", { total: fmtBytes(si.disk_total) })}</p>
                  <p className="small muted">{t("ov.disk.free", { size: fmtBytes(si.disk_free) })}</p>
                  {(si.disk_purgeable ?? 0) > 100e6 && (
                    <p className="small muted">{t("ov.disk.purgeable", { size: fmtBytes(si.disk_purgeable ?? 0), total: fmtBytes(si.disk_free + (si.disk_purgeable ?? 0)) })}</p>
                  )}
                </div>
              </div>
              {si.disk >= 85 && <p className="callout"><span>{t("system.ov.diskFull")} <a href="#/sistem/disk">{t("system.ov.diskOpen")}</a></span></p>}
              <ExtraVolumes volumes={si.volumes} />
            </li>
            <li className="card kpi">
              <h2 className="kpi-h"><Network size={16} aria-hidden="true" /> {t("ov.net")}</h2>
              {nets.length === 0 ? (
                <p className="small muted">{t("ov.net.none")}</p>
              ) : (
                <>
                  <p className="big">{fmtRate(rx)}</p>
                  <p className="small muted">{t("ov.net.now", { tx: fmtRate(tx) })}</p>
                  <ul className="kpi-rows">
                    {nets.map((n) => (
                      <li key={n.iface}>
                        <span>{n.label}</span>
                        <span className="mono">↓{fmtRate(n.rx_bps)} ↑{fmtRate(n.tx_bps)}</span>
                      </li>
                    ))}
                  </ul>
                  {netHour.rx.length > 1 && <NetHourTotals totalRx={netHour.totalRx} totalTx={netHour.totalTx} peak={netPeak} />}
                </>
              )}
              <div className="kpi-foot">
                {netHour.rx.length > 1 && <Sparkline pts={netHour.rx} hi={netPeak || 1} label={t("ov.net.hour")} />}
                <a className="small" href="#/pantau">{t("ov.net.hist")}</a>
              </div>
            </li>
          </ul>
        )}
      </State>

      <div className="split">
        <div className="stackc">
          <Card title={<><Activity size={18} className="icon" aria-hidden="true" /> {t("ov.busy")}</>} action={<RangePicker value={range} onChange={setRange} />}>
          <State loading={met.loading && !met.data} skeleton="chart" error={met.error} stale={!!met.data} onRetry={met.reload}>
            {met.data && (
              <LineChart
                title={t("ov.chart.title")}
                rangeKey={range}
                domain={[0, 100]}
                tickFmt={(v) => `${Math.round(v)}%`}
                series={[
                  { key: "cpu", label: "CPU", pts: met.data.cpu, fmt: (v) => `${v.toFixed(0)}%` },
                  { key: "mem", label: t("ov.mem"), pts: met.data.mem, fmt: (v) => `${v.toFixed(0)}%` },
                ]}
              />
            )}
          </State>
          </Card>
          {si && (
            <Card title={<><Monitor size={18} className="icon" aria-hidden="true" /> {t("ov.sys")}</>}>
              <dl className="sysinfo">
                <div><dt>{t("ov.sys.host")}</dt><dd>{si.host}</dd></div>
                <div><dt>{t("ov.sys.os")}</dt><dd>{si.os}</dd></div>
                <div><dt>{t("ov.sys.cpu")}</dt><dd>{t("ov.cores", { n: si.cores })}</dd></div>
                <div><dt>{t("ov.mem")}</dt><dd>{fmtMem(si.mem_total)}</dd></div>
                <div><dt>{t("ov.disk")}</dt><dd>{fmtBytes(si.disk_total)}</dd></div>
                <div>
                  <dt>{t("ov.sys.backup")}</dt>
                  <dd>{si.backup ? `${fmtAgo(now - si.backup.at)}${si.backup.local_only ? t("ov.sys.local") : ""}` : si.backup_unknown ? t("ov.sys.bkReading") : t("ov.sys.nobackup")}</dd>
                </div>
              </dl>
              {si.backup?.local_only && <p className="callout"><span>{t("system.ov.bkLocal")} <a href="#/backup">{t("system.ov.bkOpen")}</a></span></p>}
            </Card>
          )}
        </div>
        <div className="stackc">
          <Card title={<><Server size={18} className="icon" aria-hidden="true" /> {t("ov.svc")}</>} action={<a className="btn btn-sm" href="#/aplikasi">{t("ov.svc.manage")}</a>}>
            <State loading={svc.loading && !svc.data} error={svc.error} stale={!!svc.data} onRetry={svc.reload}>
              <ul className="svc-list">
                {services.filter((s) => s.installed).map((s) => (
                  <li key={s.id}>
                    <a href={`#/aplikasi/${s.id}`}>{s.label}</a>
                    <Chip tone={serviceView(s).tone}>{serviceView(s).text}</Chip>
                  </li>
                ))}
              </ul>
            </State>
          </Card>
        </div>
      </div>

      <HealthCard />
    </>
  );
}
