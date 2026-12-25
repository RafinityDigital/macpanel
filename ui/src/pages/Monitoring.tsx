import VolumeHistory from "../features/volumes/VolumeHistory";
import { useState } from "react";
import { ArrowUpDown, Cpu, Gauge, HardDrive, ListOrdered, Network, Sigma } from "lucide-react";
import { LineChart, RangePicker } from "../charts";
import { useMetrics, useSystem } from "../data";
import { byteUnit, fmtBytes, fmtMem, fmtRate, niceTop, RANGES, type RangeKey } from "../lib";
import { Card, EmptyState, PageHead, State } from "../ui";
import HardwareSection from "../features/hardware/HardwareSection";
import NetSection from "../features/netmon/NetSection";
import ExposureSummary from "../features/exposure/ExposureSummary";
import { decimalSep, useT } from "../i18n";

export default function Monitoring() {
  const t = useT();
  const [range, setRange] = useState<RangeKey>("1h");
  const met = useMetrics(range);
  const sys = useSystem();
  const m = met.data;
  const label = RANGES.find((r) => r.key === range)?.label ?? "";
  const loadMax = m ? Math.max(1, ...m.load.map((p) => p[1])) : 1;

  return (
    <>
      <PageHead title={t("nav.monitor")} desc={t("system.mon.desc")} action={<RangePicker value={range} onChange={setRange} />} />
      <State loading={met.loading && !m} skeleton="chart" error={met.error} stale={!!m} onRetry={met.reload}>
        {m && (
          <>
            <Card title={<><Cpu size={18} className="icon" aria-hidden="true" /> {t("system.mon.cpuTitle", { label })}</>}>
              <LineChart
                title={t("ov.chart.title")}
                rangeKey={range}
                domain={[0, 100]}
                tickFmt={(v) => `${Math.round(v)}%`}
                series={[
                  { key: "cpu", label: "CPU", pts: m.cpu, fmt: (v) => `${v.toFixed(0)}%` },
                  { key: "mem", label: t("ov.mem"), pts: m.mem, fmt: (v) => `${v.toFixed(0)}%` },
                ]}
              />
            </Card>

            <div className="grid2">
              <Card title={<><Gauge size={18} className="icon" aria-hidden="true" /> {t("system.mon.load")}</>}>
                <p className="small muted">{t("system.mon.loadHint", { cores: sys.data?.cores ?? "?" })}</p>
                <LineChart title={t("system.mon.loadChart")} rangeKey={range} domain={[0, niceTop(loadMax, 4)]} tickFmt={(v) => String(Math.round(v * 10) / 10).replace(".", decimalSep())} series={[{ key: "load", label: t("system.mon.loadSeries"), pts: m.load, fmt: (v) => v.toFixed(2).replace(".", decimalSep()) }]} />
              </Card>
              <Card title={<><HardDrive size={18} className="icon" aria-hidden="true" /> {t("system.mon.disk")}</>}>
                <p className="small muted">{sys.data?.disk_total ? t("system.mon.diskFree", { free: fmtBytes(sys.data.disk_free), total: fmtBytes(sys.data.disk_total) }) : t("system.mon.diskUnknown")}</p>
                <LineChart title={t("system.mon.disk")} rangeKey={range} domain={[0, 100]} tickFmt={(v) => `${Math.round(v)}%`} series={[{ key: "disk", label: t("ov.disk"), pts: m.disk, fmt: (v) => `${v.toFixed(1).replace(".", decimalSep())}%` }]} />
              </Card>
            </div>

            <VolumeHistory vols={m.vols} volumes={sys.data?.volumes} label={label} />
          </>
        )}
      </State>

      {/* Outside the State of the metrics: each has its own source, so a CPU chart that fails to load does not take them away too. */}
      <HardwareSection range={range} />

      <NetSection range={range} />
      <ExposureSummary />

        {m && (
          <>
            <h2 className="card-title">
              <Network size={18} className="icon" aria-hidden="true" /> {t("system.mon.bw")}
            </h2>
            {m.nets.length === 0 ? (
              <EmptyState kind="start" icon={Network} title={t("system.mon.bwNone")} desc={t("system.mon.bwNoneBody")} />
            ) : (
              <>
                {m.nets.map((n) => {
                  const top = Math.max(1, ...n.rx.map((p) => p[1]), ...n.tx.map((p) => p[1]));
                  const hi = niceTop(top, 4096, byteUnit(Math.max(top, 4096) / 4));
                  return (
                    <Card key={n.iface} title={<><ArrowUpDown size={18} className="icon" aria-hidden="true" /> {t("system.mon.ifTitle", { label: n.label })}</>}>
                      <LineChart
                        title={t("system.mon.ifChart", { label: n.label })}
                        rangeKey={range}
                        domain={[0, hi]}
                        tickFmt={(v) => fmtRate(v)}
                        series={[
                          { key: "rx", label: t("system.mon.rx"), pts: n.rx, fmt: fmtRate },
                          { key: "tx", label: t("system.mon.tx"), pts: n.tx, fmt: fmtRate },
                        ]}
                      />
                    </Card>
                  );
                })}
                <Card title={<><Sigma size={18} className="icon" aria-hidden="true" /> {t("system.mon.totalTitle", { label })}</>}>
                  <div className="tbl-wrap">
                    <table className="tbl tbl-stack">
                      <thead>
                        <tr>
                          <th scope="col">Interface</th>
                          <th scope="col" className="num">{t("system.mon.rxNow")}</th>
                          <th scope="col" className="num">{t("system.mon.txNow")}</th>
                          <th scope="col" className="num">{t("system.mon.rxTotal")}</th>
                          <th scope="col" className="num">{t("system.mon.txTotal")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {m.nets.map((n) => {
                          const now = sys.data?.nets?.find((x) => x.iface === n.iface);
                          return (
                            <tr key={n.iface}>
                              <th scope="row" data-label={"Interface"} className="mono">{n.label}</th>
                              <td data-label={t("system.mon.rxNow")} className="num">{now ? fmtRate(now.rx_bps) : t("fmt.na")}</td>
                              <td data-label={t("system.mon.txNow")} className="num">{now ? fmtRate(now.tx_bps) : t("fmt.na")}</td>
                              <td data-label={t("system.mon.rxTotal")} className="num">{fmtBytes(n.total_rx)}</td>
                              <td data-label={t("system.mon.txTotal")} className="num">{fmtBytes(n.total_tx)}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <p className="small muted">{t("system.mon.totalNote")}</p>
                </Card>
              </>
            )}
          </>
        )}

      <Card title={<><ListOrdered size={18} className="icon" aria-hidden="true" /> {t("system.mon.top")}</>}>
        <State loading={sys.loading && !sys.data} error={sys.error} stale={!!sys.data} empty={!!sys.data && !(sys.data.top ?? []).length} emptyState={{ kind: "off", compact: true, icon: Cpu, title: t("system.mon.topEmpty"), desc: t("empty.top.d"), action: { label: t("common.reload"), onClick: () => void sys.reload() } }} onRetry={sys.reload}>
          <div className="tbl-wrap">
            <table className="tbl tbl-stack">
              <thead>
                <tr>
                  <th scope="col">{t("system.mon.topProc")}</th>
                  <th scope="col" className="num">CPU</th>
                  <th scope="col" className="num">{t("system.mon.topMem")}</th>
                </tr>
              </thead>
              <tbody>
                {(sys.data?.top ?? []).map((p, i) => (
                  <tr key={`${p.name}-${i}`}>
                    <th scope="row" data-label={t("system.mon.topProc")} className="mono">{p.name}</th>
                    <td data-label={"CPU"} className="num">{p.cpu.toFixed(1).replace(".", decimalSep())}%</td>
                    <td data-label={t("system.mon.topMem")} className="num">{fmtMem(p.rss_mb * 1024 * 1024)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="small muted">{t("system.mon.topNote")}</p>
        </State>
      </Card>
    </>
  );
}
