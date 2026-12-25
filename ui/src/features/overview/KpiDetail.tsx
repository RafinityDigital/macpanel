import { fmtBytes, fmtMem, fmtRate } from "../../lib";
import { decimalSep, useT } from "../../i18n";
import type { NetSeries, ProcInfo } from "../../data";
import type { Pt } from "../../lib";

/** Busiest processes by CPU. The ps value is per single core (can be >100% for a process with many threads), same as Activity Monitor. */
export function topProcs(top: ProcInfo[] | null | undefined, n = 3): ProcInfo[] {
  return (top ?? []).filter((p) => p.name && isFinite(p.cpu) && p.cpu > 0).slice(0, n);
}

/** Load of 1/5/15 minutes compared with the number of cores: "light" below half the cores, "full" above the number of cores. */
export function loadLevel(load: number, cores: number): "light" | "busy" | "full" {
  if (!(cores > 0)) return "light";
  if (load > cores) return "full";
  return load > cores / 2 ? "busy" : "light";
}

const num = (v: number) => v.toFixed(2).replace(".", decimalSep());

export function CpuDetail({ load, cores, top }: { load: [number, number, number]; cores: number; top: ProcInfo[] | null }) {
  const t = useT();
  const procs = topProcs(top);
  return (
    <div className="kpi-detail">
      <dl className="mem-legend">
        {(["1", "5", "15"] as const).map((m, i) => (
          <div key={m}>
            <dt>{t("ov.cpu.loadN", { m })}</dt>
            <dd>{num(load[i])}</dd>
          </div>
        ))}
        <div>
          <dt>{t("ov.cpu.state")}</dt>
          <dd>{t(`ov.cpu.lv.${loadLevel(load[0], cores)}`)}</dd>
        </div>
      </dl>
      {procs.length > 0 && (
        <div>
          <p className="kpi-sub">{t("ov.cpu.top")}</p>
          <ul className="kpi-procs">
            {procs.map((p, i) => (
              <li key={`${p.name}-${i}`}>
                <span className="kpi-proc-name">{p.name}</span>
                <span className="kpi-proc-val">{p.cpu.toFixed(0)}%</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Combined series of the incoming rate of the physical network interfaces (not the Tailscale utun, so that nothing counts twice). */
export function physSeries(nets: NetSeries[] | null | undefined): { rx: Pt[]; totalRx: number; totalTx: number } {
  const phys = (nets ?? []).filter((n) => !n.iface.startsWith("utun"));
  const sum = new Map<number, number>();
  let totalRx = 0;
  let totalTx = 0;
  for (const n of phys) {
    totalRx += n.total_rx;
    totalTx += n.total_tx;
    for (const [ts, v] of n.rx) sum.set(ts, (sum.get(ts) ?? 0) + v);
  }
  const rx: Pt[] = [...sum.entries()].sort((a, b) => a[0] - b[0]);
  return { rx, totalRx, totalTx };
}

export function NetHourTotals({ totalRx, totalTx, peak }: { totalRx: number; totalTx: number; peak: number }) {
  const t = useT();
  return (
    <dl className="mem-legend">
      <div>
        <dt>{t("ov.net.inHour")}</dt>
        <dd>{fmtBytes(totalRx)}</dd>
      </div>
      <div>
        <dt>{t("ov.net.outHour")}</dt>
        <dd>{fmtBytes(totalTx)}</dd>
      </div>
      <div>
        <dt>{t("ov.net.peak")}</dt>
        <dd>{fmtRate(peak)}</dd>
      </div>
    </dl>
  );
}

/** Largest memory users (RSS). Processes without a name or with RSS 0 are skipped. */
export function topMem(top: ProcInfo[] | null | undefined, n = 3): ProcInfo[] {
  return (top ?? []).filter((p) => p.name && isFinite(p.rss_mb) && p.rss_mb > 0).slice(0, n);
}

export function MemTop({ top }: { top: ProcInfo[] | null | undefined }) {
  const t = useT();
  const procs = topMem(top);
  if (procs.length === 0) return null;
  return (
    <div>
      <p className="kpi-sub">{t("ov.mem.top")}</p>
      <ul className="kpi-procs">
        {procs.map((p, i) => (
          <li key={`${p.name}-${i}`}>
            <span className="kpi-proc-name">{p.name}</span>
            <span className="kpi-proc-val">{fmtMem(p.rss_mb * 1024 * 1024)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
