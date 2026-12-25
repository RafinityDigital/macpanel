import { decimalSep, t } from "../../i18n";
import { fmtUptime } from "../../lib";

export interface Proc {
  pid: number;
  name: string;
  cpu: number;
  rss_mb: number;
  etime: string;
  killable: boolean;
  /** Only the name of the working folder (without the path). Only for development processes. */
  project?: string | null;
  ports?: number[];
}

export type ProcSort = "cpu" | "mem";

/** Running time from `ps` ("[[days-]hours:]minutes:seconds") in seconds; null when it has another form. */
export function etimeSec(s: string): number | null {
  const m = /^(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)$/.exec(s.trim());
  return m ? Number(m[1] ?? 0) * 86400 + Number(m[2] ?? 0) * 3600 + Number(m[3]) * 60 + Number(m[4]) : null;
}

export function ageText(s: string): string {
  const n = etimeSec(s);
  return n !== null && n < 60 ? t("fmt.sec", { n }) : fmtUptime(n);
}

export const cpuText = (v: number) => `${v.toFixed(1).replace(".", decimalSep())}%`;

export function sortProcs(rows: readonly Proc[], by: ProcSort): Proc[] {
  const big = (p: Proc) => (by === "cpu" ? [p.cpu, p.rss_mb] : [p.rss_mb, p.cpu]);
  return [...rows].sort((a, b) => big(b)[0] - big(a)[0] || big(b)[1] - big(a)[1]);
}

/** What tells processes with the same name apart: PID, project folder, port. */
export function procDetail(p: Proc): string {
  const ports = p.ports ?? [];
  return [`PID ${p.pid}`, p.project ? t("system.proc.folder", { name: p.project }) : "", ports.length ? t("system.proc.port", { ports: ports.join(", ") }) : ""].filter(Boolean).join(" · ");
}
