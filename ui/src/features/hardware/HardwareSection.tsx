import { CircuitBoard, Cpu, Fan, HardDrive, MemoryStick, Plug, Thermometer } from "lucide-react";
import { ChartEmpty, LineChart } from "../../charts";
import { useT } from "../../i18n";
import { byteUnit, fmtBytes, fmtMem, fmtRate, niceTop, RANGES, type RangeKey } from "../../lib";
import { Card, Chip, EmptyState, State } from "../../ui";
import { extraTemps, fanText, forecastText, fmtTemp, freshness, hasPts, num, smartStatus } from "./model";
import { useHw } from "./useHw";
import { PowerStats, powerParts } from "./PowerBreakdown";

// Icons match the content: Thermometer (temperature), Fan (fan), Plug (electric power), MemoryStick (memory), HardDrive (SSD).
// Each chart is titled with the question it answers; a chart without data shows an explanation, not a flat line.

export default function HardwareSection({ range }: { range: RangeKey }) {
  const t = useT();
  const hw = useHw(range);
  // Data of the old range must not show under the title of the newly selected range.
  const d = hw.data?.range === range ? hw.data : null;
  const label = RANGES.find((r) => r.key === range)?.label ?? "";
  const now = Math.floor(Date.now() / 1000);
  const fresh = freshness(d, now);
  const pk = d?.peak ?? {};
  const ser = d?.series ?? {};
  const fanTop = niceTop(Math.max(pk.fan ?? 0, d?.now?.fan?.max ?? 0), 2000);
  const powTop = niceTop(pk.power ?? 0, 20);
  // The chip components use far less than the system power (often under 1 W), so they have their own chart and scale.
  const partKeys = (["pow_cpu", "pow_gpu", "pow_ram", "pow_ane"] as const).filter((k) => (ser[k] ?? []).some((p) => p[1] > 0));
  const partTop = niceTop(Math.max(0, ...partKeys.map((k) => pk[k] ?? 0)), 1);
  const partSeries = partKeys.map((k) => ({ key: k, label: t(`system.hw.pow.part.${k.slice(4)}`), pts: ser[k] ?? [], fmt: (v: number) => `${num(v, 2)} W` }));
  const ioPeak = Math.max(1, ...(ser.disk_read ?? []).map((p) => p[1]), ...(ser.disk_write ?? []).map((p) => p[1]));
  const ioTop = niceTop(ioPeak, 4096, byteUnit(Math.max(ioPeak, 4096) / 4));
  const smart = smartStatus(d?.ssd?.smart);
  const fc = d ? forecastText(d.forecast) : null;
  // Without a sensor source the server stores no points at all, so "the chart appears after the second point" would be untrue.
  const wait = { every: d?.interval, idle: d?.now?.source === "none" ? t("system.hw.idle") : undefined };

  return (
    <>
      <h2 className="card-title">
        <CircuitBoard size={18} className="icon" aria-hidden="true" /> {t("system.hw.title")}
      </h2>
      <State loading={!d} error={hw.error} stale={!!d} onRetry={hw.reload}>
        {d && (
          <>
            <p className="small muted">
              {fresh.tone !== "ok" && <Chip tone={fresh.tone === "mute" ? "mute" : "warn"}>{fresh.tone === "mute" ? t("system.hw.waiting") : t("system.hw.attention")}</Chip>} {fresh.text}
            </p>

            <Card title={<><Thermometer size={18} className="icon" aria-hidden="true" /> {t("system.hw.temp.title", { label })}</>}>
              <LineChart
                {...wait}
                title={t("system.hw.temp.chart")}
                rangeKey={range}
                domain={[20, 100]}
                tickFmt={(v) => `${Math.round(v)}°`}
                series={[
                  { key: "cpu", label: "CPU", pts: ser.cpu ?? [], fmt: (v) => `${num(v, 1)} °C` },
                  { key: "gpu", label: "GPU", pts: ser.gpu ?? [], fmt: (v) => `${num(v, 1)} °C` },
                  { key: "ssd", label: "SSD", pts: ser.ssd ?? [], fmt: (v) => `${num(v, 1)} °C` },
                  ...extraTemps(ser).map((k) => ({ key: k, label: t(`system.hw.temp.${k}`), pts: ser[k], fmt: (v: number) => `${num(v, 1)} °C` })),
                ]}
              />
              {hasPts(ser.cpu, ser.gpu, ser.ssd) && (
              <p className="small muted">
                {t("system.hw.temp.peak", { cpu: fmtTemp(pk.cpu), gpu: fmtTemp(pk.gpu), ssd: fmtTemp(pk.ssd) })}
                {extraTemps(ser).length > 0 && ` ${t("system.hw.temp.extraNote")}`}
                {d.throttled_samples > 0 && ` ${t("system.hw.temp.throttled", { n: d.throttled_samples, samples: d.samples })}`}
              </p>
              )}
            </Card>

            <div className="grid2">
              <Card title={<><Cpu size={18} className="icon" aria-hidden="true" /> {t("system.hw.use.title")}</>}>
                <p className="small muted">{t("system.hw.use.hint")}</p>
                {hasPts(ser.gpu_use, ser.ecpu, ser.pcpu) ? (
                  <LineChart
                    title={t("system.hw.use.chart")}
                    rangeKey={range}
                    domain={[0, 100]}
                    tickFmt={(v) => `${Math.round(v)}%`}
                    series={[
                      { key: "pcpu", label: t("system.hw.use.pcpu"), pts: ser.pcpu ?? [], fmt: (v) => `${num(v, 0)}%` },
                      { key: "ecpu", label: t("system.hw.use.ecpu"), pts: ser.ecpu ?? [], fmt: (v) => `${num(v, 0)}%` },
                      { key: "gpu_use", label: "GPU", pts: ser.gpu_use ?? [], fmt: (v) => `${num(v, 0)}%` },
                    ]}
                  />
                ) : (
                  <ChartEmpty n={0} {...wait} />
                )}
              </Card>
              <Card title={<><HardDrive size={18} className="icon" aria-hidden="true" /> {t("system.hw.io.title")}</>}>
                <p className="small muted">{t("system.hw.io.hint", { sec: d.interval })}</p>
                {hasPts(ser.disk_read, ser.disk_write) ? (
                  <LineChart
                    title={t("system.hw.io.chart")}
                    rangeKey={range}
                    domain={[0, ioTop]}
                    tickFmt={(v) => fmtRate(v)}
                    series={[
                      { key: "disk_read", label: t("system.hw.io.read"), pts: ser.disk_read ?? [], fmt: fmtRate },
                      { key: "disk_write", label: t("system.hw.io.write"), pts: ser.disk_write ?? [], fmt: fmtRate },
                    ]}
                  />
                ) : (
                  <ChartEmpty n={0} {...wait} />
                )}
              </Card>
            </div>

            <Card title={<><Plug size={18} className="icon" aria-hidden="true" /> {t("system.hw.pow.title")}</>}>
              {!d.stale && powerParts(d.now?.power).length > 0 ? (
                <PowerStats p={d.now?.power} />
              ) : (
                <p className="small muted">{t("system.hw.pow.now", { v: !d.stale && d.now?.power?.system != null ? `${num(d.now.power.system, 1)} W` : t("fmt.na") })}</p>
              )}
              <div className="grid2">
                <div className="pow-chart">
                  <h3 className="pow-chart-h">{t("system.hw.pow.chart")}</h3>
                  <LineChart {...wait} title={t("system.hw.pow.chart")} rangeKey={range} domain={[0, powTop]} tickFmt={(v) => `${Math.round(v)} W`} series={[{ key: "power", label: t("system.hw.pow.series"), pts: ser.power ?? [], fmt: (v) => `${num(v, 1)} W` }]} />
                </div>
                {partSeries.length > 0 && (
                  <div className="pow-chart">
                    <h3 className="pow-chart-h">{t("system.hw.pow.partsChart")} <span className="muted">{t("system.hw.pow.ownScale")}</span></h3>
                    <LineChart title={t("system.hw.pow.partsChart")} rangeKey={range} domain={[0, partTop]} tickFmt={(v) => `${num(v, partTop < 5 ? 1 : 0)} W`} series={partSeries} />
                  </div>
                )}
              </div>
            </Card>

            <div className="grid2">
              <Card title={<><Fan size={18} className="icon" aria-hidden="true" /> {t("system.hw.fan.title")}</>}>
                <p className="small muted">{t("system.hw.now", { v: fanText(d.now?.fan ?? null) })}</p>
                <LineChart {...wait} title={t("system.hw.fan.chart")} rangeKey={range} domain={[0, fanTop]} tickFmt={(v) => `${Math.round(v)}`} series={[{ key: "fan", label: t("system.hw.fan.series"), pts: ser.fan ?? [], fmt: (v) => `${Math.round(v)} rpm` }]} />
              </Card>
              <Card title={<><MemoryStick size={18} className="icon" aria-hidden="true" /> {t("system.hw.mem.title")}</>}>
                <p className="small muted">{t("system.hw.mem.hint")}{d.now?.mem?.swap_used_mb != null && ` ${t("system.hw.mem.swap", { used: fmtMem(d.now.mem.swap_used_mb * 1024 ** 2), total: d.now.mem.swap_total_mb == null ? t("fmt.na") : fmtMem(d.now.mem.swap_total_mb * 1024 ** 2) })}`}</p>
                <LineChart {...wait} title={t("system.hw.mem.chart")} rangeKey={range} domain={[0, 100]} tickFmt={(v) => `${Math.round(v)}%`} series={[{ key: "pressure", label: t("system.hw.mem.series"), pts: ser.pressure ?? [], fmt: (v) => `${num(v, 0)}%` }]} />
              </Card>
            </div>

            <Card title={<><HardDrive size={18} className="icon" aria-hidden="true" /> {t("system.hw.ssd.title")}</>}>
              {d.ssd ? (
                <dl className="kv">
                  <div>
                    <dt>{t("system.hw.ssd.device")}</dt>
                    <dd>{d.ssd.name || t("fmt.na")}</dd>
                  </div>
                  <div>
                    <dt>{t("system.hw.ssd.smart")}</dt>
                    <dd>
                      <Chip tone={smart.tone}>{smart.text}</Chip> <span className="small muted">{d.ssd.smart || t("system.hw.ssd.noStatus")}</span>
                    </dd>
                  </div>
                  <div>
                    <dt>{t("system.hw.ssd.space")}</dt>
                    <dd>
                      {t("system.hw.ssd.spaceVal", { free: fmtBytes(d.ssd.free), total: fmtBytes(d.ssd.total) })}
                    </dd>
                  </div>
                  <div>
                    <dt>{t("system.hw.ssd.wear")}</dt>
                    <dd className="small muted">{t("system.hw.ssd.wearNote")}</dd>
                  </div>
                </dl>
              ) : (
                <EmptyState kind="off" compact icon={HardDrive} title={t("empty.ssd.t")} desc={t("system.hw.ssd.none")} />
              )}
              {fc && (
                <p className="small" style={{ marginTop: 10 }}>
                  <strong>{t("system.hw.fc")}</strong> {fc.text}
                </p>
              )}
            </Card>
          </>
        )}
      </State>
    </>
  );
}
